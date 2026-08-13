"""Add hero background and how-it-works step images to platform_settings

Revision ID: c9d8e7f6a5b4
Revises: acdaf6c77d9b
Create Date: 2026-05-15 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c9d8e7f6a5b4'
down_revision = 'acdaf6c77d9b'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('platform_settings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('hero_bg_image_url', sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column('hero_bg_image_public_id', sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column('hiw_step1_image_url', sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column('hiw_step1_image_public_id', sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column('hiw_step2_image_url', sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column('hiw_step2_image_public_id', sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column('hiw_step3_image_url', sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column('hiw_step3_image_public_id', sa.String(length=200), nullable=True))


def downgrade():
    with op.batch_alter_table('platform_settings', schema=None) as batch_op:
        batch_op.drop_column('hiw_step3_image_public_id')
        batch_op.drop_column('hiw_step3_image_url')
        batch_op.drop_column('hiw_step2_image_public_id')
        batch_op.drop_column('hiw_step2_image_url')
        batch_op.drop_column('hiw_step1_image_public_id')
        batch_op.drop_column('hiw_step1_image_url')
        batch_op.drop_column('hero_bg_image_public_id')
        batch_op.drop_column('hero_bg_image_url')
