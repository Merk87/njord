"""import formats: how a bank's CSV is read; import batches remember their account, file and ref

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-08 12:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "import_format",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("bank", sa.String(length=120), nullable=False),
        sa.Column("header_key", sa.String(length=64), nullable=False),
        sa.Column("header", sa.Text(), nullable=False),
        sa.Column("mapping", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bank", "header_key"),
        # Batches name a format by id ("tx_format:<id>/1"): a deleted format's id is never reused.
        sqlite_autoincrement=True,
    )
    op.create_index("ix_import_format_header_key", "import_format", ["header_key"])

    # Plain ADD COLUMN, not a batch rebuild: payments and balances reference import_batch, and
    # SQLite cannot drop (so cannot rebuild) a table whose rows are still referenced, which a
    # migration, run inside a transaction, cannot turn off. A column that is added with a
    # foreign key must default to NULL, which it does.
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("import_batch")}
    if "account_id" not in have:  # a downgrade leaves it (see there)
        op.execute("ALTER TABLE import_batch ADD COLUMN account_id INTEGER REFERENCES account (id)")
    op.add_column("import_batch", sa.Column("file_name", sa.String(length=255), nullable=True))
    op.add_column("import_batch", sa.Column("undone_at", sa.DateTime(), nullable=True))
    # The bank reference a batch gave its account and the one its file named: undo takes the
    # first back once no standing import of the account names it.
    op.add_column("import_batch", sa.Column("ref_set", sa.String(length=100), nullable=True))
    op.add_column("import_batch", sa.Column("file_ref", sa.String(length=100), nullable=True))
    # Existing batches: the account of their payments, else of their balances (when all of a
    # batch's balances belong to one account). Temporary indexes keep this one pass over each
    # table instead of a scan per batch; a batch that already has an account is left alone.
    op.execute("CREATE INDEX tmp_tx_batch ON bank_transaction (import_batch_id)")
    op.execute("CREATE INDEX tmp_snap_batch ON balance_snapshot (import_batch_id)")
    op.execute(
        """
        UPDATE import_batch SET account_id = COALESCE(
            (SELECT MIN(account_id) FROM bank_transaction
              WHERE bank_transaction.import_batch_id = import_batch.id),
            (SELECT MIN(account_id) FROM balance_snapshot
              WHERE balance_snapshot.import_batch_id = import_batch.id
              HAVING COUNT(DISTINCT account_id) = 1)
        )
        WHERE account_id IS NULL
        """
    )
    op.execute("DROP INDEX tmp_tx_batch")
    op.execute("DROP INDEX tmp_snap_batch")


def downgrade() -> None:
    # SQLite cannot drop a column that has a foreign key, and the table cannot be rebuilt (see
    # upgrade), so account_id stays: it is empty-able, unused by older code, and upgrade copes.
    op.drop_column("import_batch", "file_ref")
    op.drop_column("import_batch", "ref_set")
    op.drop_column("import_batch", "undone_at")
    op.drop_column("import_batch", "file_name")
    op.drop_index("ix_import_format_header_key", table_name="import_format")
    op.drop_table("import_format")
