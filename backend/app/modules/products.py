from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import require_permission
from app.models import Branch, Product, ProductStock, StockMovement, User
from app.modules.branches import branch_zone
from app.modules.common import (
    Input, Money, Output, audit, check_decimals, check_tax_rate, get_owned, lock_tenant, optional_text, save,
    tenant_currency, to_local,
)

router = APIRouter(prefix="/products", tags=["products"])
FIELDS = ("name", "category", "sku", "price", "tax_rate_id", "low_stock_at", "active")
DUPLICATE = "A product with this name or code already exists"


class ProductInput(Input):
    name: str = Field(min_length=2, max_length=200)
    category: optional_text(100) = None
    sku: optional_text(60) = None
    price: Decimal = Field(ge=0, lt=Decimal("100000000"))
    tax_rate_id: UUID | None = None
    low_stock_at: int = Field(default=0, ge=0, le=100000)
    active: bool = True


class StockOutput(Output):
    branch_id: UUID
    quantity: int


class ProductOutput(Output):
    id: UUID
    name: str
    category: str | None
    sku: str | None
    price: Money
    tax_rate_id: UUID | None
    low_stock_at: int
    active: bool
    stock: list[StockOutput]


class StockChange(Input):
    branch_id: UUID
    change: int = Field(ge=-100000, le=100000)
    reason: Literal["received", "used", "damaged", "returned", "correction"]
    note: optional_text(500) = None


class MovementOutput(Output):
    id: UUID
    local_time: str
    branch_name: str
    change: int
    balance: int
    reason: str
    note: str | None


def _snapshot(product: Product) -> dict:
    return {field: getattr(product, field) for field in FIELDS} | {"price": f"{Decimal(product.price):.3f}"}


def _apply(db: Session, user: User, product: Product, payload: ProductInput) -> None:
    check_decimals(payload.price, tenant_currency(db, user), "The price")
    check_tax_rate(db, user, payload.tax_rate_id)
    for field in FIELDS:
        setattr(product, field, getattr(payload, field))


def _reload(db: Session, product: Product) -> Product:
    return db.query(Product).populate_existing().filter(Product.id == product.id).one()


def move_stock(db: Session, user: User, product: Product, branch_id: UUID, change: int, reason: str,
               note: str | None = None, invoice_id: UUID | None = None) -> None:
    """Change stock and record why. Call lock_tenant first."""
    row = db.query(ProductStock).populate_existing().filter_by(product_id=product.id, branch_id=branch_id).first()
    if not row:
        row = ProductStock(product_id=product.id, branch_id=branch_id, tenant_id=user.tenant_id, quantity=0)
        db.add(row)
    if row.quantity + change < 0:
        raise HTTPException(409, f"Only {row.quantity} of {product.name} in stock at this branch")
    row.quantity += change
    db.add(StockMovement(tenant_id=user.tenant_id, product_id=product.id, branch_id=branch_id, change=change,
                         balance=row.quantity, reason=reason, note=note, invoice_id=invoice_id, created_by=user.id))
    db.flush()


@router.get("", response_model=list[ProductOutput])
def list_products(db: Session = Depends(get_db), user: User = Depends(require_permission("workspace.read"))):
    return db.query(Product).filter(Product.tenant_id == user.tenant_id).order_by(Product.category, Product.name).all()


@router.post("", response_model=ProductOutput, status_code=201)
def create_product(payload: ProductInput, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(require_permission("catalog.manage"))):
    product = Product(tenant_id=user.tenant_id)
    _apply(db, user, product, payload)
    db.add(product)
    save(db, DUPLICATE)
    audit(db, request, user, "create", "product", product.id, new=_snapshot(product))
    db.commit()
    return _reload(db, product)


@router.put("/{product_id}", response_model=ProductOutput)
def update_product(product_id: UUID, payload: ProductInput, request: Request, db: Session = Depends(get_db),
                   user: User = Depends(require_permission("catalog.manage"))):
    product = get_owned(db, Product, product_id, user.tenant_id, "Product")
    old = _snapshot(product)
    _apply(db, user, product, payload)
    save(db, DUPLICATE)
    audit(db, request, user, "update", "product", product.id, old=old, new=_snapshot(product))
    db.commit()
    return _reload(db, product)


@router.post("/{product_id}/stock", response_model=ProductOutput)
def change_stock(product_id: UUID, payload: StockChange, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(require_permission("catalog.manage"))):
    lock_tenant(db, user.tenant_id)
    product = get_owned(db, Product, product_id, user.tenant_id, "Product")
    branch = get_owned(db, Branch, payload.branch_id, user.tenant_id, "Branch")
    if payload.change == 0:
        raise HTTPException(422, "Enter how many were added or removed")
    if (payload.reason in ("received", "returned") and payload.change < 0) or (
            payload.reason in ("used", "damaged") and payload.change > 0):
        raise HTTPException(422, "The quantity does not match the reason")
    move_stock(db, user, product, branch.id, payload.change, payload.reason, payload.note)
    audit(db, request, user, "stock", "product", product.id,
          new={"branch_id": branch.id, "change": payload.change, "reason": payload.reason})
    db.commit()
    return _reload(db, product)


@router.get("/{product_id}/movements", response_model=list[MovementOutput])
def movements(product_id: UUID, db: Session = Depends(get_db),
              user: User = Depends(require_permission("catalog.manage"))):
    get_owned(db, Product, product_id, user.tenant_id, "Product")
    rows = db.query(StockMovement, Branch).join(Branch, Branch.id == StockMovement.branch_id).filter(
        StockMovement.tenant_id == user.tenant_id, StockMovement.product_id == product_id,
    ).order_by(StockMovement.created_at.desc()).limit(50)
    return [MovementOutput(
        id=row.id, local_time=to_local(row.created_at, branch_zone(branch)), branch_name=branch.name,
        change=row.change, balance=row.balance, reason=row.reason, note=row.note,
    ) for row, branch in rows]
