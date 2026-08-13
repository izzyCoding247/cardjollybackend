"""add previous rate columns

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-05-17 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'c3d4e5f6a7b8'
down_revision = 'b2c3d4e5f6a7'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'giftcard_rates',
        sa.Column('previous_market_rate_per_unit', sa.Numeric(10, 2), nullable=True)
    )
    op.add_column(
        'bank_category_rates',
        sa.Column('previous_market_rate_per_usd', sa.Numeric(10, 2), nullable=True)
    )
    op.add_column(
        'admin_crypto_wallet_rates',
        sa.Column('previous_market_rate_per_unit', sa.Numeric(20, 2), nullable=True)
    )


def downgrade():
    op.drop_column('giftcard_rates', 'previous_market_rate_per_unit')
    op.drop_column('bank_category_rates', 'previous_market_rate_per_usd')
    op.drop_column('admin_crypto_wallet_rates', 'previous_market_rate_per_unit')
