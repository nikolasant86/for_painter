"""add idempotency_key unique index to orders

Revision ID: 0002_idempotency_key
Revises: 0001_initial_orders
Create Date: 2026-12-11 16:35:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_idempotency_key"
down_revision = "0001_initial_orders"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
    )
    op.create_index(
        "uq_orders_idempotency_key",
        "orders",
        ["idempotency_key"],
        unique=True,
    )

def downgrade() -> None:
    op.drop_index("uq_orders_idempotency_key", table_name="orders")
    op.drop_column("orders", "idempotency_key")
