from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import Branch, BranchService, Service, User
from app.modules.common import (
    Input, Money, Output, audit, check_decimals, check_tax_rate, get_owned, optional_text, save, tenant_currency,
)

router = APIRouter(prefix="/services", tags=["services"])
FIELDS = ("name", "category", "description", "duration_minutes", "buffer_minutes", "price", "tax_rate_id", "active")


class BranchTerms(Input):
    model_config = {"from_attributes": True}
    branch_id: UUID
    offered: bool = True
    price: Decimal | None = Field(default=None, ge=0, lt=Decimal("100000000"), description="Empty means the usual price")


class BranchTermsOutput(Output):
    branch_id: UUID
    offered: bool
    price: Money | None


class ServiceInput(Input):
    name: str = Field(min_length=2, max_length=200)
    category: optional_text(100) = None
    description: optional_text(1000) = None
    duration_minutes: int = Field(ge=5, le=720)
    buffer_minutes: int = Field(default=0, ge=0, le=240)
    price: Decimal = Field(ge=0, lt=Decimal("100000000"))
    tax_rate_id: UUID | None = None
    active: bool = True
    branches: list[BranchTerms] | None = Field(default=None, max_length=500,
                                               description="Branches that differ. Leave out to keep them as they are.")


class ServiceOutput(Output):
    id: UUID
    name: str
    category: str | None
    description: str | None
    duration_minutes: int
    buffer_minutes: int
    price: Money
    tax_rate_id: UUID | None
    active: bool
    branch_terms: list[BranchTermsOutput]


def _snapshot(service: Service) -> dict:
    values = {field: getattr(service, field) for field in FIELDS}
    terms = {str(t.branch_id): f"{t.price:.3f}" if t.price is not None else t.offered for t in service.branch_terms}
    return values | {"price": f"{Decimal(service.price):.3f}", "branches": terms}


def terms_at(service: Service, branch_id: UUID) -> BranchService | None:
    return next((terms for terms in service.branch_terms if terms.branch_id == branch_id), None)


def offered_at(service: Service, branch_id: UUID) -> bool:
    terms = terms_at(service, branch_id)
    return service.active and (terms.offered if terms else True)


def price_at(service: Service, branch_id: UUID) -> Decimal:
    terms = terms_at(service, branch_id)
    return terms.price if terms and terms.price is not None else service.price


def _apply_branches(db: Session, user: User, service: Service, branches: list[BranchTerms]) -> None:
    wanted = {item.branch_id: item for item in branches if not item.offered or item.price is not None}
    for branch_id, item in wanted.items():
        get_owned(db, Branch, branch_id, user.tenant_id, "Branch")
        if item.price is not None:
            check_decimals(item.price, tenant_currency(db, user), "The price")
    current = {terms.branch_id: terms for terms in service.branch_terms}
    for branch_id, terms in current.items():
        if branch_id not in wanted:
            service.branch_terms.remove(terms)
    for branch_id, item in wanted.items():
        terms = current.get(branch_id)
        if not terms:
            terms = BranchService(branch_id=branch_id, tenant_id=user.tenant_id)
            service.branch_terms.append(terms)
        terms.offered, terms.price = item.offered, item.price


def _apply(db: Session, user: User, service: Service, payload: ServiceInput) -> None:
    check_decimals(payload.price, tenant_currency(db, user), "The price")
    check_tax_rate(db, user, payload.tax_rate_id)
    for field in FIELDS:
        setattr(service, field, getattr(payload, field))
    if payload.branches is not None:
        _apply_branches(db, user, service, payload.branches)


@router.get("", response_model=list[ServiceOutput])
def list_services(db: Session = Depends(get_db), user: User = Depends(require_permission("workspace.read"))):
    return db.query(Service).filter(Service.tenant_id == user.tenant_id).order_by(Service.category, Service.name).all()


@router.post("", response_model=ServiceOutput, status_code=201)
def create_service(payload: ServiceInput, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(require_permission("catalog.manage"))):
    service = Service(tenant_id=user.tenant_id)
    _apply(db, user, service, payload)
    db.add(service)
    save(db, "A service with this name already exists")
    audit(db, request, user, "create", "service", service.id, new=_snapshot(service))
    db.commit()
    return service


@router.put("/{service_id}", response_model=ServiceOutput)
def update_service(service_id: UUID, payload: ServiceInput, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(require_permission("catalog.manage"))):
    service = get_owned(db, Service, service_id, user.tenant_id, "Service")
    old = _snapshot(service)
    _apply(db, user, service, payload)
    save(db, "A service with this name already exists")
    audit(db, request, user, "update", "service", service.id, old=old, new=_snapshot(service))
    db.commit()
    return service
