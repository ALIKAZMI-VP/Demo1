"""Point of sale: invoices, payments, refunds and the end-of-day cash count."""
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, model_validator
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import (
    Appointment, Branch, CashClosing, Currency, Customer, CustomerPlan, Invoice, InvoiceLine, Payment, Plan, Product, Service,
    Staff, Tenant, TenantSettings, User, utc_now,
)
from app.modules import billing
from app.modules.booking import day_bounds
from app.modules.branches import branch_zone
from app.modules.common import (
    Input, Money, Output, audit, check_decimals, get_owned, lock_tenant, optional_text, save, tenant_currency, to_local,
)
from app.modules.messages import queue, salon_settings
from app.modules.plans import active_plans, change_points, give_plan, settle_points, take_back_plans, use_prepaid
from app.modules.products import move_stock
from app.modules.services import offered_at, price_at
from app.modules.sessions import can as user_can

router = APIRouter(tags=["sales"])
can_sell = require_permission("billing.manage")
can_adjust = require_permission("billing.adjust")
Method = Literal["cash", "card", "bank_transfer", "wallet", "other"]
MAX = Decimal("1000000000")


class LineInput(Input):
    service_id: UUID | None = None
    product_id: UUID | None = None
    plan_id: UUID | None = None
    customer_plan_id: UUID | None = Field(default=None, description="Pay for the service with this prepaid plan")
    quantity: int = Field(default=1, ge=1, le=1000)
    staff_id: UUID | None = None

    @model_validator(mode="after")
    def one_item(self):
        if sum(item is not None for item in (self.service_id, self.product_id, self.plan_id)) != 1:
            raise ValueError("Each line needs one service, one product or one plan")
        if self.customer_plan_id and not self.service_id:
            raise ValueError("Only services can be paid with a plan")
        if self.plan_id and self.quantity != 1:
            raise ValueError("Add a plan once for each one sold")
        return self


class SaleInput(Input):
    branch_id: UUID
    customer_id: UUID | None = None
    appointment_id: UUID | None = None
    lines: list[LineInput] = Field(min_length=1, max_length=100)
    discount_type: Literal["amount", "percent"] = "amount"
    discount_value: Decimal = Field(default=billing.ZERO, ge=0, lt=MAX)
    tip: Decimal = Field(default=billing.ZERO, ge=0, lt=MAX)
    tip_staff_id: UUID | None = None
    points: int = Field(default=0, ge=0, le=100_000_000, description="Loyalty points to use")
    note: optional_text(500) = None


class PaymentInput(Input):
    method: Method
    amount: Decimal = Field(gt=0, lt=MAX)


class CheckoutInput(SaleInput):
    idempotency_key: UUID = Field(description="New for each sale. Sending the same one again returns the first invoice.")
    payments: list[PaymentInput] = Field(default=[], max_length=10)
    expected_due: Decimal = Field(description="The amount shown to the customer. The sale stops if it has changed.")


class AddPaymentInput(PaymentInput):
    idempotency_key: UUID


class RefundInput(AddPaymentInput):
    reason: str = Field(min_length=3, max_length=500)


class VoidInput(Input):
    reason: str = Field(min_length=3, max_length=500)


class QuoteLine(Output):
    name: str
    quantity: int
    unit_price: Money
    discount: Money
    tax: Money
    total: Money


class QuoteOutput(Output):
    lines: list[QuoteLine]
    subtotal: Money
    member_discount: Money
    points_value: Money
    discount: Money
    tax: Money
    total: Money
    tip: Money
    due: Money


class InvoiceLineOutput(QuoteLine):
    service_id: UUID | None
    product_id: UUID | None
    staff_id: UUID | None
    tax_name: str | None
    tax_percent: Money
    tax_inclusive: bool


class PaymentOutput(Output):
    id: UUID
    kind: str
    method: str
    amount: Money
    note: str | None
    local_time: str


class InvoiceSummary(Output):
    id: UUID
    number: int
    local_time: str
    branch_id: UUID
    customer_name: str | None
    status: str
    due: Money
    balance: Money
    currency_code: str


