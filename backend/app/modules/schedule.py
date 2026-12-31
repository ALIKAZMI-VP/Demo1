"""Holidays and special hours, staff leave, and attendance."""
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import Appointment, Attendance, Branch, SpecialDay, Staff, StaffLeave, User, utc_now
from app.modules import booking
from app.modules.appointments import local_minute
from app.modules.branches import branch_zone
from app.modules.common import ClockTime, Input, Output, as_utc, audit, get_owned, optional_text, save, to_local

router = APIRouter(tags=["schedule"])
can_read = require_permission("workspace.read")
can_manage = require_permission("catalog.manage")
at_desk = require_permission("appointments.manage")


class SpecialDayInput(Input):
    day: date
    opens: ClockTime | None = Field(default=None, description="Empty means closed all day")
    closes: ClockTime | None = None
    note: optional_text(200) = None

    @model_validator(mode="after")
    def check(self):
        if (self.opens is None) != (self.closes is None):
            raise ValueError("Give both times, or neither for a closed day")
        if self.opens and self.closes <= self.opens:
            raise ValueError("Closing time must be after opening time")
        return self


class SpecialDayOutput(Output):
    id: UUID
    branch_id: UUID
    day: date
    opens: ClockTime | None
    closes: ClockTime | None
    note: str | None


class LeaveInput(Input):
    staff_id: UUID
    starts_on: date
    ends_on: date
    kind: Literal["annual", "sick", "unpaid", "other"]
    note: optional_text(300) = None

    @model_validator(mode="after")
    def check(self):
        if self.ends_on < self.starts_on:
            raise ValueError("The last day must not be before the first day")
        if (self.ends_on - self.starts_on).days > 366:
            raise ValueError("Enter at most one year at a time")
        return self


class LeaveOutput(Output):
    id: UUID
    staff_id: UUID
    staff_name: str
    starts_on: date
    ends_on: date
    kind: str
    note: str | None
    status: str


class Decision(Input):
    approve: bool


class Affected(Output):
    affected: int  # upcoming appointments that no longer fit


class Hours(Output):
    opens: ClockTime
    closes: ClockTime


class DayPlan(Output):
    branch: Hours | None
    note: str | None
    staff: dict[UUID, Hours | None]
    on_leave: list[UUID]


class ClockInput(Input):
    staff_id: UUID


class AttendanceInput(Input):
    local_in: datetime
    local_out: datetime | None = None
    note: optional_text(300) = None

    @field_validator("local_in", "local_out")
    @classmethod
    def minute(cls, value: datetime | None) -> datetime | None:
        return local_minute(value) if value else None


class AttendanceOutput(Output):
    id: UUID
    staff_id: UUID
    staff_name: str
    local_in: str
    local_out: str | None
    minutes: int | None
    note: str | None


def _upcoming(db: Session, start: date, end: date, zone: ZoneInfo, *filters) -> int:
    return db.query(Appointment.id).filter(
        *filters, Appointment.status.in_(("booked", "confirmed")), Appointment.starts_at > utc_now(),
        Appointment.starts_at >= booking.day_bounds(start, zone)[0],
        Appointment.starts_at < booking.day_bounds(end, zone)[1]).count()


@router.get("/day-plan", response_model=DayPlan)
def day_plan(branch_id: UUID, day: date, db: Session = Depends(get_db), user: User = Depends(can_read)):
    """Real opening and working hours on one date, after holidays and leave."""
    branch = get_owned(db, Branch, branch_id, user.tenant_id, "Branch")
    team = db.query(Staff).filter(Staff.tenant_id == user.tenant_id, Staff.branch_id == branch.id, Staff.active.is_(True)).all()
    special = next((item for item in branch.special_days if item.day == day), None)
    return DayPlan(
        branch=booking.branch_hours(branch, day), note=special.note if special else None,
        staff={person.id: booking.staff_hours(person, day) for person in team},
        on_leave=[p.id for p in team if any(leave.starts_on <= day <= leave.ends_on for leave in p.leave)])


@router.get("/branches/{branch_id}/special-days", response_model=list[SpecialDayOutput])
def list_special_days(branch_id: UUID, db: Session = Depends(get_db), user: User = Depends(can_read)):
    branch = get_owned(db, Branch, branch_id, user.tenant_id, "Branch")
    today = datetime.now(branch_zone(branch)).date()
    return [item for item in branch.special_days if item.day >= today]


