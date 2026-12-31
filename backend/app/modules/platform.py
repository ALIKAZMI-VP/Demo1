"""For the person who runs the whole system: all salons, and messages from the front page."""
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.audit import write_audit
from app.database import get_db
from app.dependencies import require_permission
from app.models import Appointment, Branch, Enquiry, RefreshToken, Role, Tenant, TenantSettings, User, UserRole, utc_now
from app.modules.common import Input, Output, as_utc, audit
from app.modules.sessions import end_all_sessions
from app.modules.signup import PLATFORM, create_salon
from app.schemas import TenantCreate
from app.security import hash_password

router = APIRouter(prefix="/platform", tags=["platform"])
admin = require_permission("platform.manage")


class SalonRow(Output):
    id: UUID
    name: str
    slug: str
    status: str
    country_code: str
    created_on: str
    owner_name: str | None
    owner_email: str | None
    branches: int
    appointments: int  # started in the last 30 days or booked ahead
    online: bool


class SalonList(Output):
    total: int
    active: int
    items: list[SalonRow]


class StatusInput(Input):
    status: Literal["active", "suspended"]


class SalonName(Input):
    name: str = Field(min_length=2, max_length=200)


class OwnerPassword(Input):
    model_config = {"str_strip_whitespace": False}
    password: str = Field(min_length=12, max_length=128)


class Summary(Output):
    active: int
    suspended: int
    new_this_month: int  # last 30 days
    appointments: int  # booked in the last 30 days, all salons
    new_enquiries: int


class EnquiryOutput(Output):
    id: UUID
    name: str
    phone: str | None
    email: str | None
    salon: str | None
    message: str
    status: str
    created_at: datetime


class EnquiryStatus(Input):
    status: Literal["new", "done"]


def _salon(db: Session, tenant_id: UUID) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if not tenant or tenant.slug == PLATFORM:
        raise HTTPException(404, "Salon not found")
    return tenant


def _enquiry(db: Session, enquiry_id: UUID) -> Enquiry:
    row = db.get(Enquiry, enquiry_id)
    if not row:
        raise HTTPException(404, "Message not found")
    return row


@router.get("/summary", response_model=Summary)
def summary(db: Session = Depends(get_db), user: User = Depends(admin)):
    month = utc_now() - timedelta(days=30)
    salons = db.query(Tenant).filter(Tenant.slug != PLATFORM)
    return Summary(active=salons.filter(Tenant.status == "active").count(),
                   suspended=salons.filter(Tenant.status == "suspended").count(),
                   new_this_month=salons.filter(Tenant.created_at > month).count(),
                   appointments=db.query(Appointment.id).filter(Appointment.created_at > month).count(),
                   new_enquiries=db.query(Enquiry.id).filter(Enquiry.status == "new").count())


@router.get("/enquiries", response_model=list[EnquiryOutput])
def list_enquiries(db: Session = Depends(get_db), user: User = Depends(admin)):
    """The latest 200, unanswered first."""
    rows = db.query(Enquiry).order_by(Enquiry.status.desc(), Enquiry.created_at.desc()).limit(200)
    return [EnquiryOutput.model_validate(row).model_copy(update={"created_at": as_utc(row.created_at)}) for row in rows]


@router.put("/enquiries/{enquiry_id}", status_code=204)
def answer_enquiry(enquiry_id: UUID, payload: EnquiryStatus, db: Session = Depends(get_db), user: User = Depends(admin)):
    _enquiry(db, enquiry_id).status = payload.status
    db.commit()


