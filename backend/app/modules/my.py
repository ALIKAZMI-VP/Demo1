"""What a signed-in staff member sees about their own work, and nothing about anyone else's."""
from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import model_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user, require_permission
from app.models import Appointment, Attendance, Branch, Staff, StaffLeave, User, WhatsAppChat, utc_now
from app.modules import booking, whatsapp
from app.modules.appointments import set_status
from app.modules.branches import branch_zone
from app.modules.common import Input, Output, as_utc, audit, get_owned, optional_text, to_local
from app.modules.schedule import Hours, clock_person
from app.modules.sessions import permission_codes

router = APIRouter(tags=["my work"])
own_work = require_permission("own.work")
MAY_SET = ("confirmed", "checked_in", "completed", "no_show")  # cancelling is for the front desk


class MyAppointment(Output):
    id: UUID
    local_start: str
    local_end: str
    customer_name: str
    customer_phone: str | None
    visits: int  # completed earlier in this salon
    services: list[str]
    status: str
    next_statuses: list[str]
    notes: str | None
    customer_notes: str | None  # for example allergies, which the person doing the work must know
    chat_id: UUID | None


class MyDay(Output):
    name: str
    branch_name: str
    today: date
    hours: Hours | None
    clocked_in_since: str | None
    appointments: list[MyAppointment]


class MyLeave(Output):
    id: UUID
    starts_on: date
    ends_on: date
    kind: str
    note: str | None
    status: str


class LeaveRequest(Input):
    starts_on: date
    ends_on: date
    kind: Literal["annual", "sick", "unpaid", "other"]
    note: optional_text(300) = None

    @model_validator(mode="after")
    def check(self):
        if self.ends_on < self.starts_on:
            raise ValueError("The last day must not be before the first day")
        if (self.ends_on - self.starts_on).days > 60:
            raise ValueError("Ask for at most 60 days at a time")
        return self


class MyStatus(Input):
    status: Literal["confirmed", "checked_in", "completed", "no_show"]


class Alerts(Output):
    unread: int
    leave_requests: int


def me(db: Session = Depends(get_db), user: User = Depends(own_work)) -> Staff:
    person = db.get(Staff, user.staff_id) if user.staff_id else None
    if not person or person.tenant_id != user.tenant_id or not person.active:
        raise HTTPException(409, "Your login is not connected to a staff member yet. Ask the salon owner.")
    return person


def _appointments(db: Session, user: User, person: Staff, rows: list[Appointment]) -> list[MyAppointment]:
    phones = whatsapp.see_phones(db, user)
    chats = dict(db.query(WhatsAppChat.customer_id, WhatsAppChat.id).filter(
        WhatsAppChat.tenant_id == user.tenant_id, WhatsAppChat.last_message_at.is_not(None),
        WhatsAppChat.customer_id.in_({row.customer_id for row in rows})).all())
    zone = branch_zone(db.get(Branch, person.branch_id))
    return [MyAppointment(
        id=row.id, local_start=to_local(row.starts_at, zone), local_end=to_local(row.ends_at, zone),
        customer_name=row.customer.full_name, customer_phone=row.customer.phone if phones else None,
        visits=db.query(Appointment.id).filter(
            Appointment.tenant_id == user.tenant_id, Appointment.customer_id == row.customer_id,
            Appointment.status == "completed", Appointment.starts_at < row.starts_at).count(),
        services=[line.name for line in row.lines], status=row.status,
        next_statuses=[s for s in booking.NEXT_STATUS.get(row.status, ()) if s in MAY_SET
                       and (s != "no_show" or as_utc(row.starts_at) <= utc_now())], notes=row.notes,
        customer_notes=row.customer.notes,
        chat_id=chats.get(row.customer_id)) for row in rows]


