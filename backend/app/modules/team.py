"""Logins for managers and staff."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import EmailStr, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import Role, Staff, User, UserRole, utc_now
from app.modules.common import Input, Output, audit, get_owned, save
from app.modules.sessions import end_all_sessions, role_names
from app.security import hash_password

router = APIRouter(prefix="/team", tags=["team"])
can_manage = require_permission("users.manage")
DUPLICATE = "Someone in your salon already uses this email, or this staff member already has a login"
TeamRole = Literal["manager", "staff", "stylist"]  # staff is the front desk


class MemberUpdate(Input):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    role: TeamRole
    staff_id: UUID | None = None
    is_active: bool = True


class NewPassword(Input):
    model_config = {"str_strip_whitespace": False}
    password: str = Field(min_length=12, max_length=128)


class MemberCreate(NewPassword):
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    role: TeamRole
    staff_id: UUID | None = Field(default=None, description="The staff member whose own appointments this login shows")


class MemberOutput(Output):
    id: UUID
    full_name: str
    email: str
    role: str
    staff_id: UUID | None
    is_active: bool


def _output(db: Session, member: User) -> MemberOutput:
    roles = role_names(db, member)
    return MemberOutput(id=member.id, full_name=member.full_name, email=member.email,
                        role="tenant_owner" if "tenant_owner" in roles else roles[0] if roles else "none",
                        staff_id=member.staff_id, is_active=member.is_active)


def _editable(db: Session, user: User, member_id: UUID) -> User:
    member = get_owned(db, User, member_id, user.tenant_id, "Team member")
    if member.id == user.id or not set(role_names(db, member)) <= {"manager", "staff", "stylist"}:
        raise HTTPException(403, "This login cannot be changed here")
    return member


def _link(db: Session, user: User, member: User, payload: "MemberCreate | MemberUpdate") -> None:
    if payload.staff_id:
        get_owned(db, Staff, payload.staff_id, user.tenant_id, "Staff member")
    elif payload.role == "stylist":
        raise HTTPException(422, "Choose which staff member this login is for")
    member.staff_id = payload.staff_id


def _set_role(db: Session, member: User, role: str) -> None:
    db.query(UserRole).filter(UserRole.user_id == member.id).delete()
    db.add(UserRole(user_id=member.id, role_id=db.query(Role.id).filter(Role.name == role).scalar()))
    db.flush()


@router.get("", response_model=list[MemberOutput])
def list_team(db: Session = Depends(get_db), user: User = Depends(can_manage)):
    members = db.query(User).filter(User.tenant_id == user.tenant_id).order_by(User.created_at)
    return [_output(db, member) for member in members]


@router.post("", response_model=MemberOutput, status_code=201)
def create_member(payload: MemberCreate, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(can_manage)):
    member = User(tenant_id=user.tenant_id, email=str(payload.email).lower(), full_name=payload.full_name.strip(),
                  password_hash=hash_password(payload.password), email_verified_at=utc_now())  # the owner vouches
    _link(db, user, member, payload)
    db.add(member)
    save(db, DUPLICATE)
    _set_role(db, member, payload.role)
    audit(db, request, user, "create", "user", member.id, new=_output(db, member).model_dump(mode="json"))
    db.commit()
    return _output(db, member)


@router.put("/{member_id}", response_model=MemberOutput)
def update_member(member_id: UUID, payload: MemberUpdate, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(can_manage)):
    member = _editable(db, user, member_id)
    old = _output(db, member).model_dump(mode="json")
    member.full_name, member.email, member.is_active = payload.full_name, str(payload.email).lower(), payload.is_active
    _link(db, user, member, payload)
    save(db, DUPLICATE)
    _set_role(db, member, payload.role)
    if not member.is_active:
        end_all_sessions(db, member)
    audit(db, request, user, "update", "user", member.id, old=old, new=_output(db, member).model_dump(mode="json"))
    db.commit()
    return _output(db, member)


@router.post("/{member_id}/password", status_code=204)
def reset_password(member_id: UUID, payload: NewPassword, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(can_manage)):
    """Set a new password for a team member and sign them out everywhere."""
    member = _editable(db, user, member_id)
    member.password_hash = hash_password(payload.password)
    end_all_sessions(db, member)
    audit(db, request, user, "reset_password", "user", member.id)
    db.commit()
