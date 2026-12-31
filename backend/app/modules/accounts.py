"""Customer accounts: sign up, sign in, own appointments and favourite salons."""
import re
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response
from pydantic import EmailStr, Field
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Appointment, Customer, CustomerAccount, Favorite, RefreshToken, Tenant, utc_now
from app.modules import sessions
from app.modules.common import Input, Output
from app.modules.limits import Limit
from app.modules.recovery import email_limit, must_verify, send_link
from app.schemas import TokenResponse
from app.security import create_customer_token, decode_token, hash_password, verify_nothing, verify_password

router = APIRouter(prefix="/account", tags=["customer account"])
COOKIE, COOKIE_PATH = "salonsphere_customer", "/api/v1/account"
login_limit = Limit(60, 300)


class Login(Input):
    email: EmailStr
    password: str = Field(max_length=128)


class Profile(Input):
    full_name: str = Field(min_length=2, max_length=200)
    phone: str = Field(min_length=7, max_length=40)


class Signup(Profile):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class EmailOnly(Input):
    email: EmailStr


class PasswordOnly(Input):
    password: str = Field(max_length=128)


class PasswordChange(PasswordOnly):
    new_password: str = Field(min_length=12, max_length=128)


class SignupResult(Output):
    status: str  # "signed_in", or "check_email" when the address must be confirmed first
    access_token: str | None = None


class FavoriteSalon(Output):
    slug: str
    name: str


class AccountOutput(Output):
    email: str
    full_name: str
    phone: str
    favorites: list[str]
    favorite_salons: list[FavoriteSalon]


def international_phone(phone: str) -> str:
    """An account works in every country, so the calling code cannot be guessed."""
    digits = re.sub(r"[\s().\-]", "", phone)
    digits = "+" + digits[2:] if digits.startswith("00") else digits
    if not re.fullmatch(r"\+[1-9]\d{6,14}", digits):
        raise HTTPException(422, "Enter your phone number with the country code, for example +923001234567")
    return digits


def optional_account(db: Session = Depends(get_db), authorization: str | None = Header(default=None)
                     ) -> CustomerAccount | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    try:
        payload = decode_token(authorization.split(" ", 1)[1])
    except Exception as error:
        raise HTTPException(401, "Please sign in") from error
    account = db.get(CustomerAccount, UUID(payload["sub"])) if payload.get("type") == "customer" else None
    if not account:
        raise HTTPException(401, "Please sign in")
    return account


def current_account(account: CustomerAccount | None = Depends(optional_account)) -> CustomerAccount:
    if not account:
        raise HTTPException(401, "Please sign in")
    return account


def _start(db: Session, response: Response, account: CustomerAccount, family_id: UUID | None = None) -> str:
    sessions.issue_token(db, response, COOKIE, COOKIE_PATH, family_id, account_id=account.id)
    return create_customer_token(account.id)


@router.post("/signup", response_model=SignupResult, dependencies=[Depends(email_limit)])
def signup(payload: Signup, response: Response, db: Session = Depends(get_db)):
    """With email set up, the reply never tells whether the address already has an account."""
    email, phone, password_hash = str(payload.email).lower(), international_phone(payload.phone), hash_password(payload.password)
    account = db.query(CustomerAccount).filter(CustomerAccount.email == email).first()
    if not account:
        account = CustomerAccount(email=email, full_name=payload.full_name, phone=phone, password_hash=password_hash)
        try:
            with db.begin_nested():
                db.add(account)
        except IntegrityError:  # signed up twice at the same moment
            account = db.query(CustomerAccount).filter(CustomerAccount.email == email).one()
        else:
            if not settings.smtp_host:
                token = _start(db, response, account)
                db.commit()
                return SignupResult(status="signed_in", access_token=token)
            send_link(db, account, "verify")
            db.commit()
            return SignupResult(status="check_email")
    if not settings.smtp_host:
        raise HTTPException(409, "This email already has an account. Sign in instead.")
    # Already verified: a reset link tells the real owner. Otherwise send the confirmation again.
    send_link(db, account, "verify" if must_verify(account) else "reset")
    db.commit()
    return SignupResult(status="check_email")


@router.post("/login", response_model=TokenResponse, dependencies=[Depends(login_limit)])
def login(payload: Login, response: Response, db: Session = Depends(get_db)):
    email = str(payload.email).lower()
    attempt = ("customer", email)
    sessions.check_login_limit(attempt)
    account = db.query(CustomerAccount).filter(CustomerAccount.email == email).first()
    if not account:
        verify_nothing(payload.password)
    if not account or not verify_password(payload.password, account.password_hash):
        sessions.record_failed_login(attempt)
        raise HTTPException(401, "Wrong email or password")
    if must_verify(account):
        raise HTTPException(403, "Confirm your email address first. We sent you a link when you signed up.")
    sessions.clear_failed_logins(attempt)
    token = _start(db, response, account)
    db.commit()
    return TokenResponse(access_token=token)


