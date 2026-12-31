from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, field_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import Appointment, AppointmentService, Branch, Customer, Staff, User, utc_now
from app.modules import booking, messages, whatsapp_messages
from app.modules.branches import branch_zone
from app.modules.services import offered_at, price_at
from app.modules.common import (
    Input, Money, Output, as_utc, audit, get_owned, optional_text, save, tenant_currency, to_local,
)

router = APIRouter(prefix="/appointments", tags=["appointments"])
can_manage = require_permission("appointments.manage")


def local_minute(value: datetime) -> datetime:
    if value.tzinfo:
        raise ValueError("Send the branch's local time, without a time zone")
    return value.replace(second=0, microsecond=0)


class AppointmentInput(Input):
    branch_id: UUID
    staff_id: UUID
    customer_id: UUID
    service_ids: list[UUID] = Field(min_length=1, max_length=20)
    local_start: datetime = Field(description="Branch local time, for example 2027-01-15T10:30")
    notes: optional_text(2000) = None
    _minute = field_validator("local_start")(local_minute)

    @field_validator("service_ids")
    @classmethod
    def unique(cls, value: list[UUID]) -> list[UUID]:
        if len(set(value)) != len(value):
            raise ValueError("Each service can only be added once")
        return value


class RescheduleInput(Input):
    staff_id: UUID
    local_start: datetime
    _minute = field_validator("local_start")(local_minute)


class NotesInput(Input):
    notes: optional_text(2000) = None


class StatusInput(Input):
    status: Literal["confirmed", "checked_in", "completed", "cancelled", "no_show"]


class LineOutput(Output):
    service_id: UUID
    name: str
    price: Money
    duration_minutes: int


class AppointmentOutput(Output):
    id: UUID
    branch_id: UUID
    branch_name: str
    staff_id: UUID
    staff_name: str
    customer_id: UUID
    customer_name: str
    customer_phone: str | None
    starts_at: datetime
    local_start: str
    local_end: str
    status: str
    next_statuses: list[str]
    services: list[LineOutput]
    total_price: Money
    currency_code: str
    notes: str | None
    source: str
    invoice_id: UUID | None
    customer_rating: int | None  # given by the salon
    customer_rating_note: str | None
    customer_average: float | None
    review_rating: int | None  # given by the customer
    review_comment: str | None


def appointment_output(row: Appointment) -> AppointmentOutput:
    zone = branch_zone(row.branch)
    return AppointmentOutput(
        id=row.id, branch_id=row.branch_id, branch_name=row.branch.name, staff_id=row.staff_id,
        staff_name=row.staff.full_name, customer_id=row.customer_id, customer_name=row.customer.full_name,
        customer_phone=row.customer.phone, starts_at=as_utc(row.starts_at),
        local_start=to_local(row.starts_at, zone), local_end=to_local(row.ends_at, zone), status=row.status,
        next_statuses=list(booking.NEXT_STATUS.get(row.status, ())),
        services=[LineOutput.model_validate(line) for line in row.lines],
        total_price=row.total_price, currency_code=row.currency_code, notes=row.notes,
        source=row.source, invoice_id=row.invoice.id if row.invoice else None,
        customer_rating=row.customer_rating.rating if row.customer_rating else None,
        customer_rating_note=row.customer_rating.note if row.customer_rating else None,
        customer_average=row.customer.rating, review_rating=row.review.rating if row.review else None,
        review_comment=row.review.comment if row.review else None,
    )


def _reload(db: Session, row: Appointment) -> AppointmentOutput:
    fresh = db.query(Appointment).populate_existing().filter(Appointment.id == row.id).one()
    return appointment_output(fresh)


@router.get("", response_model=list[AppointmentOutput])
def list_appointments(branch_id: UUID, day: date, days: int = Query(default=1, ge=1, le=31),
                      db: Session = Depends(get_db), user: User = Depends(can_manage)):
    """Appointments for one branch, by the branch's own calendar days."""
    branch = get_owned(db, Branch, branch_id, user.tenant_id, "Branch")
    start, _ = booking.day_bounds(day, branch_zone(branch))
    _, end = booking.day_bounds(date.fromordinal(day.toordinal() + days - 1), branch_zone(branch))
    rows = db.query(Appointment).filter(
        Appointment.tenant_id == user.tenant_id, Appointment.branch_id == branch.id,
        Appointment.starts_at >= start, Appointment.starts_at < end,
    ).order_by(Appointment.starts_at)
    return [appointment_output(row) for row in rows]


@router.get("/slots", response_model=list[str])
def slots(branch_id: UUID, staff_id: UUID, day: date, service_ids: list[UUID] = Query(default=[], max_length=20),
          appointment_id: UUID | None = None, db: Session = Depends(get_db), user: User = Depends(can_manage)):
    """Free start times. Pass appointment_id when moving an existing booking."""
    branch = get_owned(db, Branch, branch_id, user.tenant_id, "Branch")
    member = get_owned(db, Staff, staff_id, user.tenant_id, "Staff member")
    if appointment_id:
        row = get_owned(db, Appointment, appointment_id, user.tenant_id, "Appointment")
        service_ids = [line.service_id for line in row.lines]
        minutes, buffer = length(row)
    else:
        services = booking.load_services(db, user, service_ids)
        if not services:
            raise HTTPException(422, "Choose at least one service")
        minutes, buffer = sum(s.duration_minutes for s in services), max(s.buffer_minutes for s in services)
    booking.check_people(branch, member, service_ids)
    return booking.free_slots(db, branch, member, day, minutes, buffer, appointment_id)


