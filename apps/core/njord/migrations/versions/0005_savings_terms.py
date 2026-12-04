"""fixed-rate savings terms

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-30 14:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "savings_term",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("aer_ppm", sa.Integer(), nullable=False),
        sa.Column("fixed_until", sa.Date(), nullable=True),
        sa.CheckConstraint("aer_ppm >= 0 AND aer_ppm <= 1000000", name="aer_range"),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "effective_from"),
    )


def downgrade() -> None:
    op.drop_table("savings_term")
