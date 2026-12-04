"""category rules: one category per payee, remembered for later imports

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-30 23:30:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "category_rule",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("payee_key", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("payee_key"),
    )


def downgrade() -> None:
    op.drop_table("category_rule")