class InvoiceOutput(InvoiceSummary):
    salon_name: str
    branch_name: str
    branch_address: str | None
    branch_phone: str | None
    customer_id: UUID | None
    appointment_id: UUID | None
    subtotal: Money
    member_discount: Money
    points_value: Money
    points_used: int
    points_earned: int
    discount: Money
    tax: Money
    total: Money
    tip: Money
    paid: Money
    refunded: Money
    note: str | None
    void_reason: str | None
    lines: list[InvoiceLineOutput]
    payments: list[PaymentOutput]


class InvoicePage(Output):
    total: int
    items: list[InvoiceSummary]


def _summary(row: Invoice) -> dict:
    due, paid, _ = billing.amounts(row)
    status = billing.status(row)
    open_balance = status in ("unpaid", "part_paid")
    return dict(
        id=row.id, number=row.number, local_time=to_local(row.created_at, branch_zone(row.branch)),
        branch_id=row.branch_id, customer_name=row.customer.full_name if row.customer else None, status=status,
        due=due, balance=due - paid if open_balance else billing.ZERO, currency_code=row.currency_code,
    )


def invoice_output(db: Session, invoice_id: UUID) -> InvoiceOutput:
    row = db.query(Invoice).populate_existing().filter(Invoice.id == invoice_id).one()
    _, paid, refunded = billing.amounts(row)
    branch, zone = row.branch, branch_zone(row.branch)
    return InvoiceOutput(
        **_summary(row), salon_name=db.get(Tenant, row.tenant_id).name, branch_name=branch.name,
        branch_address=", ".join(filter(None, (branch.address, branch.city, branch.postal_code))) or None,
        branch_phone=branch.phone, customer_id=row.customer_id, appointment_id=row.appointment_id,
        subtotal=row.subtotal, member_discount=row.member_discount, points_value=row.points_value,
        points_used=row.points_used, points_earned=row.points_earned, discount=row.discount, tax=row.tax, total=row.total, tip=row.tip, paid=paid,
        refunded=refunded, note=row.note, void_reason=row.void_reason,
        lines=[InvoiceLineOutput.model_validate(line) for line in row.lines],
        payments=[PaymentOutput(id=p.id, kind=p.kind, method=p.method, amount=p.amount, note=p.note,
                                local_time=to_local(p.created_at, zone)) for p in row.payments],
    )


@dataclass
class Sale:
    items: list[billing.Item]
    totals: billing.Totals
    appointment: Appointment | None
    customer: Customer | None
    options: TenantSettings
    points_value: Decimal
    today: date
    staff: dict[UUID, Staff]


