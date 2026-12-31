from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import Appointment, Branch, Customer, Invoice, Payment, Product, ProductStock, Service, Staff, User
from app.modules.appointments import AppointmentOutput, appointment_output
from app.modules.booking import FREE_STATUSES, day_bounds
from app.modules.branches import branch_zone
from app.modules.common import Money, Output, get_owned

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


class DashboardOutput(Output):
    date: str
    today: list[AppointmentOutput]
    booked_value: Money
    received: Money
    low_stock: list[str]
    services: int
    staff: int
    customers: int


@router.get("", response_model=DashboardOutput)
def dashboard(branch_id: UUID, db: Session = Depends(get_db),
              user: User = Depends(require_permission("workspace.read"))):
    """Today at one branch, plus how many active records the salon has."""
    branch = get_owned(db, Branch, branch_id, user.tenant_id, "Branch")
    today = datetime.now(branch_zone(branch)).date()
    start, end = day_bounds(today, branch_zone(branch))
    rows = db.query(Appointment).filter(
        Appointment.tenant_id == user.tenant_id, Appointment.branch_id == branch.id,
        Appointment.starts_at >= start, Appointment.starts_at < end,
    ).order_by(Appointment.starts_at).all()

    def active(model) -> int:
        return db.query(model).filter(model.tenant_id == user.tenant_id, model.active.is_(True)).count()

    money = db.query(Payment).join(Invoice, Invoice.id == Payment.invoice_id).filter(
        Payment.tenant_id == user.tenant_id, Invoice.branch_id == branch.id,
        Payment.created_at >= start, Payment.created_at < end,
    )
    low = db.query(Product.name).join(ProductStock, ProductStock.product_id == Product.id).filter(
        Product.tenant_id == user.tenant_id, Product.active.is_(True), ProductStock.branch_id == branch.id,
        ProductStock.quantity <= Product.low_stock_at,
    ).order_by(Product.name)
    return DashboardOutput(
        date=today.isoformat(), today=[appointment_output(row) for row in rows],
        booked_value=sum(row.total_price for row in rows if row.status not in FREE_STATUSES),
        received=sum(row.amount if row.kind == "payment" else -row.amount for row in money),
        low_stock=[name for (name,) in low],
        services=active(Service), staff=active(Staff), customers=active(Customer),
    )
