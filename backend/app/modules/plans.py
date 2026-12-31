"""Memberships, prepaid packages and loyalty points."""
import calendar
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, field_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import (
    Customer, CustomerPlan, CustomerPlanService, Invoice, Plan, PlanService, PointEntry, Service, Tenant, User, utc_now,
)
from app.modules import billing
from app.modules.common import (
    Input, Money, Output, audit, check_decimals, check_tax_rate, get_owned, lock_tenant, optional_text, save,
    tenant_currency, to_local,
)
from app.modules.messages import salon_settings

router = APIRouter(tags=["plans"])
DUPLICATE = "A plan with this name already exists"
Percent = Field(default=Decimal(0), ge=0, le=100, max_digits=6, decimal_places=3)


class PlanServiceInput(Input):
    service_id: UUID
    quantity: int = Field(ge=1, le=1000)


class PlanInput(Input):
    name: str = Field(min_length=2, max_length=180)
    description: optional_text(1000) = None
    price: Decimal = Field(ge=0, lt=Decimal("100000000"))
    tax_rate_id: UUID | None = None
    valid_months: int = Field(ge=1, le=60)
    service_discount: Decimal = Percent
    product_discount: Decimal = Percent
    active: bool = True
    services: list[PlanServiceInput] = Field(default=[], max_length=50)

    @field_validator("services")
    @classmethod
    def unique(cls, value: list[PlanServiceInput]) -> list[PlanServiceInput]:
        if len({item.service_id for item in value}) != len(value):
            raise ValueError("Each service can only be added once")
        return value


class PlanServiceOutput(Output):
    service_id: UUID
    quantity: int


class PlanOutput(Output):
    id: UUID
    name: str
    description: str | None
    price: Money
    tax_rate_id: UUID | None
    valid_months: int
    service_discount: Money
    product_discount: Money
    active: bool
    services: list[PlanServiceOutput]


class PrepaidOutput(Output):
    service_id: UUID
    name: str
    total: int
    left: int


class CustomerPlanOutput(Output):
    id: UUID
    customer_id: UUID
    customer_name: str
    customer_phone: str | None
    name: str
    starts_on: date
    ends_on: date
    status: Literal["active", "upcoming", "ended", "cancelled"]
    service_discount: Money
    product_discount: Money
    services: list[PrepaidOutput]


class PointOutput(Output):
    local_time: str
    change: int
    balance: int
    reason: str


class Benefits(Output):
    points: int
    point_value: Money
    plans: list[CustomerPlanOutput]
    history: list[PointOutput]


class PointsInput(Input):
    change: int = Field(ge=-1_000_000, le=1_000_000)
    reason: str = Field(min_length=3, max_length=150)


class PlanPage(Output):
    total: int
    items: list[CustomerPlanOutput]


def last_day(start: date, months: int) -> date:
    """The last valid day, so one month from 15 January ends on 14 February."""
    year, month = start.year + (start.month - 1 + months) // 12, (start.month - 1 + months) % 12 + 1
    if start.day > calendar.monthrange(year, month)[1]:  # from 31 January, one month covers all of February
        return date(year, month, calendar.monthrange(year, month)[1])
    return date(year, month, start.day) - timedelta(days=1)


def salon_today(db: Session, tenant_id: UUID) -> date:
    return datetime.now(ZoneInfo(db.get(Tenant, tenant_id).timezone_id)).date()


def active_plans(db: Session, customer: Customer, today: date) -> list[CustomerPlan]:
    return db.query(CustomerPlan).populate_existing().filter(
        CustomerPlan.tenant_id == customer.tenant_id, CustomerPlan.customer_id == customer.id,
        CustomerPlan.cancelled_at.is_(None), CustomerPlan.starts_on <= today, CustomerPlan.ends_on >= today,
    ).order_by(CustomerPlan.ends_on).all()


def give_plan(db: Session, customer: Customer, plan: Plan, invoice: Invoice, today: date) -> None:
    """Start the plan today, or after the same plan the customer already has. Call lock_tenant first."""
    current = db.query(CustomerPlan.ends_on).filter(
        CustomerPlan.tenant_id == customer.tenant_id, CustomerPlan.customer_id == customer.id,
        CustomerPlan.plan_id == plan.id, CustomerPlan.cancelled_at.is_(None), CustomerPlan.ends_on >= today,
    ).order_by(CustomerPlan.ends_on.desc()).first()
    start = current[0] + timedelta(days=1) if current else today
    row = CustomerPlan(
        tenant_id=customer.tenant_id, customer_id=customer.id, plan_id=plan.id, invoice_id=invoice.id, name=plan.name,
        starts_on=start, ends_on=last_day(start, plan.valid_months), service_discount=plan.service_discount,
        product_discount=plan.product_discount,
    )
    row.services = [CustomerPlanService(service_id=item.service_id, tenant_id=customer.tenant_id, total=item.quantity,
                                        used=0) for item in plan.services]
    db.add(row)
    db.flush()


