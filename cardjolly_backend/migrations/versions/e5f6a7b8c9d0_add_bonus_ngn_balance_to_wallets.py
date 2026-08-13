"""add bonus_ngn_balance to wallets

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-05-17

"""
from alembic import op
import sqlalchemy as sa

revision = 'e5f6a7b8c9d0'
down_revision = 'd4e5f6a7b8c9'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'wallets',
        sa.Column('bonus_ngn_balance', sa.Numeric(20, 2), nullable=False, server_default='0')
    )


def downgrade():
    op.drop_column('wallets', 'bonus_ngn_balance')
