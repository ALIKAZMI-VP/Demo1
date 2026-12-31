"""Settings the owner controls, and the list of messages sent."""
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy.orm import Session

from app.config import settings as server
from app.database import get_db
from app.dependencies import require_permission
from app.models import Appointment, Customer, Notification, Tenant, TenantSettings, User
from app.modules import messages
from app.modules.branches import branch_zone
from app.modules.common import (
    Input, Money, OptionalEmail, Output, audit, check_decimals, lock_tenant, tenant_currency, to_local,
)

router = APIRouter(prefix="/settings", tags=["settings"])
owner = require_permission("tenant.manage")


class SettingsInput(Input):
    online_booking: bool
    booking_notice_hours: int = Field(ge=0, le=168)
    booking_window_days: int = Field(ge=1, le=365)
    change_notice_hours: int = Field(ge=0, le=168)
    customer_emails: bool
    reminder_hours: int = Field(ge=0, le=168, description="0 turns reminders off")
    alert_email: OptionalEmail = None
    listed: bool = Field(default=True, description="Show in the salon search when online booking is on")
    guest_booking: bool = Field(default=False, description="Let customers book without signing in")
    staff_see_phones: bool = Field(default=False, description="Show customers' phone numbers on staff members' own screens")
    loyalty_spend: Money = Field(default=Decimal(0), ge=0, lt=Decimal("100000000"), description="0 turns points off")
    point_value: Money = Field(default=Decimal(0), ge=0, lt=Decimal("100000000"))


class SettingsOutput(SettingsInput):
    booking_url: str
    email_ready: bool


class MessageOutput(Output):
    id: UUID
    local_time: str
    kind: str
    recipient: str
    subject: str
    status: str
    error: str | None
    customer_name: str


FIELDS = tuple(SettingsInput.model_fields)


def _snapshot(row: TenantSettings) -> dict:
    return {field: getattr(row, field) for field in FIELDS}


def _output(db: Session, user: User) -> SettingsOutput:
    slug = db.get(Tenant, user.tenant_id).slug
    return SettingsOutput(**_snapshot(messages.salon_settings(db, user.tenant_id)),
                          booking_url=f"{server.public_url.rstrip('/')}/book/{slug}", email_ready=bool(server.smtp_host))


@router.get("", response_model=SettingsOutput)
def get_settings(db: Session = Depends(get_db), user: User = Depends(owner)):
    return _output(db, user)


@router.put("", response_model=SettingsOutput)
def update_settings(payload: SettingsInput, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(owner)):
    currency = tenant_currency(db, user)
    check_decimals(payload.loyalty_spend, currency, "The amount for one point")
    check_decimals(payload.point_value, currency, "The value of a point")
    lock_tenant(db, user.tenant_id)
    row = messages.salon_settings(db, user.tenant_id)
    old = _snapshot(row)
    for field in FIELDS:
        setattr(row, field, getattr(payload, field))
    db.add(row)
    audit(db, request, user, "update", "settings", user.tenant_id, old=old, new=_snapshot(row))
    db.commit()
    return _output(db, user)


@router.post("/test-email", status_code=204)
def test_email(db: Session = Depends(get_db), user: User = Depends(owner)):
    """Send a test to your own login address, so you can see that email works."""
    if not server.smtp_host:
        raise HTTPException(409, "Email is not set up yet. Add the SMTP lines to .env and restart the backend.")
    name = db.get(Tenant, user.tenant_id).name
    try:
        messages.send_email(name, user.email, f"{server.app_name} test email", "Email is working. Customers will get their "
                            "appointment messages from this address.")
    except Exception as error:
        raise HTTPException(502, messages.explain(error)) from error


@router.get("/messages", response_model=list[MessageOutput])
def list_messages(db: Session = Depends(get_db), user: User = Depends(owner)):
    rows = db.query(Notification, Appointment, Customer).join(
        Appointment, Appointment.id == Notification.appointment_id).join(
        Customer, Customer.id == Appointment.customer_id).filter(
        Notification.tenant_id == user.tenant_id).order_by(Notification.created_at.desc()).limit(50)
    return [MessageOutput(
        id=n.id, local_time=to_local(n.created_at, branch_zone(a.branch)), kind=n.kind, recipient=n.recipient,
        subject=n.subject, status=n.status, error=n.error, customer_name=c.full_name) for n, a, c in rows]
