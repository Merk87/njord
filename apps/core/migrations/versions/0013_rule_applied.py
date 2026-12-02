"""categories: remember which payments a rule categorised

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-01 18:00:00.000000
"""

import re

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("bank_transaction") as batch:
        batch.add_column(
            sa.Column("rule_applied", sa.Boolean(), nullable=False, server_default=sa.false())
        )

    # Payments that already carry the category their payee's rule gives are taken to come from it.
    # Plain SQL and a frozen copy of payee_key, so the migration never changes with the app.
    bind = op.get_bind()
    rules = {
        row.payee_key: row.category
        for row in bind.execute(sa.text("SELECT payee_key, category FROM category_rule"))
    }
    if rules:
        marked = [
            row.id
            for row in bind.execute(
                sa.text(
                    "SELECT id, description, category FROM bank_transaction "
                    "WHERE category IS NOT NULL"
                )
            )
            if rules.get(payee_key(row.description)) == row.category
        ]
        for start in range(0, len(marked), 500):
            chunk = marked[start : start + 500]
            marks = ",".join(str(int(i)) for i in chunk)
            bind.execute(
                sa.text(f"UPDATE bank_transaction SET rule_applied = 1 WHERE id IN ({marks})")
            )


def downgrade() -> None:
    with op.batch_alter_table("bank_transaction") as batch:
        batch.drop_column("rule_applied")


# A copy of njord.reporting.payees.payee_key as it was when this migration was written.
_PREFIXES = (
    "direct debit to",
    "bill payment to",
    "card payment to",
    "card purchase",
    "standing order to",
    "faster payment to",
    "received from",
    "payment from",
    "transfer to",
)
_DETAIL = re.compile(r"\s+(?:to:|card:|reference:|ref:)\s*.*$", re.IGNORECASE)
_TRAILING_ON = re.compile(r"\s+on(?:\s+\d{1,2}\s+[A-Za-z]{3,9})?$", re.IGNORECASE)


def payee_key(description: str) -> str:
    text = " ".join(description.split())
    lowered = text.lower()
    for prefix in _PREFIXES:
        if lowered.startswith(prefix) and (len(text) == len(prefix) or text[len(prefix)] == " "):
            text = text[len(prefix) :].strip()
            break
    text = _DETAIL.sub("", text)
    text = _TRAILING_ON.sub("", text)
    words = [w for w in text.split() if not w.isdigit() and "*" not in w]
    return (" ".join(words[:5]) or "Unnamed").upper()
