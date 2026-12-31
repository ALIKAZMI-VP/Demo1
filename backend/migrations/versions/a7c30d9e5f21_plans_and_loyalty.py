"""memberships, prepaid packages and loyalty points

Revision ID: a7c30d9e5f21
Revises: e92b6c0f4d17
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a7c30d9e5f21"
down_revision: Union[str, None] = "e92b6c0f4d17"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ONE_ITEM = (
    "(CASE WHEN service_id IS NULL THEN 0 ELSE 1 END) + (CASE WHEN product_id IS NULL THEN 0 ELSE 1 END)"
    " + (CASE WHEN plan_id IS NULL THEN 0 ELSE 1 END) = 1"
)


def money(name: str) -> sa.Column:
    return sa.Column(name, sa.Numeric(14, 3), nullable=False, server_default="0")


def count(name: str) -> sa.Column:
    return sa.Column(name, sa.Integer(), nullable=False, server_default="0")


def owned() -> list:
    return [sa.Column("id", sa.UUID(), primary_key=True),
            sa.Column("tenant_id", sa.UUID(), sa.ForeignKey("tenants.id"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False)]


def tenant_fk(column: str, target: str, **kwargs) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["tenant_id", column], [f"{target}.tenant_id", f"{target}.id"], **kwargs)


def upgrade() -> None:
    with op.batch_alter_table("customers") as batch:
        batch.add_column(count("points"))
        batch.create_check_constraint("ck_customers_points", "points >= 0")
    for column in (money("loyalty_spend"), money("point_value")):
        op.add_column("tenant_settings", column)
    for column in (money("member_discount"), money("points_value"), count("points_used"), count("points_earned"),
                   money("loyalty_spend")):
        op.add_column("invoices", column)
    op.create_table(
        "plans",
        *owned(),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("description", sa.String(1000)),
        sa.Column("price", sa.Numeric(14, 3), nullable=False),
        sa.Column("tax_rate_id", sa.UUID()),
        sa.Column("valid_months", sa.Integer(), nullable=False),
        sa.Column("service_discount", sa.Numeric(6, 3), nullable=False),
        sa.Column("product_discount", sa.Numeric(6, 3), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_plans_tenant_id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_plans_tenant_name"),
        tenant_fk("tax_rate_id", "tax_rates"),
        sa.CheckConstraint("price >= 0 AND valid_months > 0", name="ck_plans_amounts"),
        sa.CheckConstraint("service_discount BETWEEN 0 AND 100 AND product_discount BETWEEN 0 AND 100",
                           name="ck_plans_discounts"),
    )
    op.create_table(
        "plan_services",
        sa.Column("plan_id", sa.UUID(), primary_key=True),
        sa.Column("service_id", sa.UUID(), primary_key=True),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        tenant_fk("plan_id", "plans", ondelete="CASCADE"),
        tenant_fk("service_id", "services"),
        sa.CheckConstraint("quantity > 0", name="ck_plan_services_quantity"),
    )
    op.create_table(
        "customer_plans",
        *owned(),
        sa.Column("customer_id", sa.UUID(), nullable=False),
        sa.Column("plan_id", sa.UUID(), nullable=False),
        sa.Column("invoice_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False),
        sa.Column("service_discount", sa.Numeric(6, 3), nullable=False),
        sa.Column("product_discount", sa.Numeric(6, 3), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("tenant_id", "id", name="uq_customer_plans_tenant_id"),
        tenant_fk("customer_id", "customers"),
        tenant_fk("plan_id", "plans"),
        tenant_fk("invoice_id", "invoices"),
        sa.CheckConstraint("ends_on >= starts_on", name="ck_customer_plans_dates"),
    )
    op.create_index("ix_customer_plans_customer", "customer_plans", ["tenant_id", "customer_id"])
    op.create_index("ix_customer_plans_ends", "customer_plans", ["tenant_id", "ends_on"])
    op.create_table(
        "customer_plan_services",
        sa.Column("customer_plan_id", sa.UUID(), primary_key=True),
        sa.Column("service_id", sa.UUID(), primary_key=True),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("used", sa.Integer(), nullable=False),
        tenant_fk("customer_plan_id", "customer_plans", ondelete="CASCADE"),
        tenant_fk("service_id", "services"),
        sa.CheckConstraint("used >= 0 AND used <= total", name="ck_customer_plan_services_used"),
    )
    op.create_table(
        "point_entries",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("tenant_id", sa.UUID(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("customer_id", sa.UUID(), nullable=False),
        sa.Column("invoice_id", sa.UUID()),
        sa.Column("change", sa.Integer(), nullable=False),
        sa.Column("balance", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(200), nullable=False),
        sa.Column("created_by", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        tenant_fk("customer_id", "customers"),
        tenant_fk("invoice_id", "invoices"),
    )
    op.create_index("ix_point_entries_customer", "point_entries", ["tenant_id", "customer_id", "created_at"])
    with op.batch_alter_table("invoice_lines") as batch:
        batch.add_column(sa.Column("plan_id", sa.UUID()))
        batch.add_column(sa.Column("customer_plan_id", sa.UUID()))
        batch.create_foreign_key("fk_invoice_lines_plan", "plans", ["tenant_id", "plan_id"], ["tenant_id", "id"])
        batch.create_foreign_key("fk_invoice_lines_customer_plan", "customer_plans",
                                 ["tenant_id", "customer_plan_id"], ["tenant_id", "id"])
        batch.drop_constraint("ck_invoice_lines_item", type_="check")
        batch.create_check_constraint("ck_invoice_lines_item", ONE_ITEM)


def downgrade() -> None:
    # Lines that sold a plan cannot exist in the older version, so this stops if there are any.
    with op.batch_alter_table("invoice_lines") as batch:
        batch.drop_constraint("ck_invoice_lines_item", type_="check")
        batch.create_check_constraint("ck_invoice_lines_item", "(service_id IS NULL) <> (product_id IS NULL)")
        batch.drop_constraint("fk_invoice_lines_customer_plan", type_="foreignkey")
        batch.drop_constraint("fk_invoice_lines_plan", type_="foreignkey")
        batch.drop_column("customer_plan_id")
        batch.drop_column("plan_id")
    for table in ("point_entries", "customer_plan_services", "customer_plans", "plan_services", "plans"):
        op.drop_table(table)
    for column in ("loyalty_spend", "points_earned", "points_used", "points_value", "member_discount"):
        op.drop_column("invoices", column)
    for column in ("point_value", "loyalty_spend"):
        op.drop_column("tenant_settings", column)
    with op.batch_alter_table("customers") as batch:
        batch.drop_constraint("ck_customers_points", type_="check")
        batch.drop_column("points")
