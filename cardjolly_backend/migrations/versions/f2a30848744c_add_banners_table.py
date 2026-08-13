"""Add banners table

Revision ID: f2a30848744c
Revises: ce374314a2a5
Create Date: 2026-04-12 07:46:49.518665

"""
from alembic import op
import sqlalchemy as sa

revision = 'f2a30848744c'
down_revision = 'ce374314a2a5'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'banners',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('title', sa.String(length=100), nullable=False),
        sa.Column('description', sa.String(length=300), nullable=True),
        sa.Column('action_url', sa.String(length=200), nullable=True),
        sa.Column('gradient', sa.String(length=200), nullable=True),
        sa.Column('image_url', sa.String(length=500), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='1'),
        sa.Column('display_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )


def downgrade():
    op.drop_table('banners')