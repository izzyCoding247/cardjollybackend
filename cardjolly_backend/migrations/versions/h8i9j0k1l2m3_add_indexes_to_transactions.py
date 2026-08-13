"""add created_at and compound status+created_at indexes to transactions

Revision ID: h8i9j0k1l2m3
Revises: g7h8i9j0k1l2
Create Date: 2026-05-22

Uses inspector-based existence checks before every CREATE INDEX so this
migration is safe to run on any database state — whether the index was
already created by an earlier migration, by flask db migrate, or by
SQLAlchemy automatically (e.g. from index=True on a column definition).

"""
from alembic import op
from sqlalchemy import inspect


revision = 'h8i9j0k1l2m3'
down_revision = 'g7h8i9j0k1l2'
branch_labels = None
depends_on = None


def _existing_indexes(table):
    bind = op.get_bind()
    return {idx["name"] for idx in inspect(bind).get_indexes(table)}


def upgrade():
    existing = _existing_indexes("transactions")

    if "ix_transactions_created_at" not in existing:
        op.create_index(
            "ix_transactions_created_at",
            "transactions",
            ["created_at"],
            unique=False,
        )

    if "ix_transactions_status" not in existing:
        op.create_index(
            "ix_transactions_status",
            "transactions",
            ["status"],
            unique=False,
        )

    if "ix_transactions_status_created_at" not in existing:
        op.create_index(
            "ix_transactions_status_created_at",
            "transactions",
            ["status", "created_at"],
            unique=False,
        )


def downgrade():
    existing = _existing_indexes("transactions")

    if "ix_transactions_status_created_at" in existing:
        op.drop_index("ix_transactions_status_created_at", table_name="transactions")

    if "ix_transactions_status" in existing:
        op.drop_index("ix_transactions_status", table_name="transactions")

    if "ix_transactions_created_at" in existing:
        op.drop_index("ix_transactions_created_at", table_name="transactions")
