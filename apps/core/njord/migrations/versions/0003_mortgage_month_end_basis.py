"""allow the month_end interest basis

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-30 12:00:00.000000
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("mortgage") as batch:
        batch.drop_constraint("basis_values", type_="check")
        batch.create_check_constraint("basis_values", "basis IN ('daily', 'monthly', 'month_end')")


def downgrade() -> None:
    op.execute("UPDATE mortgage SET basis = 'daily' WHERE basis = 'month_end'")
    with op.batch_alter_table("mortgage") as batch:
        batch.drop_constraint("basis_values", type_="check")
        batch.create_check_constraint("basis_values", "basis IN ('daily', 'monthly')")
