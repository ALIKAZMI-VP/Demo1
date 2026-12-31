"""Creating a salon with its owner login."""
from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.audit import write_audit
from app.models import Country, Currency, Role, Tenant, TimeZone, User, UserRole, utc_now
from app.modules import branches, recovery
from app.schemas import TenantCreate
from app.security import hash_password

PLATFORM = "system-admin"  # holds logins that manage all salons and belong to none


def create_salon(db: Session, payload: TenantCreate, request: Request | None = None, verified: bool = True) -> dict:
    if payload.slug == PLATFORM or db.query(Tenant).filter(Tenant.slug == payload.slug).first():
        raise HTTPException(status_code=409, detail="This salon code is already taken")
    if not db.query(Country).filter(Country.code == payload.country_code, Country.active.is_(True)).first():
        raise HTTPException(status_code=400, detail="Unknown or inactive country")
    if not db.query(Currency).filter(Currency.code == payload.currency_code, Currency.active.is_(True)).first():
        raise HTTPException(status_code=400, detail="Unknown or inactive currency")
    if not db.query(TimeZone).filter(TimeZone.identifier == payload.timezone_id, TimeZone.active.is_(True)).first():
        raise HTTPException(status_code=400, detail="Unknown or inactive time zone")

    tenant = Tenant(
        name=payload.name,
        slug=payload.slug,
        country_code=payload.country_code,
        currency_code=payload.currency_code,
        timezone_id=payload.timezone_id,
    )
    db.add(tenant)
    db.flush()
    owner = User(
        tenant_id=tenant.id,
        email=str(payload.owner_email).lower(),
        full_name=payload.owner_name,
        password_hash=hash_password(payload.owner_password),
        email_verified_at=utc_now() if verified else None,
    )
    db.add(owner)
    db.flush()
    if recovery.must_verify(owner):
        recovery.send_link(db, owner, "verify")
    role = db.query(Role).filter(Role.name == "tenant_owner").one()
    db.add(UserRole(user_id=owner.id, role_id=role.id))
    branches.add_default_branch(db, tenant)
    write_audit(
        db,
        action="create",
        entity="tenant",
        entity_id=tenant.id,
        tenant_id=tenant.id,
        user_id=owner.id,
        new_values={"name": tenant.name, "slug": tenant.slug},
        request=request,
    )
    db.commit()
    db.refresh(tenant)
    return {"id": tenant.id, "name": tenant.name, "slug": tenant.slug, "check_email": recovery.must_verify(owner)}