@router.delete("/enquiries/{enquiry_id}", status_code=204)
def delete_enquiry(enquiry_id: UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    db.delete(_enquiry(db, enquiry_id))
    audit(db, request, user, "delete", "enquiry", enquiry_id)
    db.commit()


@router.post("/salons", status_code=201)
def add_salon(payload: TenantCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    """Works even when owners cannot sign up themselves. You vouch for the owner's email address."""
    made = create_salon(db, payload, request, verified=True)
    audit(db, request, user, "create", "tenant", made["id"], new={"name": made["name"], "slug": made["slug"]})
    db.commit()
    return {"slug": made["slug"]}


@router.put("/salons/{tenant_id}", status_code=204)
def rename(tenant_id: UUID, payload: SalonName, request: Request, db: Session = Depends(get_db), user: User = Depends(admin)):
    tenant = _salon(db, tenant_id)
    audit(db, request, user, "update", "tenant", tenant.id, old={"name": tenant.name}, new={"name": payload.name})
    tenant.name = payload.name
    db.commit()


@router.post("/salons/{tenant_id}/owner-password", status_code=204)
def owner_password(tenant_id: UUID, payload: OwnerPassword, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(admin)):
    """For an owner who is locked out. Written in that salon's activity log too."""
    tenant = _salon(db, tenant_id)
    owner = db.query(User).join(UserRole, UserRole.user_id == User.id).join(Role, Role.id == UserRole.role_id).filter(
        User.tenant_id == tenant.id, Role.name == "tenant_owner").order_by(User.created_at).first()
    if not owner:
        raise HTTPException(404, "This salon has no owner login")
    if owner.id == user.id:
        raise HTTPException(409, "Change your own password under My password")
    owner.password_hash = hash_password(payload.password)
    end_all_sessions(db, owner)
    for salon_id in {user.tenant_id, tenant.id}:
        write_audit(db, action="reset_password", entity="user", entity_id=owner.id, tenant_id=salon_id, user_id=user.id,
                    request=request)
    db.commit()


@router.get("/salons", response_model=SalonList)
def list_salons(search: str = Query(default="", max_length=100), limit: int = Query(default=25, ge=1, le=100),
                offset: int = Query(default=0, ge=0), db: Session = Depends(get_db), user: User = Depends(admin)):
    """Counts only. A salon's customers and money stay private to that salon."""
    query = db.query(Tenant).filter(Tenant.slug != PLATFORM)
    if text := search.strip():
        query = query.filter(or_(Tenant.name.icontains(text, autoescape=True), Tenant.slug.icontains(text, autoescape=True)))
    rows = query.order_by(Tenant.created_at.desc()).offset(offset).limit(limit).all()
    ids = [row.id for row in rows]

    def counts(model, *filters) -> dict[UUID, int]:
        return dict(db.query(model.tenant_id, func.count()).filter(model.tenant_id.in_(ids), *filters).group_by(model.tenant_id).all())

    branches = counts(Branch, Branch.active.is_(True))
    booked = counts(Appointment, Appointment.starts_at > utc_now() - timedelta(days=30))
    online = {t for (t,) in db.query(TenantSettings.tenant_id).filter(TenantSettings.online_booking.is_(True))}
    owners = {u.tenant_id: u for u in db.query(User).join(UserRole, UserRole.user_id == User.id).join(
        Role, Role.id == UserRole.role_id).filter(User.tenant_id.in_(ids), Role.name == "tenant_owner")}
    return SalonList(total=query.count(), active=db.query(Tenant).filter(Tenant.status == "active", Tenant.slug != PLATFORM).count(), items=[SalonRow(
        id=t.id, name=t.name, slug=t.slug, status=t.status, country_code=t.country_code, created_on=f"{t.created_at:%Y-%m-%d}",
        owner_name=owners[t.id].full_name if t.id in owners else None, owner_email=owners[t.id].email if t.id in owners else None,
        branches=branches.get(t.id, 0), appointments=booked.get(t.id, 0), online=t.id in online) for t in rows])


@router.post("/salons/{tenant_id}/status", status_code=204)
def change_status(tenant_id: UUID, payload: StatusInput, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(admin)):
    """A suspended salon cannot sign in and disappears from the public pages. Nothing is deleted."""
    tenant = _salon(db, tenant_id)
    if tenant.id == user.tenant_id:
        raise HTTPException(409, "You cannot suspend your own salon")
    audit(db, request, user, "status", "tenant", tenant.id, old={"status": tenant.status}, new={"status": payload.status})
    tenant.status = payload.status
    if payload.status == "suspended":
        users = db.query(User.id).filter(User.tenant_id == tenant.id)
        db.query(RefreshToken).filter(RefreshToken.user_id.in_(users), RefreshToken.revoked_at.is_(None)).update(
            {"revoked_at": utc_now()}, synchronize_session=False)
    db.commit()
