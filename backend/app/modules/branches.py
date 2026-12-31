from datetime import time
from decimal import Decimal
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo, available_timezones

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AfterValidator, Field, field_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import Appointment, Branch, BranchHours, Country, Staff, Tenant, User, utc_now
from app.modules.common import (
    DayHours, Input, Output, audit, check_unique_days, get_owned, normalize_phone, optional_text, replace_hours, save,
)

router = APIRouter(prefix="/branches", tags=["branches"])
FIELDS = ("name", "phone", "whatsapp", "address", "city", "postal_code", "country_code", "timezone_id", "latitude", "longitude",
          "active")


class BranchInput(Input):
    name: str = Field(min_length=2, max_length=200)
    phone: optional_text(40) = None
    whatsapp: optional_text(40) = None
    address: optional_text(300) = None
    city: optional_text(100) = None
    postal_code: optional_text(20) = None
    country_code: str = Field(pattern=r"^[A-Z]{2}$")
    timezone_id: str = Field(max_length=100)
    latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180)
    active: bool = True
    hours: Annotated[list[DayHours], AfterValidator(check_unique_days)]

    @field_validator("timezone_id")
    @classmethod
    def known_zone(cls, value: str) -> str:
        if value not in available_timezones():
            raise ValueError("Unknown time zone")
        return value


class BranchOutput(Output):
    id: UUID
    name: str
    phone: str | None
    whatsapp: str | None
    address: str | None
    city: str | None
    postal_code: str | None
    country_code: str
    timezone_id: str
    latitude: float | None
    longitude: float | None
    active: bool
    hours: list[DayHours]


def add_default_branch(db: Session, tenant: Tenant) -> Branch:
    branch = Branch(tenant_id=tenant.id, name="Main branch", country_code=tenant.country_code,
                    timezone_id=tenant.timezone_id)
    branch.hours = [BranchHours(weekday=day, opens=time(9), closes=time(21)) for day in range(7)]
    db.add(branch)
    db.flush()
    return branch


def branch_zone(branch: Branch) -> ZoneInfo:
    return ZoneInfo(branch.timezone_id)


def _snapshot(branch: Branch) -> dict:
    hours = {str(h.weekday): f"{h.opens:%H:%M}-{h.closes:%H:%M}" for h in sorted(branch.hours, key=lambda h: h.weekday)}
    return {field: getattr(branch, field) for field in FIELDS} | {"hours": hours}


def _apply(db: Session, user: User, branch: Branch, payload: BranchInput) -> None:
    if not db.query(Country).filter(Country.code == payload.country_code, Country.active.is_(True)).first():
        raise HTTPException(422, "Unknown or inactive country")
    if (payload.latitude is None) != (payload.longitude is None):
        raise HTTPException(422, "Give both latitude and longitude, or neither")
    for field in FIELDS:
        setattr(branch, field, getattr(payload, field))
    if payload.latitude is not None:
        branch.latitude, branch.longitude = round(payload.latitude, 6), round(payload.longitude, 6)
    branch.phone = normalize_phone(db, user, payload.phone)
    branch.whatsapp = normalize_phone(db, user, payload.whatsapp)
    replace_hours(branch, BranchHours, payload.hours)


@router.get("", response_model=list[BranchOutput])
def list_branches(db: Session = Depends(get_db), user: User = Depends(require_permission("workspace.read"))):
    return db.query(Branch).filter(Branch.tenant_id == user.tenant_id).order_by(Branch.created_at).all()


@router.get("/options")
def options(db: Session = Depends(get_db), user: User = Depends(require_permission("workspace.read"))):
    countries = db.query(Country).filter(Country.active.is_(True)).order_by(Country.name)
    return {"countries": [{"code": c.code, "name": c.name} for c in countries],
            "timezones": sorted(available_timezones())}


@router.post("", response_model=BranchOutput, status_code=201)
def create_branch(payload: BranchInput, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(require_permission("catalog.manage"))):
    branch = Branch(tenant_id=user.tenant_id)
    _apply(db, user, branch, payload)
    db.add(branch)
    save(db, "A branch with this name already exists")
    audit(db, request, user, "create", "branch", branch.id, new=_snapshot(branch))
    db.commit()
    return branch


@router.put("/{branch_id}", response_model=BranchOutput)
def update_branch(branch_id: UUID, payload: BranchInput, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(require_permission("catalog.manage"))):
    branch = get_owned(db, Branch, branch_id, user.tenant_id, "Branch", lock=True)
    old = _snapshot(branch)
    upcoming = db.query(Appointment.id).filter(
        Appointment.branch_id == branch.id, Appointment.starts_at > utc_now(),
        Appointment.status.in_(("booked", "confirmed")),
    ).first()
    if upcoming and payload.timezone_id != branch.timezone_id:
        raise HTTPException(409, "This branch has upcoming appointments, so its time zone cannot change")
    if branch.active and not payload.active:
        if upcoming:
            raise HTTPException(409, "Move or cancel this branch's upcoming appointments first")
        if db.query(Staff.id).filter(Staff.branch_id == branch.id, Staff.active.is_(True)).first():
            raise HTTPException(409, "Move or deactivate this branch's staff first")
    _apply(db, user, branch, payload)
    save(db, "A branch with this name already exists")
    audit(db, request, user, "update", "branch", branch.id, old=old, new=_snapshot(branch))
    db.commit()
    return branch
