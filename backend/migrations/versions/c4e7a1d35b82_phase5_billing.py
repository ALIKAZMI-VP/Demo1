"""phase5 billing: taxes, products and stock, invoices, payments, cash closing

Revision ID: c4e7a1d35b82
Revises: 8b1d2f6a9c70
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c4e7a1d35b82"
down_revision: Union[str, None] = "8b1d2f6a9c70"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def money(name: str) -> sa.Column:
    return sa.Column(name, sa.Numeric(14, 3), nullable=False)


def tenant_id() -> sa.Column:
    return sa.Column("tenant_id", sa.UUID(), sa.ForeignKey("tenants.id"), nullable=False)


def user(name: str) -> sa.Column:
    return sa.Column(name, sa.UUID(), sa.ForeignKey("users.id"), nullable=False)


def created_at() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False)


def owned() -> list:
    return [sa.Column("id", sa.UUID(), primary_key=True), tenant_id(), created_at(),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False)]


def tenant_fk(column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["tenant_id", column], [f"{target}.tenant_id", f"{target}.id"])


def upgrade() -> None:
    op.create_table(
        "tax_rates",
        *owned(),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("percent", sa.Numeric(6, 3), nullable=False),
        sa.Column("inclusive", sa.Boolean(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_tax_rates_tenant_id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_tax_rates_tenant_name"),
        sa.CheckConstraint("percent >= 0 AND percent <= 100", name="ck_tax_rates_percent"),
    )
    with op.batch_alter_table("services") as batch:
        batch.add_column(sa.Column("tax_rate_id", sa.UUID()))
        batch.create_foreign_key("fk_services_tax_rate", "tax_rates", ["tenant_id", "tax_rate_id"], ["tenant_id", "id"])
    op.create_table(
        "products",
        *owned(),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("category", sa.String(100)),
        sa.Column("sku", sa.String(60)),
        money("price"),
        sa.Column("tax_rate_id", sa.UUID()),
        sa.Column("low_stock_at", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_products_tenant_id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_products_tenant_name"),
        sa.UniqueConstraint("tenant_id", "sku", name="uq_products_tenant_sku"),
        tenant_fk("tax_rate_id", "tax_rates"),
        sa.CheckConstraint("price >= 0", name="ck_products_price"),
    )
    op.create_table(
        "product_stock",
        sa.Column("product_id", sa.UUID(), primary_key=True),
        sa.Column("branch_id", sa.UUID(), primary_key=True),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        tenant_fk("product_id", "products"),
        tenant_fk("branch_id", "branches"),
        sa.CheckConstraint("quantity >= 0", name="ck_product_stock_quantity"),
    )
    op.create_table(
        "invoices",
        *owned(),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.UUID(), nullable=False),
        sa.Column("branch_id", sa.UUID(), nullable=False),
        sa.Column("customer_id", sa.UUID()),
        sa.Column("appointment_id", sa.UUID()),
        sa.Column("currency_code", sa.String(3), sa.ForeignKey("currencies.code"), nullable=False),
        *(money(name) for name in ("subtotal", "discount", "tax", "total", "tip")),
        sa.Column("tip_staff_id", sa.UUID()),
        sa.Column("note", sa.String(500)),
        user("created_by"),
        sa.Column("voided_at", sa.DateTime(timezone=True)),
        sa.Column("void_reason", sa.String(500)),
        sa.UniqueConstraint("tenant_id", "id", name="uq_invoices_tenant_id"),
        sa.UniqueConstraint("tenant_id", "number", name="uq_invoices_tenant_number"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_invoices_tenant_key"),
        tenant_fk("branch_id", "branches"),
        tenant_fk("customer_id", "customers"),
        tenant_fk("appointment_id", "appointments"),
        tenant_fk("tip_staff_id", "staff"),
        sa.CheckConstraint("total >= 0 AND tip >= 0 AND discount >= 0", name="ck_invoices_amounts"),
    )
    op.create_index("ix_invoices_branch_created", "invoices", ["tenant_id", "branch_id", "created_at"])
    op.create_index("ix_invoices_customer", "invoices", ["tenant_id", "customer_id"])
    op.create_index("uq_invoices_open_appointment", "invoices", ["appointment_id"], unique=True,
                    postgresql_where=sa.text("voided_at IS NULL"), sqlite_where=sa.text("voided_at IS NULL"))
    op.create_table(
        "invoice_lines",
        sa.Column("invoice_id", sa.UUID(), primary_key=True),
        sa.Column("position", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("service_id", sa.UUID()),
        sa.Column("product_id", sa.UUID()),
        sa.Column("staff_id", sa.UUID()),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        money("unit_price"),
        money("discount"),
        sa.Column("tax_name", sa.String(100)),
        sa.Column("tax_percent", sa.Numeric(6, 3), nullable=False),
        sa.Column("tax_inclusive", sa.Boolean(), nullable=False),
        money("tax"),
        money("total"),
        *(tenant_fk(f"{name}_id", f"{name}s" if name != "staff" else name)
          for name in ("invoice", "service", "product", "staff")),
        sa.CheckConstraint("quantity > 0", name="ck_invoice_lines_quantity"),
        sa.CheckConstraint("(service_id IS NULL) <> (product_id IS NULL)", name="ck_invoice_lines_item"),
    )
    op.create_table(
        "payments",
        sa.Column("id", sa.UUID(), primary_key=True),
        tenant_id(),
        sa.Column("invoice_id", sa.UUID(), nullable=False),
        sa.Column("idempotency_key", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("method", sa.String(20), nullable=False),
        money("amount"),
        sa.Column("note", sa.String(500)),
        user("created_by"),
        created_at(),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_payments_tenant_key"),
        tenant_fk("invoice_id", "invoices"),
        sa.CheckConstraint("amount > 0", name="ck_payments_amount"),
        sa.CheckConstraint("kind IN ('payment', 'refund')", name="ck_payments_kind"),
    )
    op.create_index("ix_payments_tenant_created", "payments", ["tenant_id", "created_at"])
    op.create_index("ix_payments_invoice", "payments", ["invoice_id"])
    op.create_table(
        "stock_movements",
        sa.Column("id", sa.UUID(), primary_key=True),
        tenant_id(),
        sa.Column("product_id", sa.UUID(), nullable=False),
        sa.Column("branch_id", sa.UUID(), nullable=False),
        sa.Column("invoice_id", sa.UUID()),
        sa.Column("change", sa.Integer(), nullable=False),
        sa.Column("balance", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(20), nullable=False),
        sa.Column("note", sa.String(500)),
        user("created_by"),
        created_at(),
        tenant_fk("product_id", "products"),
        tenant_fk("branch_id", "branches"),
        tenant_fk("invoice_id", "invoices"),
    )
    op.create_index("ix_stock_movements_product", "stock_movements", ["tenant_id", "product_id", "created_at"])
    op.create_table(
        "cash_closings",
        *owned(),
        sa.Column("branch_id", sa.UUID(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        *(money(name) for name in ("opening_cash", "cash_movement", "counted_cash")),
        sa.Column("note", sa.String(500)),
        user("closed_by"),
        sa.UniqueConstraint("branch_id", "day", name="uq_cash_closings_branch_day"),
        tenant_fk("branch_id", "branches"),
    )


def downgrade() -> None:
    for table in ("cash_closings", "stock_movements", "payments", "invoice_lines", "invoices", "product_stock",
                  "products"):
        op.drop_table(table)
    with op.batch_alter_table("services") as batch:
        batch.drop_constraint("fk_services_tax_rate", type_="foreignkey")
        batch.drop_column("tax_rate_id")
    op.drop_table("tax_rates")
