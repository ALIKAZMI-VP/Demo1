"""phase2 salon workspace: sessions, branches, services, staff, customers, appointments

Revision ID: 8b1d2f6a9c70
Revises: 3e9f211cfb4d
"""
import uuid
from datetime import UTC, datetime, time
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "8b1d2f6a9c70"
down_revision: Union[str, None] = "3e9f211cfb4d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def owned() -> list:
    return [
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("tenant_id", sa.UUID(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def tenant_fk(column: str, target: str, **kwargs) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["tenant_id", column], [f"{target}.tenant_id", f"{target}.id"], **kwargs)


def hours(table: str, parent: str, column: str) -> None:
    op.create_table(
        table,
        sa.Column(column, sa.UUID(), sa.ForeignKey(f"{parent}.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("weekday", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("opens", sa.Time(), nullable=False),
        sa.Column("closes", sa.Time(), nullable=False),
        sa.CheckConstraint("weekday BETWEEN 0 AND 6", name=f"ck_{table}_weekday"),
        sa.CheckConstraint("closes > opens", name=f"ck_{table}_order"),
    )


def upgrade() -> None:
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("family_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rotated_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])
    op.create_index("ix_refresh_tokens_family_id", "refresh_tokens", ["family_id"])
    op.create_table(
        "branches",
        *owned(),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("phone", sa.String(20)),
        sa.Column("address", sa.String(300)),
        sa.Column("city", sa.String(100)),
        sa.Column("postal_code", sa.String(20)),
        sa.Column("country_code", sa.String(2), sa.ForeignKey("countries.code"), nullable=False),
        sa.Column("timezone_id", sa.String(100), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_branches_tenant_id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_branches_tenant_name"),
    )
    hours("branch_hours", "branches", "branch_id")
    op.create_table(
        "services",
        *owned(),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("category", sa.String(100)),
        sa.Column("description", sa.String(1000)),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("buffer_minutes", sa.Integer(), nullable=False),
        sa.Column("price", sa.Numeric(14, 3), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_services_tenant_id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_services_tenant_name"),
        sa.CheckConstraint("duration_minutes > 0", name="ck_services_duration"),
        sa.CheckConstraint("buffer_minutes >= 0", name="ck_services_buffer"),
        sa.CheckConstraint("price >= 0", name="ck_services_price"),
    )
    op.create_table(
        "staff",
        *owned(),
        sa.Column("branch_id", sa.UUID(), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("job_title", sa.String(100)),
        sa.Column("phone", sa.String(20)),
        sa.Column("email", sa.String(255)),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_staff_tenant_id"),
        tenant_fk("branch_id", "branches"),
    )
    op.create_index("ix_staff_branch_id", "staff", ["branch_id"])
    hours("staff_hours", "staff", "staff_id")
    op.create_table(
        "staff_services",
        sa.Column("staff_id", sa.UUID(), primary_key=True),
        sa.Column("service_id", sa.UUID(), primary_key=True),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        tenant_fk("staff_id", "staff", ondelete="CASCADE"),
        tenant_fk("service_id", "services"),
    )
    op.create_table(
        "customers",
        *owned(),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("phone", sa.String(20)),
        sa.Column("email", sa.String(255)),
        sa.Column("notes", sa.String(2000)),
        sa.Column("marketing_consent", sa.Boolean(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_customers_tenant_id"),
        sa.UniqueConstraint("tenant_id", "phone", name="uq_customers_tenant_phone"),
    )
    op.create_index("ix_customers_tenant_name", "customers", ["tenant_id", "full_name"])
    op.create_table(
        "appointments",
        *owned(),
        sa.Column("branch_id", sa.UUID(), nullable=False),
        sa.Column("staff_id", sa.UUID(), nullable=False),
        sa.Column("customer_id", sa.UUID(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("blocked_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("total_price", sa.Numeric(14, 3), nullable=False),
        sa.Column("currency_code", sa.String(3), sa.ForeignKey("currencies.code"), nullable=False),
        sa.Column("notes", sa.String(2000)),
        sa.Column("created_by", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_appointments_tenant_id"),
        tenant_fk("branch_id", "branches"),
        tenant_fk("staff_id", "staff"),
        tenant_fk("customer_id", "customers"),
        sa.CheckConstraint("ends_at > starts_at AND blocked_until >= ends_at", name="ck_appointments_order"),
        sa.CheckConstraint(
            "status IN ('booked', 'confirmed', 'checked_in', 'completed', 'cancelled', 'no_show')",
            name="ck_appointments_status",
        ),
    )
    op.create_index("ix_appointments_branch_start", "appointments", ["tenant_id", "branch_id", "starts_at"])
    op.create_index("ix_appointments_customer", "appointments", ["tenant_id", "customer_id"])
    op.create_table(
        "appointment_services",
        sa.Column("appointment_id", sa.UUID(), primary_key=True),
        sa.Column("position", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("service_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("price", sa.Numeric(14, 3), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        tenant_fk("appointment_id", "appointments", ondelete="CASCADE"),
        tenant_fk("service_id", "services"),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
        op.execute(
            "ALTER TABLE appointments ADD CONSTRAINT ex_appointments_staff_overlap "
            "EXCLUDE USING gist (staff_id WITH =, tstzrange(starts_at, blocked_until) WITH &&) "
            "WHERE (status NOT IN ('cancelled', 'no_show'))"
        )
    add_main_branches()


def add_main_branches() -> None:
    """Salons registered before this version get a branch, open 09:00 to 21:00 every day."""
    now = datetime.now(UTC)
    tenants = sa.table("tenants", sa.column("id", sa.UUID()), sa.column("country_code"), sa.column("timezone_id"))
    branches = sa.table(
        "branches", sa.column("id", sa.UUID()), sa.column("tenant_id", sa.UUID()), sa.column("name"),
        sa.column("country_code"), sa.column("timezone_id"), sa.column("active", sa.Boolean()),
        sa.column("created_at", sa.DateTime(timezone=True)), sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    branch_hours = sa.table(
        "branch_hours", sa.column("branch_id", sa.UUID()), sa.column("weekday", sa.Integer()),
        sa.column("opens", sa.Time()), sa.column("closes", sa.Time()),
    )
    bind = op.get_bind()
    for tenant in bind.execute(sa.select(tenants)).all():
        branch_id = uuid.uuid4()
        bind.execute(branches.insert().values(
            id=branch_id, tenant_id=tenant.id, name="Main branch", country_code=tenant.country_code,
            timezone_id=tenant.timezone_id, active=True, created_at=now, updated_at=now,
        ))
        bind.execute(branch_hours.insert(), [
            {"branch_id": branch_id, "weekday": day, "opens": time(9), "closes": time(21)} for day in range(7)
        ])


def downgrade() -> None:
    for table in (
        "appointment_services", "appointments", "customers", "staff_services", "staff_hours", "staff",
        "services", "branch_hours", "branches", "refresh_tokens",
    ):
        op.drop_table(table)
