"""markets: tell open market shares from RSUs

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-01 12:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # SQLite cannot change a unique constraint in place, so the table is rebuilt.
    op.create_table(
        "position_new",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("ticker", sa.String(length=20), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False, server_default="open_market"),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("shares_micro", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("shares_micro >= 0", name="shares_not_negative"),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", "ticker", "kind", "as_of"),
    )
    op.execute(
        "INSERT INTO position_new (id, account_id, ticker, kind, as_of, shares_micro) "
        "SELECT id, account_id, ticker, 'open_market', as_of, shares_micro FROM position"
    )
    op.drop_table("position")
    op.rename_table("position_new", "position")


def downgrade() -> None:
    op.create_table(
        "position_old",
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
    op.execute(
        "INSERT OR IGNORE INTO position_old (id, account_id, ticker, as_of, shares_micro) "
        "SELECT id, account_id, ticker, as_of, shares_micro FROM position"
    )
    op.drop_table("position")
    op.rename_table("position_old", "position")
