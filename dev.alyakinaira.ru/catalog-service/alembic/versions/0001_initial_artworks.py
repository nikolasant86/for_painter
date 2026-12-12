"""initial artworks table

Revision ID: 0001_initial_artworks
Revises:
Create Date: 2026-12-03 17:04:00.000000
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0001_initial_artworks"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = inspector.get_table_names()

    if "artworks" not in existing_tables:
        op.create_table(
            "artworks",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("author", sa.String(length=255), nullable=False),
            sa.Column("material", sa.String(length=255), nullable=True),
            sa.Column("size", sa.String(length=100), nullable=True),
            sa.Column("price", sa.Integer(), nullable=False),
            sa.Column("image_url", sa.String(length=500), nullable=False),
            sa.Column("is_available", sa.Boolean(), server_default=sa.text("true"), nullable=False),
            sa.Column("status", sa.String(length=32), server_default=sa.text("'available'"), nullable=False),
            sa.Column("reserved_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
    else:
        existing_columns = {col["name"] for col in inspector.get_columns("artworks")}
        if "status" not in existing_columns:
            op.add_column(
                "artworks",
                sa.Column("status", sa.String(length=32), server_default=sa.text("'available'"), nullable=False),
            )
        if "reserved_until" not in existing_columns:
            op.add_column(
                "artworks",
                sa.Column("reserved_until", sa.DateTime(timezone=True), nullable=True),
            )
        op.execute("UPDATE artworks SET status = 'sold' WHERE is_available = FALSE AND status = 'available';")

    existing_indexes = {idx["name"] for idx in inspector.get_indexes("artworks")} if "artworks" in inspector.get_table_names() else set()
    if "ix_artworks_status_reserved_until" not in existing_indexes:
        op.create_index(
            "ix_artworks_status_reserved_until",
            "artworks",
            ["status", "reserved_until"],
            unique=False,
        )


def downgrade() -> None:
    op.drop_index("ix_artworks_status_reserved_until", table_name="artworks")
    op.drop_table("artworks")