def use_prepaid(plan: CustomerPlan, service_id: UUID, quantity: int) -> None:
    """Use prepaid services, or give them back with a negative quantity."""
    row = next(item for item in plan.services if item.service_id == service_id)
    row.used += quantity


def take_back_plans(db: Session, invoice: Invoice) -> None:
    """Cancel the plans sold on an invoice that is being voided."""
    for plan in db.query(CustomerPlan).filter(CustomerPlan.invoice_id == invoice.id):
        if any(item.used for item in plan.services):
            raise HTTPException(409, f"{plan.name} has already been used, so this invoice cannot be voided")
        plan.cancelled_at = plan.cancelled_at or utc_now()


def change_points(db: Session, user: User, customer: Customer, change: int, reason: str,
                  invoice_id: UUID | None = None) -> None:
    """Change the balance and record why. Call lock_tenant first."""
    customer.points += change
    db.add(PointEntry(tenant_id=customer.tenant_id, customer_id=customer.id, invoice_id=invoice_id, change=change,
                      balance=customer.points, reason=reason, created_by=user.id))


def settle_points(db: Session, user: User, invoice: Invoice) -> None:
    """Bring earned points in line with what was paid and refunded.

    Points come when the invoice is fully paid. A refund takes back its share, but never below zero.
    """
    db.flush()
    db.refresh(invoice, ["payments"])
    due, paid, refunded = billing.amounts(invoice)
    earned = 0
    if invoice.customer_id and invoice.loyalty_spend and not invoice.voided_at and paid >= due:
        earned = int(max(invoice.total - refunded, billing.ZERO) // invoice.loyalty_spend)
    if earned == invoice.points_earned:
        return
    customer = db.get(Customer, invoice.customer_id)
    change = max(earned - invoice.points_earned, -customer.points)
    invoice.points_earned = earned
    if change:
        change_points(db, user, customer, change, f"Invoice {invoice.number}", invoice.id)


def _snapshot(plan: Plan) -> dict:
    return PlanOutput.model_validate(plan).model_dump(mode="json", exclude={"id"})


def _apply(db: Session, user: User, plan: Plan, payload: PlanInput) -> None:
    if not (payload.services or payload.service_discount or payload.product_discount):
        raise HTTPException(422, "Give the plan prepaid services, a discount, or both")
    check_decimals(payload.price, tenant_currency(db, user), "The price")
    check_tax_rate(db, user, payload.tax_rate_id)
    wanted = {item.service_id: item.quantity for item in payload.services}
    if db.query(Service.id).filter(Service.tenant_id == user.tenant_id, Service.id.in_(wanted)).count() != len(wanted):
        raise HTTPException(404, "Service not found")
    for name, value in payload.model_dump(exclude={"services"}).items():
        setattr(plan, name, value)
    current = {item.service_id: item for item in plan.services}
    for service_id, item in current.items():
        if service_id not in wanted:
            plan.services.remove(item)
    for service_id, quantity in wanted.items():
        if service_id in current:
            current[service_id].quantity = quantity
        else:
            plan.services.append(PlanService(service_id=service_id, tenant_id=user.tenant_id, quantity=quantity))


@router.get("/plans", response_model=list[PlanOutput])
def list_plans(db: Session = Depends(get_db), user: User = Depends(require_permission("workspace.read"))):
    return db.query(Plan).filter(Plan.tenant_id == user.tenant_id).order_by(Plan.name).all()


@router.post("/plans", response_model=PlanOutput, status_code=201)
def create_plan(payload: PlanInput, request: Request, db: Session = Depends(get_db),
                user: User = Depends(require_permission("catalog.manage"))):
    plan = Plan(tenant_id=user.tenant_id)
    _apply(db, user, plan, payload)
    db.add(plan)
    save(db, DUPLICATE)
    audit(db, request, user, "create", "plan", plan.id, new=_snapshot(plan))
    db.commit()
    return plan


@router.put("/plans/{plan_id}", response_model=PlanOutput)
def update_plan(plan_id: UUID, payload: PlanInput, request: Request, db: Session = Depends(get_db),
                user: User = Depends(require_permission("catalog.manage"))):
    """Customers who already bought the plan keep what they bought."""
    plan = get_owned(db, Plan, plan_id, user.tenant_id, "Plan")
    old = _snapshot(plan)
    _apply(db, user, plan, payload)
    save(db, DUPLICATE)
    audit(db, request, user, "update", "plan", plan.id, old=old, new=_snapshot(plan))
    db.commit()
    return plan


def _status(row: CustomerPlan, today: date) -> str:
    if row.cancelled_at:
        return "cancelled"
    return "ended" if row.ends_on < today else "upcoming" if row.starts_on > today else "active"


def _customer_plan(row: CustomerPlan, today: date) -> CustomerPlanOutput:
    return CustomerPlanOutput(
        id=row.id, customer_id=row.customer_id, customer_name=row.customer.full_name, customer_phone=row.customer.phone,
        name=row.name, starts_on=row.starts_on, ends_on=row.ends_on, status=_status(row, today),
        service_discount=row.service_discount, product_discount=row.product_discount,
        services=[PrepaidOutput(service_id=item.service_id, name=item.service.name, total=item.total,
                                left=item.total - item.used) for item in row.services],
    )


@router.get("/customer-plans", response_model=PlanPage)
def list_customer_plans(show: Literal["active", "ending", "ended"] = "active",
                        limit: int = Query(default=25, ge=1, le=100), offset: int = Query(default=0, ge=0),
                        db: Session = Depends(get_db), user: User = Depends(require_permission("customers.manage"))):
    """Who has a plan. "ending" means within 30 days; "ended" means in the last 90 days."""
    today = salon_today(db, user.tenant_id)
    query = db.query(CustomerPlan).filter(CustomerPlan.tenant_id == user.tenant_id, CustomerPlan.cancelled_at.is_(None))
    if show == "ended":
        query = query.filter(CustomerPlan.ends_on < today, CustomerPlan.ends_on >= today - timedelta(days=90))
    else:
        query = query.filter(CustomerPlan.ends_on >= today)
    if show == "ending":
        query = query.filter(CustomerPlan.ends_on <= today + timedelta(days=30))
    order = CustomerPlan.ends_on.desc() if show == "ended" else CustomerPlan.ends_on
    rows = query.order_by(order, CustomerPlan.id).offset(offset).limit(limit).all()
    return {"total": query.count(), "items": [_customer_plan(row, today) for row in rows]}


@router.get("/customers/{customer_id}/benefits", response_model=Benefits)
def benefits(customer_id: UUID, db: Session = Depends(get_db),
             user: User = Depends(require_permission("customers.manage"))):
    customer = get_owned(db, Customer, customer_id, user.tenant_id, "Customer")
    tenant, today = db.get(Tenant, user.tenant_id), salon_today(db, user.tenant_id)
    plans = db.query(CustomerPlan).filter(CustomerPlan.tenant_id == user.tenant_id,
                                          CustomerPlan.customer_id == customer.id).order_by(CustomerPlan.ends_on.desc())
    entries = db.query(PointEntry).filter(PointEntry.tenant_id == user.tenant_id, PointEntry.customer_id == customer.id
                                          ).order_by(PointEntry.created_at.desc()).limit(20)
    return Benefits(
        points=customer.points, point_value=salon_settings(db, user.tenant_id).point_value,
        plans=[_customer_plan(row, today) for row in plans.limit(50)],
        history=[PointOutput(local_time=to_local(e.created_at, ZoneInfo(tenant.timezone_id)), change=e.change,
                             balance=e.balance, reason=e.reason) for e in entries],
    )


@router.post("/customers/{customer_id}/points", status_code=204)
def adjust_points(customer_id: UUID, payload: PointsInput, request: Request, db: Session = Depends(get_db),
                  user: User = Depends(require_permission("billing.adjust"))):
    lock_tenant(db, user.tenant_id)
    customer = get_owned(db, Customer, customer_id, user.tenant_id, "Customer", lock=True)
    if not payload.change or customer.points + payload.change < 0:
        raise HTTPException(422, f"The customer has {customer.points} points")
    change_points(db, user, customer, payload.change, payload.reason)
    audit(db, request, user, "points", "customer", customer.id, new=payload.model_dump())
    db.commit()


@router.post("/customer-plans/{customer_plan_id}/cancel", status_code=204)
def cancel_plan(customer_plan_id: UUID, request: Request, db: Session = Depends(get_db),
                user: User = Depends(require_permission("billing.adjust"))):
    """End a plan now. Money is returned separately, with a refund on its invoice."""
    lock_tenant(db, user.tenant_id)
    row = get_owned(db, CustomerPlan, customer_plan_id, user.tenant_id, "Plan")
    if row.cancelled_at:
        raise HTTPException(409, "This plan is already cancelled")
    row.cancelled_at = utc_now()
    audit(db, request, user, "cancel", "customer_plan", row.id, new={"customer_id": row.customer_id, "name": row.name})
    db.commit()