def _build(db: Session, user: User, payload: SaleInput) -> Sale:
    """Prices always come from the database: the booked price for an appointment, else the current one."""
    currency = tenant_currency(db, user)
    branch = get_owned(db, Branch, payload.branch_id, user.tenant_id, "Branch")
    today = datetime.now(branch_zone(branch)).date()
    options = salon_settings(db, user.tenant_id)
    customer = get_owned(db, Customer, payload.customer_id, user.tenant_id, "Customer") if payload.customer_id else None
    benefits = active_plans(db, customer, today) if customer else []
    percents = {Service: max((p.service_discount for p in benefits), default=billing.ZERO),
                Product: max((p.product_discount for p in benefits), default=billing.ZERO), Plan: billing.ZERO}
    using: Counter = Counter()
    staff: dict[UUID, Staff] = {}
    booked: dict[UUID, Decimal] = {}
    appointment = None
    if payload.appointment_id:
        appointment = get_owned(db, Appointment, payload.appointment_id, user.tenant_id, "Appointment", lock=True)
        if appointment.branch_id != payload.branch_id or appointment.customer_id != payload.customer_id:
            raise HTTPException(422, "The branch and customer must match the appointment")
        if appointment.status not in ("checked_in", "completed"):
            raise HTTPException(409, "Check the customer in before taking payment")
        booked = {line.service_id: line.price for line in appointment.lines}
        if not set(booked) <= {line.service_id for line in payload.lines}:
            raise HTTPException(422, "The sale must include every service in the appointment")
    items = []
    for line in payload.lines:
        if line.staff_id:
            staff[line.staff_id] = get_owned(db, Staff, line.staff_id, user.tenant_id, "Staff member")
        model, item_id, label = (
            (Service, line.service_id, "Service") if line.service_id else
            (Product, line.product_id, "Product") if line.product_id else (Plan, line.plan_id, "Plan"))
        source = get_owned(db, model, item_id, user.tenant_id, label)
        # The booked price covers the booked service once; any extra line pays the current price.
        price = booked.pop(source.id, None) if line.service_id and line.quantity == 1 else None
        if line.customer_plan_id:  # already paid for, even if the service is no longer sold
            prepaid = next((p for p in benefits if p.id == line.customer_plan_id), None)
            left = next((s.total - s.used for s in prepaid.services if s.service_id == source.id), 0) if prepaid else 0
            using[prepaid.id if prepaid else None, source.id] += line.quantity
            if not prepaid or using[prepaid.id, source.id] > left:
                raise HTTPException(409, f"The customer has no prepaid {source.name} left for this")
            items.append(billing.Item(source, line.quantity, billing.ZERO, line.staff_id, prepaid=prepaid))
            continue
        if price is None:
            is_service = isinstance(source, Service)
            if not (offered_at(source, branch.id) if is_service else source.active):
                raise HTTPException(422, f"{source.name} is not sold at this branch")
            price = price_at(source, branch.id) if is_service else source.price
        items.append(billing.Item(source, line.quantity, price, line.staff_id, percents[model]))
    if any(isinstance(item.source, Plan) for item in items) and not customer:
        raise HTTPException(422, "Choose a customer to sell a plan")
    if payload.tip_staff_id:
        get_owned(db, Staff, payload.tip_staff_id, user.tenant_id, "Staff member")
    check_decimals(payload.tip, currency, "The tip")
    remaining = billing.take_member_discounts(items, currency.decimal_places)
    if payload.discount_type == "percent":
        if payload.discount_value > 100:
            raise HTTPException(422, "The discount cannot be more than 100%")
        discount = billing.rounded(remaining * payload.discount_value / 100, currency.decimal_places)
    else:
        discount = payload.discount_value
        check_decimals(discount, currency, "The discount")
    if discount > remaining:
        raise HTTPException(422, "The discount cannot be more than the sale")
    if discount and not user_can(db, user, "billing.adjust"):
        raise HTTPException(403, "Only a manager or the owner can give a discount")
    points_value = payload.points * options.point_value
    if payload.points:
        if not customer or not options.point_value:
            raise HTTPException(422, "Points cannot be used for this sale")
        if payload.points > customer.points:
            raise HTTPException(409, f"The customer has {customer.points} points")
        if points_value > remaining - discount:
            raise HTTPException(422, "These points are worth more than the sale")
    totals = billing.calculate(items, discount + points_value, currency.decimal_places)
    return Sale(items, totals, appointment, customer, options, points_value, today, staff)


def _commission(sale: Sale, item: billing.Item, branch: Branch, currency: Currency) -> Decimal:
    """What the staff member earns on a line, fixed when the invoice is issued.

    Based on the amount before tax. A prepaid service counts at its normal price, because the work is the same.
    Selling a plan earns no commission.
    """
    member = sale.staff.get(item.staff_id)
    if not member or isinstance(item.source, Plan):
        return billing.ZERO
    if item.prepaid:
        base = price_at(item.source, branch.id) * item.quantity
    else:
        base = item.total - item.tax
    percent = member.product_commission if isinstance(item.source, Product) else member.service_commission
    return billing.rounded(base * percent / 100, currency.decimal_places)


@router.post("/invoices/quote", response_model=QuoteOutput)
def quote(payload: SaleInput, db: Session = Depends(get_db), user: User = Depends(can_sell)):
    """Work out the totals without saving anything."""
    sale = _build(db, user, payload)
    items, totals = sale.items, sale.totals
    return QuoteOutput(
        lines=[QuoteLine(name=i.name, quantity=i.quantity, unit_price=i.unit_price, discount=i.discount,
                         tax=i.tax, total=i.total) for i in items],
        subtotal=totals.subtotal, member_discount=totals.member_discount, points_value=sale.points_value,
        discount=totals.discount, tax=totals.tax, total=totals.total, tip=payload.tip,
        due=totals.total + payload.tip,
    )


