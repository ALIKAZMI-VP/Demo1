"""WhatsApp, staff logins with their own day, and leave requests

Revision ID: f3a91c5e7b20
Revises: d18f4b7c2e63
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f3a91c5e7b20"
down_revision: Union[str, None] = "d18f4b7c2e63"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def moment(name: str, nullable: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def flag(name: str, value: bool = False, server: bool = False) -> sa.Column:
    default = (sa.true() if value else sa.false()) if server else None
    return sa.Column(name, sa.Boolean(), nullable=False, server_default=default)


def owned() -> list:
    return [sa.Column("id", sa.UUID(), primary_key=True),
            sa.Column("tenant_id", sa.UUID(), sa.ForeignKey("tenants.id"), nullable=False),
            moment("created_at"), moment("updated_at")]


def tenant_fk(column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["tenant_id", column], [f"{target}.tenant_id", f"{target}.id"])


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("staff_id", sa.UUID(), nullable=True))
        batch.create_unique_constraint("uq_users_tenant_staff", ["tenant_id", "staff_id"])
        batch.create_foreign_key("fk_users_staff", "staff", ["tenant_id", "staff_id"], ["tenant_id", "id"])
    with op.batch_alter_table("staff_leave") as batch:
        batch.add_column(sa.Column("status", sa.String(10), nullable=False, server_default="approved"))
        batch.create_check_constraint("ck_staff_leave_status", "status IN ('approved', 'requested', 'declined')")
    op.add_column("staff", flag("whatsapp_alerts", server=True))
    op.add_column("customers", flag("whatsapp_updates", server=True))
    op.add_column("tenant_settings", flag("staff_see_phones", server=True))
    op.add_column("branches", sa.Column("whatsapp", sa.String(20)))
    op.add_column("appointments", sa.Column("contact_whatsapp", sa.String(20)))
    op.create_table(
        "whatsapp_accounts",
        sa.Column("tenant_id", sa.UUID(), sa.ForeignKey("tenants.id"), primary_key=True),
        sa.Column("phone_number_id", sa.String(40), nullable=False, unique=True),
        sa.Column("waba_id", sa.String(40), nullable=False), sa.Column("display_phone", sa.String(30), nullable=False),
        sa.Column("token", sa.Text(), nullable=False), sa.Column("app_secret", sa.Text()),
        sa.Column("language", sa.String(5), nullable=False),
        flag("enabled"), flag("customer_messages"), flag("staff_alerts"),
        moment("last_webhook_at", nullable=True), sa.Column("last_error", sa.String(300)),
        moment("created_at"), moment("updated_at"),
    )
    op.create_table(
        "whatsapp_chats", *owned(), sa.Column("customer_id", sa.UUID()), sa.Column("wa_id", sa.String(20)),
        sa.Column("user_id", sa.String(150)), sa.Column("name", sa.String(200), nullable=False),
        sa.Column("unread", sa.Integer(), nullable=False), flag("opted_out"), moment("last_inbound_at", nullable=True),
        moment("last_message_at", nullable=True), sa.Column("last_text", sa.String(120)),
        sa.UniqueConstraint("tenant_id", "id", name="uq_whatsapp_chats_tenant_id"),
        sa.UniqueConstraint("tenant_id", "wa_id", name="uq_whatsapp_chats_phone"),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_whatsapp_chats_user"),
        tenant_fk("customer_id", "customers"),
        sa.CheckConstraint("wa_id IS NOT NULL OR user_id IS NOT NULL", name="ck_whatsapp_chats_address"),
    )
    op.create_index("ix_whatsapp_chats_recent", "whatsapp_chats", ["tenant_id", "last_message_at"])
    op.create_index("ix_whatsapp_chats_customer", "whatsapp_chats", ["tenant_id", "customer_id"])
    op.create_table(
        "whatsapp_messages", *owned(), sa.Column("chat_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False), sa.Column("body", sa.Text(), nullable=False),
        sa.Column("template", sa.JSON()), sa.Column("media_id", sa.String(100)), sa.Column("media_type", sa.String(100)),
        sa.Column("wamid", sa.String(200)), sa.Column("request_key", sa.UUID()),
        sa.Column("status", sa.String(10), nullable=False), sa.Column("error", sa.String(300)),
        sa.Column("attempts", sa.Integer(), nullable=False), moment("next_attempt_at"),
        sa.Column("appointment_id", sa.UUID()), moment("for_start", nullable=True),
        sa.Column("sent_by", sa.UUID(), sa.ForeignKey("users.id")),
        tenant_fk("chat_id", "whatsapp_chats"), tenant_fk("appointment_id", "appointments"),
        sa.UniqueConstraint("tenant_id", "wamid", name="uq_whatsapp_messages_wamid"),
        sa.UniqueConstraint("tenant_id", "request_key", name="uq_whatsapp_messages_key"),
        sa.CheckConstraint("status IN ('received', 'queued', 'sent', 'delivered', 'read', 'failed', 'skipped')",
                           name="ck_whatsapp_messages_status"),
    )
    op.create_index("ix_whatsapp_messages_chat", "whatsapp_messages", ["chat_id", "created_at"])
    op.create_index("ix_whatsapp_messages_due", "whatsapp_messages", ["status", "next_attempt_at"])
    op.create_index("uq_whatsapp_messages_reminder", "whatsapp_messages", ["appointment_id", "for_start"], unique=True,
                    postgresql_where=sa.text("kind = 'reminder'"), sqlite_where=sa.text("kind = 'reminder'"))
    # These were in the models but never created, so the activity log got slower as it grew.
    for column in ("tenant_id", "action", "entity", "timestamp"):
        op.create_index(f"ix_audit_logs_{column}", "audit_logs", [column], if_not_exists=True)


def downgrade() -> None:
    raise RuntimeError("Restore the backup made before the update to go back to version 0.7")
