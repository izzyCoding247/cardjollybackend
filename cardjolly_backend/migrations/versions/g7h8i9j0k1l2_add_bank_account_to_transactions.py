"""add bank_category_account_id to transactions

Revision ID: g7h8i9j0k1l2
Revises: f6a7b8c9d0e1
Create Date: 2026-05-18

"""
from alembic import op
import sqlalchemy as sa


revision = 'g7h8i9j0k1l2'
down_revision = 'f6a7b8c9d0e1'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('transactions', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                'bank_category_account_id',
                sa.String(36),
                nullable=True
            )
        )
        batch_op.create_foreign_key(
            'fk_transactions_bank_category_account_id',
            'bank_category_accounts',
            ['bank_category_account_id'],
            ['id']
        )


def downgrade():
    with op.batch_alter_table('transactions', schema=None) as batch_op:
        batch_op.drop_constraint(
            'fk_transactions_bank_category_account_id',
            type_='foreignkey'
        )
        batch_op.drop_column('bank_category_account_id')