def length(row: Appointment) -> tuple[int, int]:
    minutes = int((row.ends_at - row.starts_at).total_seconds() // 60)
    return minutes, int((row.blocked_until - row.ends_at).total_seconds() // 60)


def create(db: Session, request: Request, user, payload: AppointmentInput, **extra) -> Appointment:
    """Book, record and queue the messages, without committing. user can be an online visitor."""
    branch = get_owned(db, Branch, payload.branch_id, user.tenant_id, "Branch")
    customer = get_owned(db, Customer, payload.customer_id, user.tenant_id, "Customer")
    if not customer.active:
        raise HTTPException(422, "This customer is not active")
    services = booking.load_services(db, user, payload.service_ids)
    if not all(offered_at(service, branch.id) for service in services):
        raise HTTPException(422, "One of these services is not offered at this branch")
    member, start, end, until = booking.reserve(
        db, branch, payload.staff_id, payload.service_ids, payload.local_start,
        sum(s.duration_minutes for s in services), max(s.buffer_minutes for s in services),
    )
    row = Appointment(
        tenant_id=user.tenant_id, branch_id=branch.id, staff_id=member.id, customer_id=customer.id,
        starts_at=start, ends_at=end, blocked_until=until, status="booked",
        total_price=sum(price_at(s, branch.id) for s in services), currency_code=tenant_currency(db, user).code,
        notes=payload.notes, created_by=user.id, **extra,
    )
    row.lines = [
        AppointmentService(position=i, tenant_id=user.tenant_id, service_id=s.id, name=s.name, price=price_at(s, branch.id),
                           duration_minutes=s.duration_minutes)
        for i, s in enumerate(services)
    ]
    db.add(row)
    save(db, booking.TAKEN)
    audit(db, request, user, "create", "appointment", row.id, new={
        "starts_at": start, "staff_id": member.id, "customer_id": customer.id, "status": "booked",
        "total_price": row.total_price, "source": row.source,
    })
    messages.queue(db, row, "booked")
    return row


@router.post("", response_model=AppointmentOutput, status_code=201)
def create_appointment(payload: AppointmentInput, request: Request, db: Session = Depends(get_db),
                       user: User = Depends(can_manage)):
    row = create(db, request, user, payload)
    db.commit()
    return _reload(db, row)


def move(db: Session, request: Request, user, row: Appointment, payload: RescheduleInput) -> None:
    """Move a locked appointment, without committing."""
    if row.status not in ("booked", "confirmed"):
        raise HTTPException(409, "Only booked or confirmed appointments can be moved")
    minutes, buffer = length(row)
    old, before = {"starts_at": as_utc(row.starts_at), "staff_id": row.staff_id}, messages.facts(db, row)
    member, row_start, row_end, row_until = booking.reserve(
        db, row.branch, payload.staff_id, [line.service_id for line in row.lines], payload.local_start,
        minutes, buffer, ignore=row.id,
    )
    row.staff_id, row.starts_at, row.ends_at, row.blocked_until = member.id, row_start, row_end, row_until
    save(db, booking.TAKEN)
    audit(db, request, user, "reschedule", "appointment", row.id, old=old,
          new={"starts_at": row_start, "staff_id": member.id})
    if old != {"starts_at": row_start, "staff_id": member.id}:
        messages.queue(db, row, "moved")
        if old["staff_id"] != member.id:  # the person who had it before is free now
            whatsapp_messages.alert_staff(db, row, "cancelled", before, db.get(Staff, old["staff_id"]))


@router.post("/{appointment_id}/reschedule", response_model=AppointmentOutput)
def reschedule(appointment_id: UUID, payload: RescheduleInput, request: Request, db: Session = Depends(get_db),
               user: User = Depends(can_manage)):
    row = get_owned(db, Appointment, appointment_id, user.tenant_id, "Appointment", lock=True)
    move(db, request, user, row, payload)
    db.commit()
    return _reload(db, row)


def set_status(db: Session, request: Request, user, row: Appointment, status: str) -> None:
    """Change the status of a locked appointment, without committing."""
    if status not in booking.NEXT_STATUS.get(row.status, ()):
        raise HTTPException(409, f"This appointment is already {row.status.replace('_', ' ')}")
    if status == "no_show" and as_utc(row.starts_at) > utc_now():
        raise HTTPException(409, "A no-show can only be recorded after the start time")
    old = {"status": row.status}
    row.status = status
    audit(db, request, user, "status", "appointment", row.id, old=old, new={"status": status})
    if status == "cancelled" and as_utc(row.starts_at) > utc_now():
        messages.queue(db, row, "cancelled")
    if status == "completed":
        messages.queue(db, row, "review")


@router.post("/{appointment_id}/status", response_model=AppointmentOutput)
def change_status(appointment_id: UUID, payload: StatusInput, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(can_manage)):
    row = get_owned(db, Appointment, appointment_id, user.tenant_id, "Appointment", lock=True)
    set_status(db, request, user, row, payload.status)
    db.commit()
    return _reload(db, row)


@router.put("/{appointment_id}/notes", response_model=AppointmentOutput)
def update_notes(appointment_id: UUID, payload: NotesInput, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(can_manage)):
    row = get_owned(db, Appointment, appointment_id, user.tenant_id, "Appointment")
    row.notes = payload.notes
    audit(db, request, user, "update_notes", "appointment", row.id)
    db.commit()
    return _reload(db, row)
