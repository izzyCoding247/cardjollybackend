"""add bonus_countdown_visible to platform_settings

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-05-17

"""
from alembic import op
import sqlalchemy as sa

revision = 'd4e5f6a7b8c9'
down_revision = 'c3d4e5f6a7b8'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'platform_settings',
        sa.Column('bonus_countdown_visible', sa.Boolean(), nullable=False, server_default=sa.true())
    )


def downgrade():
    op.drop_column('platform_settings', 'bonus_countdown_visible')