@router.get("/my/day", response_model=MyDay)
def my_day(day: date | None = None, days: int = Query(default=1, ge=1, le=14), db: Session = Depends(get_db),
           user: User = Depends(own_work), person: Staff = Depends(me)):
    branch = db.get(Branch, person.branch_id)
    zone = branch_zone(branch)
    today = datetime.now(zone).date()
    day = day or today
    rows = db.query(Appointment).filter(
        Appointment.tenant_id == user.tenant_id, Appointment.staff_id == person.id, Appointment.status != "cancelled",
        Appointment.starts_at >= booking.day_bounds(day, zone)[0],
        Appointment.starts_at < booking.day_bounds(day + timedelta(days=days - 1), zone)[1],
    ).order_by(Appointment.starts_at).all()
    shift = db.query(Attendance).filter(Attendance.staff_id == person.id, Attendance.clock_out.is_(None)).first()
    return MyDay(name=person.full_name, branch_name=branch.name, today=today, hours=booking.staff_hours(person, day),
                 clocked_in_since=to_local(shift.clock_in, zone) if shift else None,
                 appointments=_appointments(db, user, person, rows))


@router.post("/my/appointments/{appointment_id}/status", response_model=MyAppointment)
def change_my_status(appointment_id: UUID, payload: MyStatus, request: Request, db: Session = Depends(get_db),
                     user: User = Depends(own_work), person: Staff = Depends(me)):
    row = get_owned(db, Appointment, appointment_id, user.tenant_id, "Appointment", lock=True)
    if row.staff_id != person.id:
        raise HTTPException(404, "Appointment not found")
    set_status(db, request, user, row, payload.status)
    db.commit()
    return _appointments(db, user, person, [row])[0]


@router.post("/my/clock", status_code=204)
def clock_me(request: Request, db: Session = Depends(get_db), user: User = Depends(own_work), person: Staff = Depends(me)):
    """Clock in, or out when already in."""
    clock_person(db, request, user, person.id)


@router.get("/my/leave", response_model=list[MyLeave])
def my_leave(db: Session = Depends(get_db), user: User = Depends(own_work), person: Staff = Depends(me)):
    return db.query(StaffLeave).filter(
        StaffLeave.tenant_id == user.tenant_id, StaffLeave.staff_id == person.id,
        StaffLeave.ends_on >= date.today() - timedelta(days=30)).order_by(StaffLeave.starts_on).all()


@router.post("/my/leave", response_model=MyLeave, status_code=201)
def ask_for_leave(payload: LeaveRequest, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(own_work), person: Staff = Depends(me)):
    """A request. The calendar only closes when a manager approves it."""
    get_owned(db, Staff, person.id, user.tenant_id, "Staff member", lock=True)
    if payload.ends_on < date.today() - timedelta(days=14):
        raise HTTPException(422, "Choose dates from the last two weeks onwards")
    if db.query(StaffLeave.id).filter(StaffLeave.staff_id == person.id, StaffLeave.status != "declined",
                                      StaffLeave.starts_on <= payload.ends_on, StaffLeave.ends_on >= payload.starts_on).first():
        raise HTTPException(409, "You already have leave or a request in this period")
    row = StaffLeave(tenant_id=user.tenant_id, staff_id=person.id, status="requested", **payload.model_dump())
    db.add(row)
    db.flush()
    audit(db, request, user, "request", "staff_leave", row.id, new=payload.model_dump(mode="json"))
    db.commit()
    return row


@router.delete("/my/leave/{leave_id}", status_code=204)
def withdraw(leave_id: UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(own_work),
             person: Staff = Depends(me)):
    row = get_owned(db, StaffLeave, leave_id, user.tenant_id, "Leave", lock=True)
    if row.staff_id != person.id:
        raise HTTPException(404, "Leave not found")
    if row.status != "requested":
        raise HTTPException(409, "Only a request that is still waiting can be withdrawn")
    audit(db, request, user, "withdraw", "staff_leave", row.id, old={"starts_on": row.starts_on, "ends_on": row.ends_on})
    db.delete(row)
    db.commit()


@router.get("/alerts", response_model=Alerts)
def alerts(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The numbers shown in the menu."""
    codes = permission_codes(db, user)
    requests = db.query(StaffLeave.id).filter(StaffLeave.tenant_id == user.tenant_id, StaffLeave.status == "requested",
                                              StaffLeave.ends_on >= date.today()).count() if "catalog.manage" in codes else 0
    writes = "appointments.manage" in codes or (user.staff_id and "own.work" in codes)
    return Alerts(leave_requests=requests, unread=whatsapp.unread_count(db, user) if writes else 0)
