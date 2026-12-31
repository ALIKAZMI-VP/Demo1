from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import TaxRate, User
from app.modules.common import Input, Money, Output, audit, get_owned, save

router = APIRouter(prefix="/tax-rates", tags=["taxes"])
DUPLICATE = "A tax with this name already exists"


class TaxInput(Input):
    name: str = Field(min_length=2, max_length=100)
    percent: Decimal = Field(ge=0, le=100, max_digits=6, decimal_places=3)
    inclusive: bool = False
    active: bool = True


class TaxOutput(Output):
    id: UUID
    name: str
    percent: Money
    inclusive: bool
    active: bool


def _snapshot(rate: TaxRate) -> dict:
    return {"name": rate.name, "percent": f"{Decimal(rate.percent):.3f}", "inclusive": rate.inclusive,
            "active": rate.active}


@router.get("", response_model=list[TaxOutput])
def list_rates(db: Session = Depends(get_db), user: User = Depends(require_permission("workspace.read"))):
    return db.query(TaxRate).filter(TaxRate.tenant_id == user.tenant_id).order_by(TaxRate.name).all()


@router.post("", response_model=TaxOutput, status_code=201)
def create_rate(payload: TaxInput, request: Request, db: Session = Depends(get_db),
                user: User = Depends(require_permission("catalog.manage"))):
    rate = TaxRate(tenant_id=user.tenant_id, **payload.model_dump())
    db.add(rate)
    save(db, DUPLICATE)
    audit(db, request, user, "create", "tax_rate", rate.id, new=_snapshot(rate))
    db.commit()
    return rate


@router.put("/{rate_id}", response_model=TaxOutput)
def update_rate(rate_id: UUID, payload: TaxInput, request: Request, db: Session = Depends(get_db),
                user: User = Depends(require_permission("catalog.manage"))):
    """Issued invoices keep the rate they were issued with."""
    rate = get_owned(db, TaxRate, rate_id, user.tenant_id, "Tax rate")
    old = _snapshot(rate)
    for field, value in payload.model_dump().items():
        setattr(rate, field, value)
    save(db, DUPLICATE)
    audit(db, request, user, "update", "tax_rate", rate.id, old=old, new=_snapshot(rate))
    db.commit()
    return rate
