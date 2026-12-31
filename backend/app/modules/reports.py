import csv
import io
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import Appointment, Branch, Invoice, Payment, Staff, User
from app.modules.billing import ZERO
from app.modules.booking import day_bounds
from app.modules.branches import branch_zone
from app.modules.common import Money, Output, get_owned, tenant_currency, to_local

router = APIRouter(prefix="/reports", tags=["reports"])
can_read = require_permission("reports.read")


class Row(Output):
    name: str
    count: int
    amount: Money


class StaffRow(Row):
    tips: Money
    commission: Money


class SalesReport(Output):
    invoices: int
    net_sales: Money
    tax: Money
    discounts: Money
    tips: Money
    refunds: Money
    unpaid: Money
    appointments: int
    completed: int
    cancelled: int
    no_shows: int
    by_day: list[Row]
    by_item: list[Row]
    by_staff: list[StaffRow]
    by_method: list[Row]


def _branches(db: Session, user: User, branch_id: UUID | None, start: date, end: date) -> list[Branch]:
    if end < start or (end - start).days > 366:
        raise HTTPException(422, "Choose a period of up to one year")
    if branch_id:
        return [get_owned(db, Branch, branch_id, user.tenant_id, "Branch")]
    return db.query(Branch).filter(Branch.tenant_id == user.tenant_id).all()


def _in_period(query, column, branch: Branch, start: date, end: date):
    zone = branch_zone(branch)
    return query.filter(column >= day_bounds(start, zone)[0], column < day_bounds(end, zone)[1])


def _invoices(db: Session, branch: Branch, start: date, end: date):
    query = db.query(Invoice).filter(Invoice.tenant_id == branch.tenant_id, Invoice.branch_id == branch.id,
                                     Invoice.voided_at.is_(None))
    return _in_period(query, Invoice.created_at, branch, start, end).order_by(Invoice.number)


def build(db: Session, user: User, branch_id: UUID | None, start: date, end: date) -> SalesReport:
    """Sales use the invoice date and leave out tax. Payment methods use the payment date."""
    staff_names = {s.id: s.full_name for s in db.query(Staff).filter(Staff.tenant_id == user.tenant_id)}
    totals = defaultdict(lambda: ZERO)
    days, items, staff, methods = (defaultdict(lambda: [0, ZERO, ZERO, ZERO]) for _ in range(4))
    invoices, statuses = 0, defaultdict(int)
    for day in range((end - start).days + 1):
        days[(start + timedelta(days=day)).isoformat()]
    for branch in _branches(db, user, branch_id, start, end):
        for invoice in _invoices(db, branch, start, end):
            invoices += 1
            net = invoice.total - invoice.tax
            paid = sum((p.amount for p in invoice.payments if p.kind == "payment"), ZERO)
            for key, value in (("net", net), ("tax", invoice.tax), ("discounts", invoice.discount),
                               ("tips", invoice.tip), ("unpaid", invoice.total + invoice.tip - paid)):
                totals[key] += value
            row = days[to_local(invoice.created_at, branch_zone(branch))[:10]]
            row[0], row[1] = row[0] + 1, row[1] + net
            for line in invoice.lines:
                for group, key in ((items, line.name), (staff, line.staff_id)):
                    group[key][0] += line.quantity
                    group[key][1] += line.total - line.tax
                    group[key][3] += line.commission
            if invoice.tip:
                staff[invoice.tip_staff_id][2] += invoice.tip
        payments = db.query(Payment, Invoice.voided_at).join(Invoice, Invoice.id == Payment.invoice_id).filter(
            Payment.tenant_id == user.tenant_id, Invoice.branch_id == branch.id)
        for payment, voided_at in _in_period(payments, Payment.created_at, branch, start, end):
            sign = 1 if payment.kind == "payment" else -1
            methods[payment.method][0] += 1
            methods[payment.method][1] += sign * payment.amount
            if payment.kind == "refund" and not voided_at:
                totals["refunds"] += payment.amount
        bookings = db.query(Appointment.status).filter(Appointment.tenant_id == user.tenant_id,
                                                       Appointment.branch_id == branch.id)
        for (status,) in _in_period(bookings, Appointment.starts_at, branch, start, end):
            statuses[status] += 1

    def ranked(group) -> list[Row]:
        return [Row(name=k, count=v[0], amount=v[1]) for k, v in sorted(group.items(), key=lambda i: -i[1][1])]

    return SalesReport(
        invoices=invoices, net_sales=totals["net"], tax=totals["tax"], discounts=totals["discounts"],
        tips=totals["tips"], refunds=totals["refunds"], unpaid=totals["unpaid"], appointments=sum(statuses.values()),
        completed=statuses["completed"], cancelled=statuses["cancelled"], no_shows=statuses["no_show"],
        by_day=[Row(name=k, count=v[0], amount=v[1]) for k, v in sorted(days.items())],
        by_item=ranked(items), by_method=ranked(methods),
        by_staff=[StaffRow(name=staff_names.get(k, "Not assigned"), count=v[0], amount=v[1], tips=v[2], commission=v[3])
                  for k, v in sorted(staff.items(), key=lambda i: -i[1][1])],
    )


@router.get("/sales", response_model=SalesReport)
def sales_report(start: date, end: date, branch_id: UUID | None = None, db: Session = Depends(get_db),
                 user: User = Depends(can_read)):
    return build(db, user, branch_id, start, end)


def _cell(value) -> str:
    """Stop spreadsheet programs from running text such as "=1+1" as a formula."""
    text = f"{value:f}" if isinstance(value, Decimal) else str(value)
    return "'" + text if not isinstance(value, (Decimal, int)) and text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@router.get("/sales.csv")
def sales_csv(start: date, end: date, branch_id: UUID | None = None, db: Session = Depends(get_db),
              user: User = Depends(can_read)):
    """One row per invoice line, for Excel."""
    places = Decimal(1).scaleb(-tenant_currency(db, user).decimal_places)
    staff_names = {s.id: s.full_name for s in db.query(Staff).filter(Staff.tenant_id == user.tenant_id)}
    text = io.StringIO()
    writer = csv.writer(text)
    writer.writerow(["Invoice", "Date", "Time", "Branch", "Customer", "Item", "Type", "Staff", "Quantity",
                     "Unit price", "Discount", "Tax", "Total", "Commission", "Currency"])
    for branch in _branches(db, user, branch_id, start, end):
        for invoice in _invoices(db, branch, start, end):
            day, clock = to_local(invoice.created_at, branch_zone(branch)).split("T")
            for line in invoice.lines:
                writer.writerow([_cell(value) for value in (
                    invoice.number, day, clock, branch.name, invoice.customer.full_name if invoice.customer else "",
                    line.name, "Product" if line.product_id else "Plan" if line.plan_id else "Service", staff_names.get(line.staff_id, ""),
                    line.quantity, *(v.quantize(places) for v in (line.unit_price, line.discount, line.tax, line.total,
                                                               line.commission)),
                    invoice.currency_code)])
    return Response("\ufeff" + text.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="sales-{start}-to-{end}.csv"'})
