"""phase 5.4 admin crypto wallets standalone and rates

Revision ID: 605c40f38233
Revises: 5ae7e0a7255a
Create Date: 2026-03-26 07:42:35.763234

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '605c40f38233'
down_revision = '5ae7e0a7255a'
branch_labels = None
depends_on = None


def upgrade():
    # Current DB state of admin_crypto_wallets:
    #   id, crypto_platform_id, wallet_address, network, label,
    #   qr_code_url, is_active, created_at, updated_at, logo_url
    #
    # What we need after:
    #   id, wallet_address, network, label, qr_code_url,
    #   is_active, created_at, updated_at, logo_url, name, symbol
    #
    # logo_url already exists — do NOT add it again.
    # batch_alter_table recreates the full table so the FK to
    # supported_crypto_platforms drops automatically with the column.

    with op.batch_alter_table('admin_crypto_wallets', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('name', sa.String(length=100), nullable=False,
                      server_default='Unknown')
        )
        batch_op.add_column(
            sa.Column('symbol', sa.String(length=20), nullable=False,
                      server_default='???')
        )
        batch_op.drop_index(
            batch_op.f('ix_admin_crypto_wallets_crypto_platform_id')
        )
        batch_op.drop_constraint(
            batch_op.f('unique_admin_wallet'), type_='unique'
        )
        batch_op.create_unique_constraint(
            'unique_admin_wallet', ['name', 'network']
        )
        batch_op.drop_column('crypto_platform_id')

    # Create admin_crypto_wallet_rates — does not exist in DB yet
    op.create_table(
        'admin_crypto_wallet_rates',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('admin_crypto_wallet_id', sa.String(length=36),
                  nullable=False),
        sa.Column('market_rate_per_unit', sa.Numeric(precision=20, scale=2),
                  nullable=False),
        sa.Column('margin_percentage', sa.Numeric(precision=5, scale=2),
                  nullable=True),
        sa.Column('min_amount_usd', sa.Numeric(precision=10, scale=2),
                  nullable=False),
        sa.Column('max_amount_usd', sa.Numeric(precision=10, scale=2),
                  nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ['admin_crypto_wallet_id'],
            ['admin_crypto_wallets.id'],
            ondelete='CASCADE'
        ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint(
            'admin_crypto_wallet_id',
            name='unique_crypto_wallet_rate'
        )
    )
    with op.batch_alter_table(
        'admin_crypto_wallet_rates', schema=None
    ) as batch_op:
        batch_op.create_index(
            batch_op.f(
                'ix_admin_crypto_wallet_rates_admin_crypto_wallet_id'
            ),
            ['admin_crypto_wallet_id'],
            unique=False
        )


def downgrade():
    with op.batch_alter_table(
        'admin_crypto_wallet_rates', schema=None
    ) as batch_op:
        batch_op.drop_index(
            batch_op.f(
                'ix_admin_crypto_wallet_rates_admin_crypto_wallet_id'
            )
        )
    op.drop_table('admin_crypto_wallet_rates')

    with op.batch_alter_table('admin_crypto_wallets', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('crypto_platform_id', sa.VARCHAR(length=36),
                      nullable=False, server_default='')
        )
        batch_op.drop_constraint('unique_admin_wallet', type_='unique')
        batch_op.create_unique_constraint(
            batch_op.f('unique_admin_wallet'),
            ['crypto_platform_id', 'wallet_address', 'network']
        )
        batch_op.create_index(
            batch_op.f('ix_admin_crypto_wallets_crypto_platform_id'),
            ['crypto_platform_id'],
            unique=False
        )
        batch_op.drop_column('symbol')
        batch_op.drop_column('name')