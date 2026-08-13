"""Fix transactions missing columns (order_id, trade_type, bank_category_id)

This is a recovery migration. Migration b513c72dc987 tried to ALTER columns
that were never added by any prior migration. If the DB was stamped at
b513c72dc987 without the SQL actually running, this migration ensures the
columns and constraints are present.

Revision ID: f1a2b3c4d5e6
Revises: 62b2d488dbe5
Create Date: 2026-04-09 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text


# revision identifiers, used by Alembic.
revision = 'f1a2b3c4d5e6'
down_revision = '62b2d488dbe5'
branch_labels = None
depends_on = None


def _column_exists(table, column):
    bind = op.get_bind()
    inspector = inspect(bind)
    cols = [c['name'] for c in inspector.get_columns(table)]
    return column in cols


def _index_exists(table, index_name):
    bind = op.get_bind()
    inspector = inspect(bind)
    indexes = [i['name'] for i in inspector.get_indexes(table)]
    return index_name in indexes


def _constraint_exists(table, constraint_name, kind='unique'):
    bind = op.get_bind()
    inspector = inspect(bind)
    if kind == 'unique':
        constraints = [c['name'] for c in inspector.get_unique_constraints(table)]
    else:
        constraints = [c['name'] for c in inspector.get_foreign_keys(table)]
    return constraint_name in constraints


def upgrade():
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == 'sqlite'

    if not is_sqlite:
        # PostgreSQL only — SQLite doesn't support IF NOT EXISTS in ALTER TABLE
        # On a fresh local SQLite DB, these columns already exist from b513c72dc987
        for col_sql in [
            "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS order_id VARCHAR(20)",
            "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS trade_type VARCHAR(10)",
            "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS bank_category_id VARCHAR(36)",
            "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS transfer_type VARCHAR(10)",
            "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS sender_name VARCHAR(100)",
            "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS admin_crypto_wallet_id VARCHAR(36)",
            "ALTER TABLE transactions ADD COLUMN IF NOT EXISTS amount_usd NUMERIC(10, 2)",
        ]:
            bind.execute(text(col_sql))

        bind.execute(text("UPDATE transactions SET order_id = id WHERE order_id IS NULL"))
        bind.execute(text("UPDATE transactions SET trade_type = 'gift_card' WHERE trade_type IS NULL"))

        with op.batch_alter_table('transactions', schema=None) as batch_op:
            batch_op.alter_column('order_id',
                   existing_type=sa.VARCHAR(length=20),
                   nullable=False)
            batch_op.alter_column('trade_type',
                   existing_type=sa.VARCHAR(length=10),
                   nullable=False)
            batch_op.alter_column('giftcard_rate_id',
                   existing_type=sa.VARCHAR(length=36),
                   nullable=True)
            batch_op.alter_column('card_value',
                   existing_type=sa.NUMERIC(precision=10, scale=2),
                   nullable=True)

        if not _index_exists('transactions', 'ix_transactions_trade_type'):
            op.create_index('ix_transactions_trade_type', 'transactions', ['trade_type'], unique=False)

        if not _constraint_exists('transactions', 'uq_transactions_order_id', kind='unique'):
            op.execute(text(
                "ALTER TABLE transactions ADD CONSTRAINT uq_transactions_order_id UNIQUE (order_id)"
            ))

        if not _constraint_exists('transactions', 'fk_transactions_admin_crypto_wallet_id', kind='foreign'):
            op.create_foreign_key(
                'fk_transactions_admin_crypto_wallet_id',
                'transactions', 'admin_crypto_wallets',
                ['admin_crypto_wallet_id'], ['id']
            )

        if not _constraint_exists('transactions', 'fk_transactions_bank_category_id', kind='foreign'):
            op.create_foreign_key(
                'fk_transactions_bank_category_id',
                'transactions', 'bank_categories',
                ['bank_category_id'], ['id']
            )


def downgrade():
    # This migration is a recovery; downgrade is a no-op to avoid data loss.
    pass