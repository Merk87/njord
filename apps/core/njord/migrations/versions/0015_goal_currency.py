"""goal currency: a savings goal keeps the currency it was made in

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-02 20:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("savings_goal") as batch:
        batch.add_column(
            sa.Column("currency", sa.String(length=3), nullable=False, server_default="GBP")
        )
    # Existing goals were made in the general currency of the time: the one chosen at setup.
    bind = op.get_bind()
    chosen = bind.execute(
        sa.text("SELECT value FROM app_meta WHERE key = 'reporting_currency'")
    ).scalar()
    if chosen:
        bind.execute(sa.text("UPDATE savings_goal SET currency = :c"), {"c": chosen})


def downgrade() -> None:
    with op.batch_alter_table("savings_goal") as batch:
        batch.drop_column("currency")
