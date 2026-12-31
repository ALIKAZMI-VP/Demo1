"""Invoice arithmetic, separate from the API routes. Everything is Decimal."""
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from app.models import CustomerPlan, Invoice, Plan, Product, Service, TaxRate

ZERO = Decimal(0)


@dataclass
class Item:
    source: Service | Product | Plan
    quantity: int
    unit_price: Decimal
    staff_id: UUID | None = None
    member_percent: Decimal = ZERO
    prepaid: CustomerPlan | None = None  # the customer's plan that covers this service
    member_discount: Decimal = field(default=ZERO, init=False)
    discount: Decimal = field(default=ZERO, init=False)  # includes member_discount
    tax: Decimal = field(default=ZERO, init=False)
    total: Decimal = field(default=ZERO, init=False)

    @property
    def name(self) -> str:
        return f"{self.source.name[:180]} ({self.prepaid.name})"[:200] if self.prepaid else self.source.name

    @property
    def tax_rate(self) -> TaxRate | None:
        rate = self.source.tax_rate
        return rate if rate and rate.active else None

    @property
    def gross(self) -> Decimal:
        return self.unit_price * self.quantity


@dataclass
class Totals:
    subtotal: Decimal
    member_discount: Decimal
    discount: Decimal
    tax: Decimal
    total: Decimal


def rounded(value: Decimal, decimals: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)


def take_member_discounts(items: list[Item], decimals: int) -> Decimal:
    """Apply each line's membership percentage. Returns what is left to discount or pay."""
    for item in items:
        item.member_discount = rounded(item.gross * item.member_percent / 100, decimals)
    return sum((item.gross - item.member_discount for item in items), ZERO)


def calculate(items: list[Item], discount: Decimal, decimals: int) -> Totals:
    """Take membership discounts, spread the other discount over the lines, then tax what is left.

    The discount is spread by running total, so the rounded parts always add up exactly.
    """
    remaining = take_member_discounts(items, decimals)
    running = given = ZERO
    for item in items:
        after_member = item.gross - item.member_discount
        running += after_member
        share = rounded(discount * running / remaining, decimals) if remaining else ZERO
        item.discount, given = item.member_discount + share - given, share
        net = item.gross - item.discount
        rate = item.tax_rate
        if not rate:
            item.tax, item.total = ZERO, net
        elif rate.inclusive:
            item.tax, item.total = rounded(net * rate.percent / (100 + rate.percent), decimals), net
        else:
            item.tax = rounded(net * rate.percent / 100, decimals)
            item.total = net + item.tax

    def total(name: str) -> Decimal:
        return sum((getattr(item, name) for item in items), ZERO)

    return Totals(total("gross"), total("member_discount"), total("discount"), total("tax"), total("total"))


def amounts(invoice: Invoice) -> tuple[Decimal, Decimal, Decimal]:
    """Amount due including tip, amount paid, amount refunded."""
    paid = sum((p.amount for p in invoice.payments if p.kind == "payment"), ZERO)
    refunded = sum((p.amount for p in invoice.payments if p.kind == "refund"), ZERO)
    return invoice.total + invoice.tip, paid, refunded


def status(invoice: Invoice) -> str:
    due, paid, refunded = amounts(invoice)
    if invoice.voided_at:
        return "void"
    if refunded:
        return "refunded" if refunded >= paid else "part_refunded"
    if paid >= due:
        return "paid"
    return "part_paid" if paid else "unpaid"
