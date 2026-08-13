"""add gross_profit_ngn and referral_bonus_ngn to transactions

Revision ID: i9j0k1l2m3n4
Revises: h8i9j0k1l2m3
Create Date: 2026-05-22

"""
import sqlalchemy as sa
from alembic import op


revision = 'i9j0k1l2m3n4'
down_revision = 'h8i9j0k1l2m3'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'transactions',
        sa.Column(
            'gross_profit_ngn',
            sa.Numeric(20, 2),
            nullable=False,
            server_default='0.00',
        )
    )
    op.add_column(
        'transactions',
        sa.Column(
            'referral_bonus_ngn',
            sa.Numeric(20, 2),
            nullable=False,
            server_default='0.00',
        )
    )


def downgrade():
    op.drop_column('transactions', 'referral_bonus_ngn')
    op.drop_column('transactions', 'gross_profit_ngn')
