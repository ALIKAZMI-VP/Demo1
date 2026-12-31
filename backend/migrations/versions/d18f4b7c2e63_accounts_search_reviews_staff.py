"""customer accounts, salon search and profiles, reviews, branch prices, leave, attendance, commissions

Revision ID: d18f4b7c2e63
Revises: a7c30d9e5f21
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d18f4b7c2e63"
down_revision: Union[str, None] = "a7c30d9e5f21"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def moment(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def owned() -> list:
    return [sa.Column("id", sa.UUID(), primary_key=True),
            sa.Column("tenant_id", sa.UUID(), sa.ForeignKey("tenants.id"), nullable=False),
            moment("created_at"), moment("updated_at")]


def tenant_fk(column: str, target: str, **kwargs) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["tenant_id", column], [f"{target}.tenant_id", f"{target}.id"], **kwargs)


def uid(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.UUID(), nullable=nullable)


def account(**kwargs) -> sa.Column:
    return sa.Column("account_id", sa.UUID(), sa.ForeignKey("customer_accounts.id", ondelete="CASCADE"), **kwargs)


def percent(name: str) -> sa.Column:
    return sa.Column(name, sa.Numeric(6, 3), nullable=False, server_default="0")


def upgrade() -> None:
    op.create_table(
        "customer_accounts",
        sa.Column("id", sa.UUID(), primary_key=True), moment("created_at"), moment("updated_at"),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        moment("email_verified_at", nullable=True),
    )
    op.create_table(
        "email_tokens",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("purpose", sa.String(10), nullable=False),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id"), index=True),
        account(index=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        moment("expires_at"),
    )
    op.create_table("favorites", account(primary_key=True),
                    sa.Column("tenant_id", sa.UUID(), sa.ForeignKey("tenants.id"), primary_key=True), moment("created_at"))
    op.add_column("users", moment("email_verified_at", nullable=True))
    op.execute("UPDATE users SET email_verified_at = created_at")  # logins from before this version keep working
    with op.batch_alter_table("refresh_tokens") as batch:
        batch.alter_column("user_id", existing_type=sa.UUID(), nullable=True)
        batch.add_column(uid("account_id", nullable=True))
        batch.create_foreign_key("fk_refresh_tokens_account", "customer_accounts", ["account_id"], ["id"], ondelete="CASCADE")
        batch.create_index("ix_refresh_tokens_account_id", ["account_id"])
    with op.batch_alter_table("customers") as batch:
        batch.add_column(uid("account_id", nullable=True))
        batch.create_foreign_key("fk_customers_account", "customer_accounts", ["account_id"], ["id"], ondelete="SET NULL")
        batch.create_unique_constraint("uq_customers_tenant_account", ["tenant_id", "account_id"])
    with op.batch_alter_table("appointments") as batch:
        batch.add_column(uid("account_id", nullable=True))
        batch.create_foreign_key("fk_appointments_account", "customer_accounts", ["account_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_appointments_account_id", ["account_id"])
    with op.batch_alter_table("notifications") as batch:
        for name, kind in (("tenant_id", sa.UUID()), ("appointment_id", sa.UUID()), ("for_start", sa.DateTime(timezone=True))):
            batch.alter_column(name, existing_type=kind, nullable=True)
    with op.batch_alter_table("branches") as batch:
        batch.add_column(sa.Column("latitude", sa.Numeric(9, 6)))
        batch.add_column(sa.Column("longitude", sa.Numeric(9, 6)))
        batch.create_check_constraint("ck_branches_position", "latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180")
    with op.batch_alter_table("staff") as batch:
        batch.add_column(percent("service_commission"))
        batch.add_column(percent("product_commission"))
        batch.create_check_constraint(
            "ck_staff_commission", "service_commission BETWEEN 0 AND 100 AND product_commission BETWEEN 0 AND 100")
    op.add_column("invoice_lines", sa.Column("commission", sa.Numeric(14, 3), nullable=False, server_default="0"))
    for column in (sa.Column("listed", sa.Boolean(), nullable=False, server_default=sa.true()),
                   sa.Column("guest_booking", sa.Boolean(), nullable=False, server_default=sa.false()),
                   sa.Column("about", sa.String(2000)), sa.Column("website", sa.String(300))):
        op.add_column("tenant_settings", column)
    op.create_table(
        "special_days", *owned(), uid("branch_id"), sa.Column("day", sa.Date(), nullable=False),
        sa.Column("opens", sa.Time()), sa.Column("closes", sa.Time()), sa.Column("note", sa.String(200)),
        sa.UniqueConstraint("branch_id", "day", name="uq_special_days_branch_day"), tenant_fk("branch_id", "branches"),
        sa.CheckConstraint("(opens IS NULL AND closes IS NULL) OR closes > opens", name="ck_special_days_order"),
    )
    op.create_table(
        "branch_services",
        sa.Column("service_id", sa.UUID(), primary_key=True), sa.Column("branch_id", sa.UUID(), primary_key=True),
        uid("tenant_id"), sa.Column("offered", sa.Boolean(), nullable=False), sa.Column("price", sa.Numeric(14, 3)),
        tenant_fk("service_id", "services", ondelete="CASCADE"), tenant_fk("branch_id", "branches"),
        sa.CheckConstraint("price >= 0", name="ck_branch_services_price"),
    )
    op.create_table(
        "staff_leave", *owned(), uid("staff_id"), sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=False), sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("note", sa.String(300)), tenant_fk("staff_id", "staff"),
        sa.CheckConstraint("ends_on >= starts_on", name="ck_staff_leave_order"),
    )
    op.create_index("ix_staff_leave_staff", "staff_leave", ["tenant_id", "staff_id", "ends_on"])
    op.create_table(
        "attendance", *owned(), uid("staff_id"), uid("branch_id"), moment("clock_in"), moment("clock_out", nullable=True),
        sa.Column("note", sa.String(300)), tenant_fk("staff_id", "staff"), tenant_fk("branch_id", "branches"),
        sa.CheckConstraint("clock_out > clock_in", name="ck_attendance_order"),
    )
    op.create_index("ix_attendance_clock_in", "attendance", ["tenant_id", "clock_in"])
    op.create_index("uq_attendance_open", "attendance", ["staff_id"], unique=True,
                    postgresql_where=sa.text("clock_out IS NULL"), sqlite_where=sa.text("clock_out IS NULL"))
    op.create_table("photos", *owned(), sa.Column("kind", sa.String(10), nullable=False),
                    sa.Column("data", sa.LargeBinary(), nullable=False))
    op.create_index("ix_photos_tenant", "photos", ["tenant_id", "kind", "created_at"])
    op.create_table(
        "reviews", *owned(), uid("appointment_id"), uid("branch_id"), sa.Column("author", sa.String(210), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False), sa.Column("comment", sa.String(1000)),
        sa.Column("reply", sa.String(1000)), sa.UniqueConstraint("appointment_id", name="uq_reviews_appointment"),
        tenant_fk("appointment_id", "appointments"), tenant_fk("branch_id", "branches"),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name="ck_reviews_rating"),
    )
    op.create_index("ix_reviews_branch", "reviews", ["tenant_id", "branch_id", "created_at"])
    op.create_table(
        "customer_ratings", *owned(), uid("appointment_id"), uid("customer_id"),
        sa.Column("rating", sa.Integer(), nullable=False), sa.Column("note", sa.String(500)),
        sa.Column("created_by", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
        sa.UniqueConstraint("appointment_id", name="uq_customer_ratings_appointment"),
        tenant_fk("appointment_id", "appointments"), tenant_fk("customer_id", "customers"),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name="ck_customer_ratings_rating"),
    )
    op.create_index("ix_customer_ratings_customer", "customer_ratings", ["tenant_id", "customer_id"])


def downgrade() -> None:
    raise RuntimeError("Restore the backup made before the update to go back to version 0.6")
