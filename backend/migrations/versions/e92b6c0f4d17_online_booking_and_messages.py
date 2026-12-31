"""online booking, appointment emails and salon settings

Revision ID: e92b6c0f4d17
Revises: c4e7a1d35b82
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e92b6c0f4d17"
down_revision: Union[str, None] = "c4e7a1d35b82"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("customers", sa.Column("email_updates", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("appointments", sa.Column("source", sa.String(10), nullable=False, server_default="salon"))
    op.add_column("appointments", sa.Column("contact_email", sa.String(255)))
    with op.batch_alter_table("appointments") as batch:
        batch.alter_column("created_by", existing_type=sa.UUID(), nullable=True)
    op.create_table(
        "tenant_settings",
        sa.Column("tenant_id", sa.UUID(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("online_booking", sa.Boolean(), nullable=False),
        sa.Column("booking_notice_hours", sa.Integer(), nullable=False),
        sa.Column("booking_window_days", sa.Integer(), nullable=False),
        sa.Column("change_notice_hours", sa.Integer(), nullable=False),
        sa.Column("customer_emails", sa.Boolean(), nullable=False),
        sa.Column("reminder_hours", sa.Integer(), nullable=False),
        sa.Column("alert_email", sa.String(255)),
    )
    op.create_table(
        "notifications",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("tenant_id", sa.UUID(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("appointment_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("for_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recipient", sa.String(255), nullable=False),
        sa.Column("sender_name", sa.String(200), nullable=False),
        sa.Column("subject", sa.String(300), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("error", sa.String(300)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(["tenant_id", "appointment_id"], ["appointments.tenant_id", "appointments.id"]),
        sa.CheckConstraint("status IN ('pending', 'sent', 'not_sent', 'failed', 'skipped')",
                           name="ck_notifications_status"),
    )
    op.create_index("ix_notifications_due", "notifications", ["status", "next_attempt_at"])
    op.create_index("ix_notifications_tenant_created", "notifications", ["tenant_id", "created_at"])
    op.create_index("uq_notifications_reminder", "notifications", ["appointment_id", "for_start"], unique=True,
                    postgresql_where=sa.text("kind = 'reminder'"), sqlite_where=sa.text("kind = 'reminder'"))


def downgrade() -> None:
    op.drop_table("notifications")
    op.drop_table("tenant_settings")
    # Appointments booked online have no user, so created_by stays optional.
    op.drop_column("appointments", "contact_email")
    op.drop_column("appointments", "source")
    op.drop_column("customers", "email_updates")