@router.post("/refresh", response_model=TokenResponse)
def refresh(response: Response, db: Session = Depends(get_db), token: str | None = Cookie(default=None, alias=COOKIE)):
    row = sessions.rotate_token(db, token)
    account = db.get(CustomerAccount, row.account_id) if row.account_id else None
    if not account:
        raise HTTPException(401, "Please sign in")
    access = _start(db, response, account, row.family_id)
    db.commit()
    return TokenResponse(access_token=access)


@router.post("/logout", status_code=204)
def logout(response: Response, db: Session = Depends(get_db), token: str | None = Cookie(default=None, alias=COOKIE)):
    sessions.end_session(db, token)
    response.delete_cookie(COOKIE, path=COOKIE_PATH)


@router.post("/forgot", status_code=204, dependencies=[Depends(email_limit)])
def forgot(payload: EmailOnly, db: Session = Depends(get_db)):
    if account := db.query(CustomerAccount).filter(CustomerAccount.email == str(payload.email).lower()).first():
        send_link(db, account, "reset")
    db.commit()


@router.post("/resend", status_code=204, dependencies=[Depends(email_limit)])
def resend(payload: EmailOnly, db: Session = Depends(get_db)):
    account = db.query(CustomerAccount).filter(CustomerAccount.email == str(payload.email).lower()).first()
    if account and not account.email_verified_at:
        send_link(db, account, "verify")
    db.commit()


@router.get("", response_model=AccountOutput)
def me(account: CustomerAccount = Depends(current_account), db: Session = Depends(get_db)):
    saved = db.query(Tenant).join(Favorite, Favorite.tenant_id == Tenant.id).filter(
        Favorite.account_id == account.id).order_by(Tenant.name).all()
    return AccountOutput(email=account.email, full_name=account.full_name, phone=account.phone,
                         favorites=[salon.slug for salon in saved],
                         favorite_salons=[FavoriteSalon(slug=salon.slug, name=salon.name) for salon in saved])


@router.put("", response_model=AccountOutput)
def update(payload: Profile, account: CustomerAccount = Depends(current_account), db: Session = Depends(get_db)):
    account.full_name, account.phone = payload.full_name, international_phone(payload.phone)
    db.commit()
    return me(account, db)


def _check_password(account: CustomerAccount, password: str) -> None:
    attempt = ("password-change", str(account.id))
    sessions.check_login_limit(attempt)
    if not verify_password(password, account.password_hash):
        sessions.record_failed_login(attempt)
        raise HTTPException(422, "Your current password is not correct")


@router.post("/password", status_code=204)
def change_password(payload: PasswordChange, response: Response, account: CustomerAccount = Depends(current_account),
                    db: Session = Depends(get_db)):
    _check_password(account, payload.password)
    account.password_hash = hash_password(payload.new_password)
    db.query(RefreshToken).filter(RefreshToken.account_id == account.id, RefreshToken.revoked_at.is_(None)).update(
        {"revoked_at": utc_now()})
    _start(db, response, account)
    db.commit()


@router.post("/delete", status_code=204)
def delete(payload: PasswordOnly, response: Response, account: CustomerAccount = Depends(current_account),
           db: Session = Depends(get_db)):
    """Remove the login. Each salon keeps its own record of past visits and invoices."""
    _check_password(account, payload.password)
    db.query(Customer).filter(Customer.account_id == account.id).update({"account_id": None})
    db.query(Appointment).filter(Appointment.account_id == account.id).update({"account_id": None})
    db.expire_all()
    db.query(CustomerAccount).filter(CustomerAccount.id == account.id).delete()
    db.commit()
    response.delete_cookie(COOKIE, path=COOKIE_PATH)


def own_appointments(db: Session, account: CustomerAccount):
    """Booked with this account, or by the salon for a customer record linked to it."""
    linked = db.query(Customer.id).filter(Customer.account_id == account.id)
    return db.query(Appointment).filter(or_(Appointment.account_id == account.id, Appointment.customer_id.in_(linked)))


@router.put("/favorites/{slug}", status_code=204)
def add_favorite(slug: str, account: CustomerAccount = Depends(current_account), db: Session = Depends(get_db)):
    tenant = db.query(Tenant).filter(Tenant.slug == slug, Tenant.status == "active").first()
    if not tenant:
        raise HTTPException(404, "Salon not found")
    if not db.get(Favorite, (account.id, tenant.id)):
        db.add(Favorite(account_id=account.id, tenant_id=tenant.id))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # clicked twice


@router.delete("/favorites/{slug}", status_code=204)
def remove_favorite(slug: str, account: CustomerAccount = Depends(current_account), db: Session = Depends(get_db)):
    ids = db.query(Tenant.id).filter(Tenant.slug == slug)
    db.query(Favorite).filter(Favorite.account_id == account.id, Favorite.tenant_id.in_(ids)).delete()
    db.commit()