@router.post("/branches/{branch_id}/special-days", response_model=Affected, status_code=201)
def add_special_day(branch_id: UUID, payload: SpecialDayInput, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(can_manage)):
    """Appointments already booked stay. The reply says how many need your attention."""
    branch = get_owned(db, Branch, branch_id, user.tenant_id, "Branch")
    row = SpecialDay(tenant_id=user.tenant_id, branch_id=branch.id, day=payload.day, opens=payload.opens,
                     closes=payload.closes, note=payload.note)
    db.add(row)
    save(db, "This day is already in the list. Remove it first.")
    audit(db, request, user, "create", "special_day", row.id, new=payload.model_dump(mode="json"))
    db.commit()
    zone = branch_zone(branch)
    start, end = booking.day_bounds(payload.day, zone)
    rows = db.query(Appointment).filter(
        Appointment.tenant_id == user.tenant_id, Appointment.branch_id == branch.id,
        Appointment.status.in_(("booked", "confirmed")), Appointment.starts_at > utc_now(),
        Appointment.starts_at >= start, Appointment.starts_at < end)
    outside = [r for r in rows if not payload.opens or to_local(r.starts_at, zone)[11:] < f"{payload.opens:%H:%M}"
               or to_local(r.ends_at, zone)[11:] > f"{payload.closes:%H:%M}"]
    return {"affected": len(outside)}


@router.delete("/special-days/{day_id}", status_code=204)
def remove_special_day(day_id: UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(can_manage)):
    row = get_owned(db, SpecialDay, day_id, user.tenant_id, "Day")
    audit(db, request, user, "delete", "special_day", row.id, old={"day": row.day, "note": row.note})
    db.delete(row)
    db.commit()


@router.get("/leave", response_model=list[LeaveOutput])
def list_leave(db: Session = Depends(get_db), user: User = Depends(can_read)):
    """Leave from 30 days ago onwards."""
    rows = db.query(StaffLeave, Staff).join(Staff, Staff.id == StaffLeave.staff_id).filter(
        StaffLeave.tenant_id == user.tenant_id, StaffLeave.ends_on >= date.today() - timedelta(days=30),
    ).order_by(StaffLeave.starts_on)
    return [LeaveOutput(id=row.id, staff_id=row.staff_id, staff_name=person.full_name, starts_on=row.starts_on,
                        ends_on=row.ends_on, kind=row.kind, note=row.note, status=row.status) for row, person in rows]


@router.post("/leave", response_model=Affected, status_code=201)
def add_leave(payload: LeaveInput, request: Request, db: Session = Depends(get_db), user: User = Depends(can_manage)):
    person = get_owned(db, Staff, payload.staff_id, user.tenant_id, "Staff member", lock=True)
    if any(leave.starts_on <= payload.ends_on and leave.ends_on >= payload.starts_on for leave in person.leave):
        raise HTTPException(409, f"{person.full_name} already has leave in this period")
    row = StaffLeave(tenant_id=user.tenant_id, **payload.model_dump())
    db.add(row)
    db.flush()
    audit(db, request, user, "create", "staff_leave", row.id, new=payload.model_dump(mode="json"))
    db.commit()
    zone = branch_zone(db.get(Branch, person.branch_id))
    return {"affected": _upcoming(db, payload.starts_on, payload.ends_on, zone, Appointment.staff_id == person.id)}


@router.post("/leave/{leave_id}/decision", response_model=Affected)
def decide(leave_id: UUID, payload: Decision, request: Request, db: Session = Depends(get_db),
           user: User = Depends(can_manage)):
    """Approve or decline what a staff member asked for. Approving closes those days in the calendar."""
    row = get_owned(db, StaffLeave, leave_id, user.tenant_id, "Leave")
    person = get_owned(db, Staff, row.staff_id, user.tenant_id, "Staff member", lock=True)
    db.refresh(row)
    if row.status != "requested":
        raise HTTPException(409, "This request was already answered")
    if payload.approve and any(l.starts_on <= row.ends_on and l.ends_on >= row.starts_on for l in person.leave):
        raise HTTPException(409, f"{person.full_name} already has leave in this period")
    row.status = "approved" if payload.approve else "declined"
    audit(db, request, user, "approve" if payload.approve else "decline", "staff_leave", row.id,
          new={"staff_id": person.id, "starts_on": row.starts_on, "ends_on": row.ends_on})
    db.commit()
    if not payload.approve:
        return {"affected": 0}
    zone = branch_zone(db.get(Branch, person.branch_id))
    return {"affected": _upcoming(db, row.starts_on, row.ends_on, zone, Appointment.staff_id == person.id)}


