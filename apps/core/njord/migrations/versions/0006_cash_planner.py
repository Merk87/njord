"""cash planner: buffers and corrections to detected items

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-30 16:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "planner_buffer",
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("buffer_minor", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("buffer_minor >= 0", name="buffer_not_negative"),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("account_id"),
    )
    op.create_table(
        "planner_item",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("ignored", sa.Boolean(), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=True),
        sa.Column("day", sa.Integer(), nullable=True),
        sa.CheckConstraint("day IS NULL OR (day >= 1 AND day <= 31)", name="planner_day_range"),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "key"),
    )


def downgrade() -> None:
    op.drop_table("planner_item")
    op.drop_table("planner_buffer")