@router.post("/invoices", response_model=InvoiceOutput, status_code=201)
def checkout(payload: CheckoutInput, request: Request, db: Session = Depends(get_db), user: User = Depends(can_sell)):
    lock_tenant(db, user.tenant_id)
    repeat = db.query(Invoice.id).filter_by(tenant_id=user.tenant_id, idempotency_key=payload.idempotency_key).scalar()
    if repeat:
        return invoice_output(db, repeat)
    branch = get_owned(db, Branch, payload.branch_id, user.tenant_id, "Branch")
    sale = _build(db, user, payload)
    items, totals, appointment = sale.items, sale.totals, sale.appointment
    if appointment and db.query(Invoice.id).filter(Invoice.appointment_id == appointment.id,
                                                  Invoice.voided_at.is_(None)).first():
        raise HTTPException(409, "This appointment already has an invoice")
    currency = tenant_currency(db, user)
    due = totals.total + payload.tip
    if due != payload.expected_due:
        raise HTTPException(409, "A price or tax has changed. Check the new total and try again.")
    paid = sum((p.amount for p in payload.payments), billing.ZERO)
    for payment in payload.payments:
        check_decimals(payment.amount, currency, "The payment")
    if paid > due:
        raise HTTPException(422, "The payments are more than the amount due")
    if paid < due and not payload.customer_id:
        raise HTTPException(422, "Choose a customer if part of the sale stays unpaid")
    if paid < due and any(isinstance(item.source, Plan) for item in items):
        raise HTTPException(422, "Plans must be paid in full")
    last = db.query(Invoice.number).filter(Invoice.tenant_id == user.tenant_id).order_by(Invoice.number.desc()).first()
    invoice = Invoice(
        id=uuid4(), tenant_id=user.tenant_id, number=last[0] + 1 if last else 1,
        idempotency_key=payload.idempotency_key, branch_id=branch.id, customer_id=payload.customer_id,
        appointment_id=payload.appointment_id, currency_code=currency.code, subtotal=totals.subtotal,
        discount=totals.discount, member_discount=totals.member_discount, points_used=payload.points,
        points_value=sale.points_value, loyalty_spend=sale.options.loyalty_spend if sale.customer else 0,
        tax=totals.tax, total=totals.total, tip=payload.tip,
        tip_staff_id=payload.tip_staff_id if payload.tip else None, note=payload.note, created_by=user.id,
    )
    db.add(invoice)
    save(db, "This sale could not be saved. Try again.")
    for position, item in enumerate(items):
        source, rate = item.source, item.tax_rate
        db.add(InvoiceLine(
            invoice_id=invoice.id, position=position, tenant_id=user.tenant_id,
            service_id=source.id if isinstance(source, Service) else None,
            product_id=source.id if isinstance(source, Product) else None,
            plan_id=source.id if isinstance(source, Plan) else None,
            customer_plan_id=item.prepaid.id if item.prepaid else None, staff_id=item.staff_id, name=item.name, quantity=item.quantity, unit_price=item.unit_price,
            discount=item.discount, commission=_commission(sale, item, branch, currency), tax_name=rate.name if rate else None, tax_percent=rate.percent if rate else 0,
            tax_inclusive=bool(rate and rate.inclusive), tax=item.tax, total=item.total,
        ))
        if isinstance(source, Product):
            move_stock(db, user, source, branch.id, -item.quantity, "sale", invoice_id=invoice.id)
        elif isinstance(source, Plan):
            give_plan(db, sale.customer, source, invoice, sale.today)
        elif item.prepaid:
            use_prepaid(item.prepaid, source.id, item.quantity)
    if payload.points:
        change_points(db, user, sale.customer, -payload.points, f"Used on invoice {invoice.number}", invoice.id)
    for payment in payload.payments:
        db.add(Payment(tenant_id=user.tenant_id, invoice_id=invoice.id, idempotency_key=uuid4(), kind="payment",
                       method=payment.method, amount=payment.amount, created_by=user.id))
    settle_points(db, user, invoice)
    if appointment and appointment.status == "checked_in":
        appointment.status = "completed"
        audit(db, request, user, "status", "appointment", appointment.id, old={"status": "checked_in"},
              new={"status": "completed"})
        queue(db, appointment, "review")
    audit(db, request, user, "create", "invoice", invoice.id, new={
        "number": invoice.number, "total": totals.total, "discount": totals.discount, "tip": payload.tip, "paid": paid,
        "points_used": payload.points})
    db.commit()
    return invoice_output(db, invoice.id)


