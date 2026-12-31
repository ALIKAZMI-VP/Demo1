from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import Appointment, Customer, User
from app.modules.appointments import AppointmentOutput, appointment_output
from app.modules.common import Input, OptionalEmail, Output, audit, get_owned, normalize_phone, optional_text, save

router = APIRouter(prefix="/customers", tags=["customers"])
FIELDS = ("full_name", "phone", "email", "notes", "marketing_consent", "email_updates", "whatsapp_updates", "active")
DUPLICATE = "A customer with this phone number already exists"


class CustomerInput(Input):
    full_name: str = Field(min_length=2, max_length=200)
    phone: optional_text(40) = None
    email: OptionalEmail = None
    notes: optional_text(2000) = None
    marketing_consent: bool = False
    email_updates: bool = True
    whatsapp_updates: bool = False
    active: bool = True


class CustomerOutput(Output):
    id: UUID
    full_name: str
    phone: str | None
    email: str | None
    notes: str | None
    marketing_consent: bool
    email_updates: bool
    whatsapp_updates: bool
    active: bool
    points: int
    rating: float | None  # average of the salon's own ratings
    has_account: bool


class CustomerPage(Output):
    total: int
    items: list[CustomerOutput]


def _snapshot(customer: Customer) -> dict:
    # Notes can be sensitive, so the audit log only says whether there are any.
    values = {field: getattr(customer, field) for field in FIELDS if field != "notes"}
    return values | {"has_notes": bool(customer.notes)}


def _apply(db: Session, user: User, customer: Customer, payload: CustomerInput) -> None:
    for field in FIELDS:
        setattr(customer, field, getattr(payload, field))
    customer.phone = normalize_phone(db, user, payload.phone)


@router.get("", response_model=CustomerPage)
def list_customers(search: str = Query(default="", max_length=100), active_only: bool = False,
                   limit: int = Query(default=25, ge=1, le=100), offset: int = Query(default=0, ge=0),
                   db: Session = Depends(get_db), user: User = Depends(require_permission("customers.manage"))):
    query = db.query(Customer).filter(Customer.tenant_id == user.tenant_id)
    if active_only:
        query = query.filter(Customer.active.is_(True))
    if text := search.strip():
        terms = [Customer.full_name.icontains(text, autoescape=True), Customer.email.icontains(text, autoescape=True)]
        digits = "".join(c for c in text if c.isdigit()).lstrip("0")
        if len(digits) >= 3:
            terms.append(Customer.phone.contains(digits))
        query = query.filter(or_(*terms))
    items = query.order_by(Customer.full_name, Customer.id).offset(offset).limit(limit).all()
    return {"total": query.count(), "items": items}


@router.post("", response_model=CustomerOutput, status_code=201)
def create_customer(payload: CustomerInput, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_permission("customers.manage"))):
    customer = Customer(tenant_id=user.tenant_id)
    _apply(db, user, customer, payload)
    db.add(customer)
    save(db, DUPLICATE)
    audit(db, request, user, "create", "customer", customer.id, new=_snapshot(customer))
    db.commit()
    return customer


@router.put("/{customer_id}", response_model=CustomerOutput)
def update_customer(customer_id: UUID, payload: CustomerInput, request: Request, db: Session = Depends(get_db),
                    user: User = Depends(require_permission("customers.manage"))):
    customer = get_owned(db, Customer, customer_id, user.tenant_id, "Customer")
    old = _snapshot(customer)
    _apply(db, user, customer, payload)
    save(db, DUPLICATE)
    audit(db, request, user, "update", "customer", customer.id, old=old, new=_snapshot(customer))
    db.commit()
    return customer


@router.get("/{customer_id}/appointments", response_model=list[AppointmentOutput])
def customer_history(customer_id: UUID, db: Session = Depends(get_db),
                     user: User = Depends(require_permission("customers.manage"))):
    get_owned(db, Customer, customer_id, user.tenant_id, "Customer")
    rows = db.query(Appointment).filter(
        Appointment.tenant_id == user.tenant_id, Appointment.customer_id == customer_id
    ).order_by(Appointment.starts_at.desc()).limit(50)
    return [appointment_output(row) for row in rows]
