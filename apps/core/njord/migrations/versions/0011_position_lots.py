"""markets: positions become lots (shares added or sold, with the price paid)

Until now a line said "from this date the account holds N shares" (a running total). A lot says
how many shares were added or sold that day and at what price, which is what a cost basis needs.
Existing lines are converted: each becomes the difference from the line before it.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-01 14:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "position_new",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("ticker", sa.String(length=20), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False, server_default="open_market"),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("shares_micro", sa.BigInteger(), nullable=False),
        sa.Column("price_scaled", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(["account_id"], ["account.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, account_id, ticker, kind, as_of, shares_micro FROM position "
            "ORDER BY account_id, ticker, kind, as_of, id"
        )
    ).fetchall()
    previous: dict[tuple, int] = {}
    for row in rows:
        group = (row.account_id, row.ticker, row.kind)
        delta = row.shares_micro - previous.get(group, 0)
        previous[group] = row.shares_micro
        bind.execute(
            sa.text(
                "INSERT INTO position_new (id, account_id, ticker, kind, as_of, shares_micro) "
                "VALUES (:id, :account_id, :ticker, :kind, :as_of, :delta)"
            ),
            {
                "id": row.id,
                "account_id": row.account_id,
                "ticker": row.ticker,
                "kind": row.kind,
                "as_of": row.as_of,
                "delta": delta,
            },
        )
    op.drop_table("position")
    op.rename_table("position_new", "position")


def downgrade() -> None:
    op.create_table(
        "position_old",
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
    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, account_id, ticker, kind, as_of, shares_micro FROM position "
            "ORDER BY account_id, ticker, kind, as_of, id"
        )
    ).fetchall()
    running: dict[tuple, int] = {}
    last: dict[tuple, tuple] = {}
    for row in rows:
        group = (row.account_id, row.ticker, row.kind)
        running[group] = running.get(group, 0) + row.shares_micro
        last[(*group, row.as_of)] = (row.id, running[group])
    for (account_id, ticker, kind, as_of), (row_id, total) in last.items():
        bind.execute(
            sa.text(
                "INSERT INTO position_old (id, account_id, ticker, kind, as_of, shares_micro) "
                "VALUES (:id, :a, :t, :k, :d, :s)"
            ),
            {"id": row_id, "a": account_id, "t": ticker, "k": kind, "d": as_of, "s": max(total, 0)},
        )
    op.drop_table("position")
    op.rename_table("position_old", "position")
