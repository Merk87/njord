"""markets: closing prices of listed securities and the shares each account holds

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-01 09:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "security_price",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ticker", sa.String(length=20), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("close_scaled", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ticker", "as_of"),
    )
    op.create_index("ix_price_ticker_date", "security_price", ["ticker", "as_of"])
    op.create_table(
        "position",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("ticker", sa.String(length=20), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("shares_micro", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("shares_micro >= 0", name="shares_not_negative"),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "ticker", "as_of"),
    )


def downgrade() -> None:
    op.drop_table("position")
    op.drop_index("ix_price_ticker_date", table_name="security_price")
    op.drop_table("security_price")
