"""One-time email links: confirm an address, or choose a new password. For salon logins and customer accounts."""
import hashlib
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import EmailStr, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import CustomerAccount, EmailToken, RefreshToken, Tenant, User, utc_now
from app.modules import messages, sessions
from app.modules.common import Input, as_utc
from app.modules.limits import Limit
from app.security import hash_password

router = APIRouter(tags=["recovery"])
email_limit = Limit(10, 3600)  # requests that send an email, from one address
LIFETIME = {"verify": timedelta(hours=48), "reset": timedelta(hours=1)}
Owner = User | CustomerAccount


def must_verify(owner: Owner) -> bool:
    """Addresses can only be confirmed when this server can send email."""
    return bool(settings.smtp_host) and owner.email_verified_at is None


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _of(owner: Owner) -> dict:
    return {"user_id": owner.id} if isinstance(owner, User) else {"account_id": owner.id}


def send_link(db: Session, owner: Owner, purpose: str) -> None:
    """Email a new link. Earlier links for the same purpose stop working."""
    db.query(EmailToken).filter_by(purpose=purpose, **_of(owner)).delete()
    db.query(EmailToken).filter(EmailToken.expires_at < utc_now()).delete()
    token = secrets.token_urlsafe(32)
    db.add(EmailToken(purpose=purpose, token_hash=_hash(token), expires_at=utc_now() + LIFETIME[purpose], **_of(owner)))
    # After "#", so the secret never reaches a server log.
    link = f"{settings.public_url.rstrip('/')}/{purpose}#{token}"
    if purpose == "verify":
        messages.queue_account_email(db, owner.email, "Confirm your email address", [
            "Please confirm that this is your email address:", link, "", "The link works for 48 hours.",
            "If you did not sign up, ignore this email."])
    else:
        messages.queue_account_email(db, owner.email, "Choose a new password", [
            "Choose a new password here:", link, "", "The link works once, for one hour.",
            "If you did not ask for this, ignore this email. Your password stays the same."])


def _use(db: Session, token: str, purpose: str) -> Owner:
    row = db.query(EmailToken).filter(EmailToken.token_hash == _hash(token), EmailToken.purpose == purpose
                                      ).with_for_update().first()
    if not row or as_utc(row.expires_at) <= utc_now():
        raise HTTPException(400, "This link has expired or was already used. Ask for a new one.")
    owner = db.get(User, row.user_id) if row.user_id else db.get(CustomerAccount, row.account_id)
    db.delete(row)
    return owner


class SalonEmail(Input):
    tenant_slug: str = Field(max_length=100)
    email: EmailStr


class LinkToken(Input):
    token: str = Field(max_length=200)


class NewPassword(LinkToken):
    model_config = {"str_strip_whitespace": False}
    password: str = Field(min_length=12, max_length=128)


def _salon_user(db: Session, payload: SalonEmail) -> User | None:
    return db.query(User).join(Tenant, Tenant.id == User.tenant_id).filter(
        Tenant.slug == payload.tenant_slug.lower(), Tenant.status == "active", User.is_active.is_(True),
        User.email == str(payload.email).lower()).first()


@router.post("/auth/forgot", status_code=204, dependencies=[Depends(email_limit)])
def forgot(payload: SalonEmail, db: Session = Depends(get_db)):
    """Same reply whether or not the login exists."""
    if user := _salon_user(db, payload):
        send_link(db, user, "reset")
    db.commit()


@router.post("/auth/resend", status_code=204, dependencies=[Depends(email_limit)])
def resend(payload: SalonEmail, db: Session = Depends(get_db)):
    user = _salon_user(db, payload)
    if user and not user.email_verified_at:
        send_link(db, user, "verify")
    db.commit()


@router.post("/links/verify")
def verify(payload: LinkToken, db: Session = Depends(get_db)):
    owner = _use(db, payload.token, "verify")
    owner.email_verified_at = owner.email_verified_at or utc_now()
    db.commit()
    return {"kind": "salon" if isinstance(owner, User) else "customer"}


@router.post("/links/reset")
def reset(payload: NewPassword, db: Session = Depends(get_db)):
    """Set the password, sign out everywhere, and unlock the login."""
    owner = _use(db, payload.token, "reset")
    owner.password_hash = hash_password(payload.password)
    owner.email_verified_at = owner.email_verified_at or utc_now()  # the link proved the address
    db.query(RefreshToken).filter(RefreshToken.revoked_at.is_(None)).filter_by(**_of(owner)).update({"revoked_at": utc_now()})
    salon = isinstance(owner, User)
    sessions.clear_failed_logins((db.get(Tenant, owner.tenant_id).slug if salon else "customer", owner.email))
    db.commit()
    return {"kind": "salon" if salon else "customer"}
