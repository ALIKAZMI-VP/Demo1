"""Booking rules, separate from the API routes."""
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import (
    Appointment, Branch, BranchHours, Customer, Service, SpecialDay, Staff, StaffHours, User, utc_now,
)
from app.modules.branches import branch_zone
from app.modules.common import as_utc, get_owned

FREE_STATUSES = ("cancelled", "no_show")  # these no longer hold the staff member's time
SLOT_STEP = timedelta(minutes=15)
LATE_START = timedelta(minutes=15)  # lets the front desk book a walk-in who just sat down
TAKEN = "This time has just been taken. Choose another slot."
NEXT_STATUS = {
    "booked": ("confirmed", "checked_in", "cancelled", "no_show"),
    "confirmed": ("checked_in", "cancelled", "no_show"),
    "checked_in": ("completed", "cancelled"),
}


def local_to_utc(local: datetime, zone: ZoneInfo) -> datetime:
    """Convert branch time to UTC. Rejects times that clock changes skip or repeat."""
    first, second = local.replace(tzinfo=zone, fold=0), local.replace(tzinfo=zone, fold=1)
    if first.utcoffset() != second.utcoffset():
        raise ValueError("The clocks change at this time. Choose another time.")
    return first.astimezone(UTC)


def day_bounds(day: date, zone: ZoneInfo) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time(), zone).astimezone(UTC)
    return start, datetime.combine(day + timedelta(days=1), time(), zone).astimezone(UTC)


def branch_hours(branch: Branch, day: date) -> "BranchHours | SpecialDay | None":
    """Opening hours on a date. A holiday or special day replaces the weekly hours."""
    special = next((d for d in branch.special_days if d.day == day), None)
    if special:
        return special if special.opens else None
    return next((h for h in branch.hours if h.weekday == day.weekday()), None)


def staff_hours(member: Staff, day: date) -> "StaffHours | None":
    if any(leave.starts_on <= day <= leave.ends_on for leave in member.leave):
        return None
    return next((h for h in member.hours if h.weekday == day.weekday()), None)


def _window(branch: Branch, member: Staff, day: date) -> tuple[time, time] | None:
    """Hours when the branch is open and the staff member is working."""
    opening, shift = branch_hours(branch, day), staff_hours(member, day)
    if not opening or not shift:
        return None
    start, end = max(opening.opens, shift.opens), min(opening.closes, shift.closes)
    return (start, end) if start < end else None


def fit(branch: Branch, member: Staff, local: datetime, minutes: int) -> tuple[datetime, datetime]:
    """Return the UTC start and end, or raise ValueError when the time is not possible."""
    zone = branch_zone(branch)
    window = _window(branch, member, local.date())
    if not window:
        raise ValueError(f"{member.full_name} is not available on this day")
    start = local_to_utc(local, zone)
    end = start + timedelta(minutes=minutes)
    local_end = end.astimezone(zone).replace(tzinfo=None)
    if local < datetime.combine(local.date(), window[0]) or local_end > datetime.combine(local.date(), window[1]):
        raise ValueError(f"{member.full_name} is available {window[0]:%H:%M} to {window[1]:%H:%M} on this day")
    if start < utc_now() - LATE_START:
        raise ValueError("This time is in the past")
    return start, end


def busy_query(db: Session, member: Staff, start: datetime, until: datetime, ignore: UUID | None):
    query = db.query(Appointment.starts_at, Appointment.blocked_until).filter(
        Appointment.staff_id == member.id, Appointment.status.not_in(FREE_STATUSES),
        Appointment.starts_at < until, Appointment.blocked_until > start,
    )
    return query.filter(Appointment.id != ignore) if ignore else query


def load_services(db: Session, user: User, service_ids: list[UUID]) -> list[Service]:
    found = {s.id: s for s in db.query(Service).filter(Service.tenant_id == user.tenant_id,
                                                     Service.id.in_(service_ids))}
    if len(found) != len(set(service_ids)):
        raise HTTPException(404, "Service not found")
    return [found[service_id] for service_id in service_ids]


def check_people(branch: Branch, member: Staff, service_ids: list[UUID], customer: Customer | None = None) -> None:
    if not branch.active:
        raise HTTPException(422, "This branch is not active")
    if not member.active or member.branch_id != branch.id:
        raise HTTPException(422, "This staff member does not work at this branch")
    if not set(service_ids) <= {link.service_id for link in member.service_links}:
        raise HTTPException(422, f"{member.full_name} does not offer all of these services")
    if customer and not customer.active:
        raise HTTPException(422, "This customer is not active")


def reserve(db: Session, branch: Branch, staff_id: UUID, service_ids: list[UUID], local: datetime,
            minutes: int, buffer: int, ignore: UUID | None = None) -> tuple[Staff, datetime, datetime, datetime]:
    """Lock the staff member and check the time is free.

    The lock makes simultaneous requests wait their turn. The database's overlap
    constraint still rejects a clash if anything gets past this check.
    """
    member = get_owned(db, Staff, staff_id, branch.tenant_id, "Staff member", lock=True)
    check_people(branch, member, service_ids)
    try:
        start, end = fit(branch, member, local, minutes)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    until = end + timedelta(minutes=buffer)
    if busy_query(db, member, start, until, ignore).first():
        raise HTTPException(409, TAKEN)
    return member, start, end, until


def free_slots(db: Session, branch: Branch, member: Staff, day: date, minutes: int, buffer: int,
               ignore: UUID | None = None) -> list[str]:
    window = _window(branch, member, day)
    if not window:
        return []
    start_of_day, end_of_day = day_bounds(day, branch_zone(branch))
    busy = [(as_utc(a), as_utc(b)) for a, b in busy_query(db, member, start_of_day, end_of_day + timedelta(days=1), ignore)]
    slots = []
    local, last = datetime.combine(day, window[0]), datetime.combine(day, window[1])
    while local < last:
        try:
            start, end = fit(branch, member, local, minutes)
            until = end + timedelta(minutes=buffer)
            if not any(start < b and until > a for a, b in busy):
                slots.append(local.strftime("%H:%M"))
        except ValueError:
            pass
        local += SLOT_STEP
    return slots
