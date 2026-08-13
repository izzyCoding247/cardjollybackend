"""Phase 5.6 transaction extended

Revision ID: b513c72dc987
Revises: 605c40f38233
Create Date: 2026-03-27 23:50:29.200661

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b513c72dc987'
down_revision = '605c40f38233'
branch_labels = None
depends_on = None


def upgrade():
    # order_id, trade_type, and bank_category_id were never added by any
    # prior migration, so we must add them here before altering/constraining them.
    with op.batch_alter_table('transactions', schema=None) as batch_op:
        batch_op.add_column(sa.Column('order_id', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('trade_type', sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column('bank_category_id', sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column('transfer_type', sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column('sender_name', sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column('admin_crypto_wallet_id', sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column('amount_usd', sa.Numeric(precision=10, scale=2), nullable=True))

    # Back-fill order_id and trade_type so the NOT NULL constraint can be set.
    # Uses the transaction's own id as a unique placeholder for order_id.
    op.execute("UPDATE transactions SET order_id = id WHERE order_id IS NULL")
    op.execute("UPDATE transactions SET trade_type = 'gift_card' WHERE trade_type IS NULL")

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
        batch_op.create_index(batch_op.f('ix_transactions_trade_type'), ['trade_type'], unique=False)
        batch_op.create_unique_constraint('uq_transactions_order_id', ['order_id'])
        batch_op.create_foreign_key('fk_transactions_admin_crypto_wallet_id', 'admin_crypto_wallets', ['admin_crypto_wallet_id'], ['id'])
        batch_op.create_foreign_key('fk_transactions_bank_category_id', 'bank_categories', ['bank_category_id'], ['id'])


def downgrade():
    with op.batch_alter_table('transactions', schema=None) as batch_op:
        batch_op.drop_constraint('fk_transactions_bank_category_id', type_='foreignkey')
        batch_op.drop_constraint('fk_transactions_admin_crypto_wallet_id', type_='foreignkey')
        batch_op.drop_constraint('uq_transactions_order_id', type_='unique')
        batch_op.drop_index(batch_op.f('ix_transactions_trade_type'))
        batch_op.alter_column('card_value',
               existing_type=sa.NUMERIC(precision=10, scale=2),
               nullable=False)
        batch_op.alter_column('giftcard_rate_id',
               existing_type=sa.VARCHAR(length=36),
               nullable=False)
        batch_op.drop_column('amount_usd')
        batch_op.drop_column('admin_crypto_wallet_id')
        batch_op.drop_column('sender_name')
        batch_op.drop_column('transfer_type')
        batch_op.drop_column('bank_category_id')
        batch_op.drop_column('trade_type')
        batch_op.drop_column('order_id')