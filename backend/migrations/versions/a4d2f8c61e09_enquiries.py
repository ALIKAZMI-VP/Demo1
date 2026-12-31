"""messages from the front page

Revision ID: a4d2f8c61e09
Revises: f3a91c5e7b20
"""
import sqlalchemy as sa
from alembic import op

revision = "a4d2f8c61e09"
down_revision = "f3a91c5e7b20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "enquiries", sa.Column("id", sa.UUID(), primary_key=True), sa.Column("name", sa.String(200), nullable=False),
        sa.Column("phone", sa.String(40)), sa.Column("email", sa.String(255)), sa.Column("salon", sa.String(200)),
        sa.Column("message", sa.Text(), nullable=False), sa.Column("status", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('new', 'done')", name="ck_enquiries_status"),
    )
    op.create_index("ix_enquiries_created_at", "enquiries", ["created_at"])


def downgrade() -> None:
    op.drop_table("enquiries")
