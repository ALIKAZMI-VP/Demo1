from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AfterValidator, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import Appointment, Branch, Service, Staff, StaffHours, StaffService, User, utc_now
from app.modules.common import (
    DayHours, Input, Money, OptionalEmail, Output, audit, check_unique_days, get_owned, normalize_phone, optional_text,
    replace_hours, save,
)

router = APIRouter(prefix="/staff", tags=["staff"])
FIELDS = ("full_name", "job_title", "phone", "email", "branch_id", "service_commission", "product_commission", "active",
          "whatsapp_alerts")


class StaffInput(Input):
    full_name: str = Field(min_length=2, max_length=200)
    job_title: optional_text(100) = None
    phone: optional_text(40) = None
    email: OptionalEmail = None
    branch_id: UUID
    service_commission: Decimal = Field(default=Decimal(0), ge=0, le=100, max_digits=6, decimal_places=3)
    product_commission: Decimal = Field(default=Decimal(0), ge=0, le=100, max_digits=6, decimal_places=3)
    active: bool = True
    whatsapp_alerts: bool = False
    service_ids: list[UUID] = Field(max_length=500)
    hours: Annotated[list[DayHours], AfterValidator(check_unique_days)]


class StaffOutput(Output):
    id: UUID
    full_name: str
    job_title: str | None
    phone: str | None
    email: str | None
    branch_id: UUID
    service_commission: Money
    product_commission: Money
    active: bool
    whatsapp_alerts: bool
    service_ids: list[UUID]
    hours: list[DayHours]


def _output(member: Staff) -> StaffOutput:
    return StaffOutput(
        **{field: getattr(member, field) for field in FIELDS}, id=member.id,
        service_ids=[link.service_id for link in member.service_links],
        hours=[DayHours.model_validate(day) for day in sorted(member.hours, key=lambda day: day.weekday)],
    )


def _apply(db: Session, user: User, member: Staff, payload: StaffInput) -> None:
    branch = get_owned(db, Branch, payload.branch_id, user.tenant_id, "Branch")
    if payload.active and not branch.active:
        raise HTTPException(422, "Choose an active branch")
    wanted = set(payload.service_ids)
    found = db.query(Service.id).filter(Service.tenant_id == user.tenant_id, Service.id.in_(wanted)).count()
    if found != len(wanted):
        raise HTTPException(404, "Service not found")
    for field in FIELDS:
        setattr(member, field, getattr(payload, field))
    member.phone = normalize_phone(db, user, payload.phone)
    for link in list(member.service_links):
        if link.service_id not in wanted:
            member.service_links.remove(link)
    current = {link.service_id for link in member.service_links}
    for service_id in wanted - current:
        member.service_links.append(StaffService(service_id=service_id, tenant_id=user.tenant_id))
    replace_hours(member, StaffHours, payload.hours)


@router.get("", response_model=list[StaffOutput])
def list_staff(db: Session = Depends(get_db), user: User = Depends(require_permission("workspace.read"))):
    members = db.query(Staff).filter(Staff.tenant_id == user.tenant_id).order_by(Staff.full_name)
    return [_output(member) for member in members]


@router.post("", response_model=StaffOutput, status_code=201)
def create_staff(payload: StaffInput, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(require_permission("catalog.manage"))):
    member = Staff(tenant_id=user.tenant_id)
    _apply(db, user, member, payload)
    db.add(member)
    save(db, "Could not save this staff member")
    audit(db, request, user, "create", "staff", member.id, new=_output(member).model_dump(mode="json"))
    db.commit()
    return _output(member)


@router.put("/{staff_id}", response_model=StaffOutput)
def update_staff(staff_id: UUID, payload: StaffInput, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(require_permission("catalog.manage"))):
    member = get_owned(db, Staff, staff_id, user.tenant_id, "Staff member", lock=True)
    old = _output(member).model_dump(mode="json")
    if (member.active and not payload.active) or member.branch_id != payload.branch_id:
        upcoming = db.query(Appointment.id).filter(
            Appointment.staff_id == member.id, Appointment.starts_at > utc_now(),
            Appointment.status.in_(("booked", "confirmed")),
        ).first()
        if upcoming:
            raise HTTPException(409, "Move or cancel this person's upcoming appointments first")
    _apply(db, user, member, payload)
    save(db, "Could not save this staff member")
    audit(db, request, user, "update", "staff", member.id, old=old, new=_output(member).model_dump(mode="json"))
    db.commit()
    return _output(member)
