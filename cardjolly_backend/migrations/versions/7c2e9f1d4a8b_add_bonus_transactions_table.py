"""Add bonus_transactions table

Revision ID: 7c2e9f1d4a8b
Revises: 3f8a1b2c9d4e
Create Date: 2026-04-18

What this migration does:
  Creates the bonus_transactions table which records every bonus credit
  made to a user's wallet (signup bonuses and referral bonuses).

  This table is user-facing — it drives the bonus entries shown in
  the transaction history page alongside trades and withdrawals.

  Only successful credits are recorded. Failed credits are logged to
  stderr but not stored (nothing useful to show the user).
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = '7c2e9f1d4a8b'
down_revision = '3f8a1b2c9d4e'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = inspector.get_table_names()

    if 'bonus_transactions' not in existing_tables:
        op.create_table(
            'bonus_transactions',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column(
                'user_id',
                sa.String(36),
                sa.ForeignKey('users.id'),
                nullable=False,
                index=True
            ),
            sa.Column('bonus_type', sa.String(30), nullable=False),
            sa.Column('amount', sa.Numeric(20, 2), nullable=False),
            sa.Column('description', sa.String(255), nullable=False),
            sa.Column('related_user_id', sa.String(36), nullable=True),
            sa.Column(
                'created_at',
                sa.DateTime,
                nullable=False,
                server_default=sa.func.now()
            ),
        )

    existing_indexes = [i['name'] for i in inspector.get_indexes('bonus_transactions')]
    if 'ix_bonus_transactions_user_id' not in existing_indexes:
        op.create_index(
            'ix_bonus_transactions_user_id',
            'bonus_transactions',
            ['user_id']
        )


def downgrade():
    op.drop_index('ix_bonus_transactions_user_id', table_name='bonus_transactions')
    op.drop_table('bonus_transactions')