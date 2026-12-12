"""initial orders and order_items tables

Revision ID: 0001_initial_orders
Revises:
Create Date: 2026-12-03 18:28:00.000000
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0001_initial_orders"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = inspector.get_table_names()

    if "orders" not in existing_tables:
        op.create_table(
            "orders",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("user_id", sa.String(length=128), nullable=True),
            sa.Column("session_id", sa.String(length=128), nullable=True),
            sa.Column("customer_name", sa.String(length=255), nullable=False),
            sa.Column("customer_contact", sa.String(length=255), nullable=False),
            sa.Column("delivery_address", sa.String(length=500), nullable=True),
            sa.Column("comment", sa.String(length=1000), nullable=True),
            sa.Column("total_amount", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.Column("status", sa.String(length=50), server_default=sa.text("'pending_payment'"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_orders_user_id", "orders", ["user_id"], unique=False)
        op.create_index("ix_orders_session_id", "orders", ["session_id"], unique=False)
    else:
        existing_columns = {col["name"] for col in inspector.get_columns("orders")}
        if "user_id" not in existing_columns:
            op.add_column("orders", sa.Column("user_id", sa.String(length=128), nullable=True))
            op.create_index("ix_orders_user_id", "orders", ["user_id"], unique=False)
        if "session_id" not in existing_columns:
            op.add_column("orders", sa.Column("session_id", sa.String(length=128), nullable=True))
            op.create_index("ix_orders_session_id", "orders", ["session_id"], unique=False)

    if "order_items" not in existing_tables:
        op.create_table(
            "order_items",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("order_id", sa.Integer(), nullable=False),
            sa.Column("artwork_id", sa.String(length=100), nullable=False),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("price", sa.Numeric(precision=10, scale=2), nullable=False),
            sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_order_items_order_id", "order_items", ["order_id"], unique=False)


def downgrade() -> None:
    op.drop_table("order_items")
    op.drop_table("orders")