@router.get("/invoices", response_model=InvoicePage)
def list_invoices(branch_id: UUID | None = None, customer_id: UUID | None = None, day: date | None = None,
                  number: int | None = Query(default=None, ge=1, le=2_000_000_000),
                  limit: int = Query(default=25, ge=1, le=100), offset: int = Query(default=0, ge=0),
                  db: Session = Depends(get_db), user: User = Depends(can_sell)):
    query = db.query(Invoice).filter(Invoice.tenant_id == user.tenant_id)
    if branch_id:
        branch = get_owned(db, Branch, branch_id, user.tenant_id, "Branch")
        query = query.filter(Invoice.branch_id == branch.id)
        if day:
            start, end = day_bounds(day, branch_zone(branch))
            query = query.filter(Invoice.created_at >= start, Invoice.created_at < end)
    elif day:
        raise HTTPException(422, "Choose a branch to filter by day")
    if customer_id:
        query = query.filter(Invoice.customer_id == customer_id)
    if number:
        query = query.filter(Invoice.number == number)
    rows = query.order_by(Invoice.number.desc()).offset(offset).limit(limit).all()
    return {"total": query.count(), "items": [_summary(row) for row in rows]}


@router.get("/invoices/{invoice_id}", response_model=InvoiceOutput)
def get_invoice(invoice_id: UUID, db: Session = Depends(get_db), user: User = Depends(can_sell)):
    return invoice_output(db, get_owned(db, Invoice, invoice_id, user.tenant_id, "Invoice").id)


def _record(db: Session, request: Request, user: User, invoice_id: UUID, payload: AddPaymentInput, kind: str,
            note: str | None = None) -> InvoiceOutput:
    lock_tenant(db, user.tenant_id)
    row = get_owned(db, Invoice, invoice_id, user.tenant_id, "Invoice")
    repeat = db.query(Payment).filter_by(tenant_id=user.tenant_id, idempotency_key=payload.idempotency_key).first()
    if repeat:
        if repeat.invoice_id != row.id or repeat.kind != kind:
            raise HTTPException(409, "This request was already used for something else")
        return invoice_output(db, row.id)
    check_decimals(payload.amount, tenant_currency(db, user), "The amount")
    due, paid, refunded = billing.amounts(row)
    if row.voided_at:
        raise HTTPException(409, "This invoice was voided")
    if kind == "payment" and refunded:
        raise HTTPException(409, "This invoice has a refund, so make a new sale instead")
    if kind == "payment" and payload.amount > due - paid:
        raise HTTPException(422, "The payment is more than the balance")
    if kind == "refund" and payload.amount > paid - refunded:
        raise HTTPException(422, "The refund is more than the amount paid")
    db.add(Payment(tenant_id=user.tenant_id, invoice_id=row.id, idempotency_key=payload.idempotency_key, kind=kind,
                   method=payload.method, amount=payload.amount, note=note, created_by=user.id))
    settle_points(db, user, row)
    audit(db, request, user, kind, "invoice", row.id, new={"method": payload.method, "amount": payload.amount})
    db.commit()
    return invoice_output(db, row.id)


@router.post("/invoices/{invoice_id}/payments", response_model=InvoiceOutput)
def add_payment(invoice_id: UUID, payload: AddPaymentInput, request: Request, db: Session = Depends(get_db),
                user: User = Depends(can_sell)):
    return _record(db, request, user, invoice_id, payload, "payment")


@router.post("/invoices/{invoice_id}/refunds", response_model=InvoiceOutput)
def refund(invoice_id: UUID, payload: RefundInput, request: Request, db: Session = Depends(get_db),
           user: User = Depends(can_adjust)):
    """Give back money. Stock does not change: record returned products on the Products page."""
    return _record(db, request, user, invoice_id, payload, "refund", payload.reason)


