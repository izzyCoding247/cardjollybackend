"""Add SupportedBank, SupportedCryptoPlatform, update BankAccount

Revision ID: add305ed227e
Revises: c465e755a42b
Create Date: 2026-03-11 11:01:31.780490

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'add305ed227e'
down_revision = 'c465e755a42b'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('supported_banks',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('code', sa.String(length=10), nullable=True),
    sa.Column('is_active', sa.Boolean(), server_default='1', nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    op.create_table('supported_crypto_platforms',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('has_pay_id', sa.Boolean(), server_default='0', nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default='1', nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    with op.batch_alter_table('bank_accounts', schema=None) as batch_op:
        batch_op.add_column(sa.Column('bank_id', sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column('crypto_platform_id', sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column('payment_id', sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column('network', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('name_verified', sa.Boolean(), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('is_approved', sa.Boolean(), server_default='0', nullable=False))
        batch_op.alter_column('account_number',
               existing_type=sa.VARCHAR(length=20),
               type_=sa.String(length=10),
               existing_nullable=True)
        batch_op.drop_index(batch_op.f('ix_bank_accounts_user_id'))
        batch_op.create_foreign_key('fk_bank_accounts_bank_id', 'supported_banks', ['bank_id'], ['id'])
        batch_op.create_foreign_key('fk_bank_accounts_crypto_platform_id', 'supported_crypto_platforms', ['crypto_platform_id'], ['id'])
        batch_op.drop_column('bank_name')
        batch_op.drop_column('crypto_type')


def downgrade():
    with op.batch_alter_table('bank_accounts', schema=None) as batch_op:
        batch_op.add_column(sa.Column('crypto_type', sa.VARCHAR(length=20), nullable=True))
        batch_op.add_column(sa.Column('bank_name', sa.VARCHAR(length=100), nullable=True))
        batch_op.drop_constraint('fk_bank_accounts_crypto_platform_id', type_='foreignkey')
        batch_op.drop_constraint('fk_bank_accounts_bank_id', type_='foreignkey')
        batch_op.create_index(batch_op.f('ix_bank_accounts_user_id'), ['user_id'], unique=False)
        batch_op.alter_column('account_number',
               existing_type=sa.String(length=10),
               type_=sa.VARCHAR(length=20),
               existing_nullable=True)
        batch_op.drop_column('is_approved')
        batch_op.drop_column('name_verified')
        batch_op.drop_column('network')
        batch_op.drop_column('payment_id')
        batch_op.drop_column('crypto_platform_id')
        batch_op.drop_column('bank_id')

    op.drop_table('supported_crypto_platforms')
    op.drop_table('supported_banks')