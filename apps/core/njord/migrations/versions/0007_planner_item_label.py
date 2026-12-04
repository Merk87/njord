"""cash planner: the owner's own name for a recurring item

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-30 23:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("planner_item") as batch:
        batch.add_column(sa.Column("label", sa.String(length=80), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("planner_item") as batch:
        batch.drop_column("label")
