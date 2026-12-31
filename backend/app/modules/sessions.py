"""Staying signed in: rotating refresh tokens in an HttpOnly cookie, and logout."""
import hashlib
import secrets
import time
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import Field
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.dependencies import get_current_user
from app.models import Currency, Permission, RefreshToken, Role, RolePermission, Tenant, User, UserRole, WhatsAppAccount, utc_now
from app.modules.common import Input, as_utc, audit
from app.schemas import SessionResponse, TokenResponse
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(tags=["session"])
COOKIE = "salonsphere_refresh"
COOKIE_PATH = "/api/v1/auth"
# Two tabs can refresh at the same moment with the same cookie. That is not theft.
REUSE_GRACE = timedelta(seconds=10)
MAX_FAILED_LOGINS = 10
FAILED_LOGIN_WINDOW = 15 * 60  # seconds
# Kept in memory: enough for one backend process. Several processes would need a shared store.
_failed_logins: dict[tuple[str, str], list[float]] = {}


def _recent_failures(attempt: tuple[str, str]) -> list[float]:
    return [at for at in _failed_logins.get(attempt, ()) if at > time.monotonic() - FAILED_LOGIN_WINDOW]


def check_login_limit(attempt: tuple[str, str]) -> None:
    if len(_recent_failures(attempt)) >= MAX_FAILED_LOGINS:
        raise HTTPException(429, "Too many failed attempts. Try again in 15 minutes.")


def record_failed_login(attempt: tuple[str, str]) -> None:
    if len(_failed_logins) > 10_000:  # drop old entries so made-up names cannot fill the memory
        for key in [key for key in _failed_logins if not _recent_failures(key)]:
            del _failed_logins[key]
    _failed_logins[attempt] = [*_recent_failures(attempt), time.monotonic()]


def clear_failed_logins(attempt: tuple[str, str]) -> None:
    _failed_logins.pop(attempt, None)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def role_names(db: Session, user: User) -> list[str]:
    query = db.query(Role.name).join(UserRole, UserRole.role_id == Role.id).filter(UserRole.user_id == user.id)
    return [name for (name,) in query]


def permission_codes(db: Session, user: User) -> set[str]:
    query = (
        db.query(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(UserRole, UserRole.role_id == RolePermission.role_id)
        .filter(UserRole.user_id == user.id)
    )
    return {code for (code,) in query}


def can(db: Session, user: User, permission: str) -> bool:
    return permission in permission_codes(db, user)


def issue_token(db: Session, response: Response, cookie: str, path: str, family_id: UUID | None = None, **owner) -> None:
    """Store a new refresh token for user_id or account_id and put it in the cookie."""
    token = secrets.token_urlsafe(48)
    lifetime = timedelta(days=settings.refresh_token_days)
    db.add(RefreshToken(family_id=family_id or uuid4(), token_hash=_hash(token), expires_at=utc_now() + lifetime, **owner))
    response.set_cookie(cookie, token, max_age=int(lifetime.total_seconds()), path=path,
                        httponly=True, secure=settings.cookie_secure, samesite="lax")


def start_session(db: Session, response: Response, user: User, family_id: UUID | None = None) -> None:
    issue_token(db, response, COOKIE, COOKIE_PATH, family_id, user_id=user.id)


def rotate_token(db: Session, token: str | None) -> RefreshToken:
    """Check a refresh token and mark it as used. The caller issues the next one."""
    expired = HTTPException(401, "Please sign in")
    if not token:
        raise expired
    row = db.query(RefreshToken).filter(RefreshToken.token_hash == _hash(token)).with_for_update().first()
    now = utc_now()
    if not row or row.revoked_at or as_utc(row.expires_at) <= now:
        raise expired
    if row.rotated_at and now - as_utc(row.rotated_at) > REUSE_GRACE:
        _revoke_family(db, row.family_id)  # an old token came back: end every copy of this session
        db.commit()
        raise expired
    row.rotated_at = row.rotated_at or now
    return row


def end_session(db: Session, token: str | None) -> None:
    row = db.query(RefreshToken).filter(RefreshToken.token_hash == _hash(token)).first() if token else None
    if row:
        _revoke_family(db, row.family_id)
        db.commit()


def _revoke_family(db: Session, family_id: UUID) -> None:
    db.query(RefreshToken).filter(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None)).update(
        {"revoked_at": utc_now()}
    )


def end_all_sessions(db: Session, user: User) -> None:
    db.query(RefreshToken).filter(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)).update(
        {"revoked_at": utc_now()}
    )


class PasswordChange(Input):
    # Passwords are used exactly as typed, including spaces at the ends.
    model_config = {"str_strip_whitespace": False}
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


@router.post("/auth/password", status_code=204)
def change_password(payload: PasswordChange, request: Request, response: Response, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    """Change your own password. Signs out every other device."""
    attempt = ("password-change", str(user.id))
    check_login_limit(attempt)
    if not verify_password(payload.current_password, user.password_hash):
        record_failed_login(attempt)
        raise HTTPException(422, "Your current password is not correct")
    user.password_hash = hash_password(payload.new_password)
    end_all_sessions(db, user)
    start_session(db, response, user)
    audit(db, request, user, "change_password", "user", user.id)
    db.commit()


@router.post("/auth/refresh", response_model=TokenResponse)
def refresh(response: Response, db: Session = Depends(get_db),
            token: str | None = Cookie(default=None, alias=COOKIE)):
    row = rotate_token(db, token)
    user = db.get(User, row.user_id) if row.user_id else None
    if not user or not user.is_active or db.get(Tenant, user.tenant_id).status != "active":
        raise HTTPException(401, "Please sign in")
    start_session(db, response, user, row.family_id)
    db.commit()
    return TokenResponse(access_token=create_access_token(user.id, user.tenant_id, role_names(db, user)))


@router.post("/auth/logout", status_code=204)
def logout(response: Response, db: Session = Depends(get_db),
           token: str | None = Cookie(default=None, alias=COOKIE)):
    end_session(db, token)
    response.delete_cookie(COOKIE, path=COOKIE_PATH)


@router.get("/session", response_model=SessionResponse)
def session(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Everything the web page needs after sign-in."""
    tenant = db.get(Tenant, user.tenant_id)
    currency = db.query(Currency).filter(Currency.code == tenant.currency_code).one()
    roles, link = role_names(db, user), db.get(WhatsAppAccount, tenant.id)
    return SessionResponse(
        user_name=user.full_name, email=user.email, salon_name=tenant.name, slug=tenant.slug, roles=roles,
        permissions=sorted(permission_codes(db, user)), country_code=tenant.country_code,
        currency_code=currency.code, currency_decimals=currency.decimal_places, timezone_id=tenant.timezone_id, staff_id=user.staff_id,
        whatsapp=bool(link and link.enabled),
    )
