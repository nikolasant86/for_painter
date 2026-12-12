"""initial payments table

Revision ID: 0001_initial_payments
Revises:
Create Date: 2026-12-05 00:30:00.000000
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0001_initial_payments"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "payments" not in inspector.get_table_names():
        op.create_table(
            "payments",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("order_id", sa.Integer(), nullable=False),
            sa.Column("amount", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column("currency", sa.String(length=10), server_default=sa.text("'RUB'"), nullable=False),
            sa.Column("user_email", sa.String(length=255), nullable=True),
            sa.Column("artwork_ids", sa.JSON(), nullable=False),
            sa.Column("provider", sa.String(length=50), server_default=sa.text("'mock'"), nullable=False),
            sa.Column("provider_payment_id", sa.String(length=255), nullable=True),
            sa.Column("payment_url", sa.String(length=1000), nullable=True),
            sa.Column("status", sa.String(length=32), server_default=sa.text("'pending'"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_payments_order_id", "payments", ["order_id"], unique=False)
        op.create_index("ix_payments_provider_payment_id", "payments", ["provider_payment_id"], unique=False)
        op.create_index("ix_payments_status", "payments", ["status"], unique=False)


def downgrade() -> None:
    op.drop_table("payments")