@router.delete("/leave/{leave_id}", status_code=204)
def remove_leave(leave_id: UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(can_manage)):
    row = get_owned(db, StaffLeave, leave_id, user.tenant_id, "Leave")
    audit(db, request, user, "delete", "staff_leave", row.id,
          old={"staff_id": row.staff_id, "starts_on": row.starts_on, "ends_on": row.ends_on})
    db.delete(row)
    db.commit()


def _attendance(row: Attendance, person: Staff, zone: ZoneInfo) -> AttendanceOutput:
    minutes = int((as_utc(row.clock_out) - as_utc(row.clock_in)).total_seconds() // 60) if row.clock_out else None
    return AttendanceOutput(id=row.id, staff_id=row.staff_id, staff_name=person.full_name,
                            local_in=to_local(row.clock_in, zone), minutes=minutes, note=row.note,
                            local_out=to_local(row.clock_out, zone) if row.clock_out else None)


@router.get("/attendance", response_model=list[AttendanceOutput])
def list_attendance(branch_id: UUID, start: date, end: date, db: Session = Depends(get_db),
                    user: User = Depends(at_desk)):
    branch = get_owned(db, Branch, branch_id, user.tenant_id, "Branch")
    if end < start or (end - start).days > 92:
        raise HTTPException(422, "Choose a period of up to three months")
    zone = branch_zone(branch)
    rows = db.query(Attendance, Staff).join(Staff, Staff.id == Attendance.staff_id).filter(
        Attendance.tenant_id == user.tenant_id, Attendance.branch_id == branch.id,
        Attendance.clock_in >= booking.day_bounds(start, zone)[0], Attendance.clock_in < booking.day_bounds(end, zone)[1],
    ).order_by(Attendance.clock_in.desc())
    return [_attendance(row, person, zone) for row, person in rows]


@router.post("/attendance/clock", response_model=AttendanceOutput)
def clock(payload: ClockInput, request: Request, db: Session = Depends(get_db), user: User = Depends(at_desk)):
    """Clock in, or clock out if the person is already in."""
    return clock_person(db, request, user, payload.staff_id)


def clock_person(db: Session, request: Request, user: User, staff_id: UUID) -> AttendanceOutput:
    person = get_owned(db, Staff, staff_id, user.tenant_id, "Staff member", lock=True)
    if not person.active:
        raise HTTPException(422, "This staff member is not active")
    row = db.query(Attendance).filter(Attendance.staff_id == person.id, Attendance.clock_out.is_(None)).first()
    if row:
        row.clock_out = max(utc_now(), as_utc(row.clock_in) + timedelta(seconds=1))
    else:
        row = Attendance(tenant_id=user.tenant_id, staff_id=person.id, branch_id=person.branch_id, clock_in=utc_now())
        db.add(row)
    save(db, "Someone else clocked this person at the same moment")
    audit(db, request, user, "clock_out" if row.clock_out else "clock_in", "attendance", row.id, new={"staff_id": person.id})
    db.commit()
    return _attendance(row, person, branch_zone(db.get(Branch, row.branch_id)))


@router.put("/attendance/{attendance_id}", response_model=AttendanceOutput)
def correct(attendance_id: UUID, payload: AttendanceInput, request: Request, db: Session = Depends(get_db),
            user: User = Depends(can_manage)):
    row = get_owned(db, Attendance, attendance_id, user.tenant_id, "Record")
    person, zone = db.get(Staff, row.staff_id), branch_zone(db.get(Branch, row.branch_id))
    old = {"clock_in": as_utc(row.clock_in), "clock_out": as_utc(row.clock_out) if row.clock_out else None}
    start = payload.local_in.replace(tzinfo=zone).astimezone(UTC)
    end = payload.local_out.replace(tzinfo=zone).astimezone(UTC) if payload.local_out else None
    if start > utc_now() or (end and not timedelta(0) < end - start <= timedelta(hours=24)):
        raise HTTPException(422, "Check the times. A shift can last up to 24 hours.")
    row.clock_in, row.clock_out, row.note = start, end, payload.note
    save(db, "This person is already clocked in")
    audit(db, request, user, "update", "attendance", row.id, old=old, new={"clock_in": start, "clock_out": end})
    db.commit()
    return _attendance(row, person, zone)


@router.delete("/attendance/{attendance_id}", status_code=204)
def remove_attendance(attendance_id: UUID, request: Request, db: Session = Depends(get_db),
                      user: User = Depends(can_manage)):
    row = get_owned(db, Attendance, attendance_id, user.tenant_id, "Record")
    audit(db, request, user, "delete", "attendance", row.id, old={"staff_id": row.staff_id, "clock_in": row.clock_in})
    db.delete(row)
    db.commit()
