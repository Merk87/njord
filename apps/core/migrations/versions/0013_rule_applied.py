"""categories: remember which payments a rule categorised

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-01 18:00:00.000000
"""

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
    # Plain SQL plus the pure payee_key function, so the migration does not depend on the models.
    from njord.reporting.payees import payee_key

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
            )  # noqa: S608


def downgrade() -> None:
    with op.batch_alter_table("bank_transaction") as batch:
        batch.drop_column("rule_applied")
