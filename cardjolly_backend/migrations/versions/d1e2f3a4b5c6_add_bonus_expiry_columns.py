"""add bonus expiry columns

Revision ID: d1e2f3a4b5c6
Revises: 7c2e9f1d4a8b
Create Date: 2026-04-26 00:00:00.000000

Adds:
  - platform_settings.bonus_expiry_days  (INTEGER NOT NULL DEFAULT 30)
  - phone_bonuses.expires_at             (DATETIME nullable)
"""
from alembic import op
import sqlalchemy as sa

revision = 'd1e2f3a4b5c6'
down_revision = '7c2e9f1d4a8b'
branch_labels = None
depends_on = None


def upgrade():
    # How many days from signup the user has to claim the bonus (0 = never)
    with op.batch_alter_table('platform_settings', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('bonus_expiry_days', sa.Integer(), nullable=False, server_default='30')
        )

    # UTC deadline snapshotted at user registration
    with op.batch_alter_table('phone_bonuses', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('expires_at', sa.DateTime(), nullable=True)
        )


def downgrade():
    with op.batch_alter_table('phone_bonuses', schema=None) as batch_op:
        batch_op.drop_column('expires_at')

    with op.batch_alter_table('platform_settings', schema=None) as batch_op:
        batch_op.drop_column('bonus_expiry_days')
