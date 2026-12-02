"""markets: the grant date and grant price of an RSU package

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-01 16:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("position") as batch:
        batch.add_column(sa.Column("grant_date", sa.Date(), nullable=True))
        batch.add_column(sa.Column("grant_price_scaled", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("position") as batch:
        batch.drop_column("grant_price_scaled")
        batch.drop_column("grant_date")
