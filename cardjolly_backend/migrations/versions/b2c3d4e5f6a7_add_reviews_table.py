"""add reviews table

Revision ID: b2c3d4e5f6a7
Revises: 59705de58b77
Create Date: 2026-05-16 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'b2c3d4e5f6a7'
down_revision = '59705de58b77'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'reviews',
        sa.Column('id',               sa.String(length=36),  nullable=False),
        sa.Column('reviewer_name',    sa.String(length=100), nullable=False),
        sa.Column('reviewer_rank',    sa.String(length=100), nullable=True),
        sa.Column('image_url',        sa.String(length=500), nullable=True),
        sa.Column('image_public_id',  sa.String(length=200), nullable=True),
        sa.Column('stars',            sa.Integer(),          nullable=False, server_default='5'),
        sa.Column('review_text',      sa.String(length=500), nullable=False),
        sa.Column('display_order',    sa.Integer(),          nullable=False, server_default='0'),
        sa.Column('is_active',        sa.Boolean(),          nullable=False, server_default=sa.true()),
        sa.Column('created_at',       sa.DateTime(),         nullable=False),
        sa.Column('updated_at',       sa.DateTime(),         nullable=False),
        sa.PrimaryKeyConstraint('id')
    )


def downgrade():
    op.drop_table('reviews')