@router.post("/invoices/{invoice_id}/void", response_model=InvoiceOutput)
def void_invoice(invoice_id: UUID, payload: VoidInput, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(can_adjust)):
    """Cancel an invoice made by mistake. Products go back into stock."""
    lock_tenant(db, user.tenant_id)
    row = get_owned(db, Invoice, invoice_id, user.tenant_id, "Invoice")
    _, paid, refunded = billing.amounts(row)
    if row.voided_at:
        raise HTTPException(409, "This invoice is already void")
    if paid != refunded:
        raise HTTPException(409, "Refund the payments before voiding this invoice")
    take_back_plans(db, row)  # stops here if a plan sold on this invoice was used
    row.voided_at, row.void_reason = utc_now(), payload.reason
    for line in row.lines:
        if line.product_id:
            move_stock(db, user, db.get(Product, line.product_id), row.branch_id, line.quantity, "void",
                       invoice_id=row.id)
        elif line.customer_plan_id:
            use_prepaid(db.get(CustomerPlan, line.customer_plan_id), line.service_id, -line.quantity)
    if row.points_used:
        change_points(db, user, row.customer, row.points_used, f"Returned from invoice {row.number}", row.id)
    settle_points(db, user, row)
    audit(db, request, user, "void", "invoice", row.id, new={"reason": payload.reason})
    db.commit()
    return invoice_output(db, row.id)


class ClosingInput(Input):
    branch_id: UUID
    day: date
    opening_cash: Decimal = Field(ge=0, lt=MAX)
    counted_cash: Decimal = Field(ge=0, lt=MAX)
    note: optional_text(500) = None


class MethodTotal(Output):
    method: str
    received: Money
    refunded: Money


class SavedClosing(Output):
    opening_cash: Money
    cash_movement: Money
    counted_cash: Money
    note: str | None


class ClosingOutput(Output):
    methods: list[MethodTotal]
    cash_movement: Money
    saved: SavedClosing | None


def _closing(db: Session, branch: Branch, day: date) -> ClosingOutput:
    start, end = day_bounds(day, branch_zone(branch))
    rows = db.query(Payment).join(Invoice, Invoice.id == Payment.invoice_id).filter(
        Payment.tenant_id == branch.tenant_id, Invoice.branch_id == branch.id,
        Payment.created_at >= start, Payment.created_at < end,
    ).all()

    def total(method: str, kind: str) -> Decimal:
        return sum((r.amount for r in rows if r.method == method and r.kind == kind), billing.ZERO)

    methods = [MethodTotal(method=m, received=total(m, "payment"), refunded=total(m, "refund"))
               for m in sorted({r.method for r in rows})]
    saved = db.query(CashClosing).filter_by(branch_id=branch.id, day=day).first()
    return ClosingOutput(methods=methods, cash_movement=total("cash", "payment") - total("cash", "refund"),
                         saved=SavedClosing.model_validate(saved) if saved else None)


@router.get("/closings", response_model=ClosingOutput)
def get_closing(branch_id: UUID, day: date, db: Session = Depends(get_db), user: User = Depends(can_sell)):
    return _closing(db, get_owned(db, Branch, branch_id, user.tenant_id, "Branch"), day)


@router.post("/closings", response_model=ClosingOutput)
def close_day(payload: ClosingInput, request: Request, db: Session = Depends(get_db), user: User = Depends(can_sell)):
    """Save the cash count. Saving again replaces it, and the audit log keeps both."""
    lock_tenant(db, user.tenant_id)
    branch = get_owned(db, Branch, payload.branch_id, user.tenant_id, "Branch")
    if payload.day > datetime.now(branch_zone(branch)).date():
        raise HTTPException(422, "This day has not started yet")
    currency = tenant_currency(db, user)
    check_decimals(payload.opening_cash, currency, "The opening cash")
    check_decimals(payload.counted_cash, currency, "The counted cash")
    row = db.query(CashClosing).filter_by(branch_id=branch.id, day=payload.day).first()
    old = {"opening_cash": row.opening_cash, "counted_cash": row.counted_cash} if row else None
    if row and not user_can(db, user, "billing.adjust"):
        raise HTTPException(403, "Only a manager or the owner can change a saved cash count")
    movement = _closing(db, branch, payload.day).cash_movement
    if not row:
        row = CashClosing(tenant_id=user.tenant_id, branch_id=branch.id, day=payload.day)
        db.add(row)
    row.opening_cash, row.counted_cash, row.note = payload.opening_cash, payload.counted_cash, payload.note
    row.cash_movement, row.closed_by = movement, user.id
    save(db, "This day was closed at the same moment by someone else")
    audit(db, request, user, "close_day", "cash_closing", row.id, old=old,
          new={"opening_cash": row.opening_cash, "counted_cash": row.counted_cash})
    db.commit()
    return _closing(db, branch, payload.day)
