"""Add faq_items table and platform site settings columns

Revision ID: a1b2c3d4e5f6
Revises: 9073a7629a65
Create Date: 2026-04-04 21:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a1b2c3d4e5f6'
down_revision = '9073a7629a65'
branch_labels = None
depends_on = None


def upgrade():
    # Create faq_items table
    op.create_table(
        'faq_items',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('question', sa.String(length=500), nullable=False),
        sa.Column('answer', sa.Text(), nullable=False),
        sa.Column('display_order', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )

    # Add site settings columns to platform_settings
    with op.batch_alter_table('platform_settings', schema=None) as batch_op:
        # Branding
        batch_op.add_column(sa.Column('site_name', sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column('tagline', sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column('logo_url', sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column('logo_public_id', sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column('favicon_url', sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column('favicon_public_id', sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column('primary_color', sa.String(length=20), nullable=True))
        # SEO
        batch_op.add_column(sa.Column('meta_title', sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column('meta_description', sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column('meta_keywords', sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column('og_image_url', sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column('og_image_public_id', sa.String(length=200), nullable=True))
        # Support & Contact
        batch_op.add_column(sa.Column('support_email', sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column('support_whatsapp', sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column('support_phone', sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column('support_hours', sa.String(length=200), nullable=True))
        # Social
        batch_op.add_column(sa.Column('social_twitter', sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column('social_instagram', sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column('social_facebook', sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column('social_telegram', sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column('social_youtube', sa.String(length=300), nullable=True))
        # Legal content
        batch_op.add_column(sa.Column('terms_content', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('privacy_content', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('about_content', sa.Text(), nullable=True))
        # Announcement banner
        batch_op.add_column(sa.Column('announcement_text', sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column('announcement_active', sa.Boolean(), nullable=False, server_default='0'))
        # Maintenance mode
        batch_op.add_column(sa.Column('maintenance_mode', sa.Boolean(), nullable=False, server_default='0'))
        batch_op.add_column(sa.Column('maintenance_message', sa.String(length=500), nullable=True))


def downgrade():
    with op.batch_alter_table('platform_settings', schema=None) as batch_op:
        batch_op.drop_column('maintenance_message')
        batch_op.drop_column('maintenance_mode')
        batch_op.drop_column('announcement_active')
        batch_op.drop_column('announcement_text')
        batch_op.drop_column('about_content')
        batch_op.drop_column('privacy_content')
        batch_op.drop_column('terms_content')
        batch_op.drop_column('social_youtube')
        batch_op.drop_column('social_telegram')
        batch_op.drop_column('social_facebook')
        batch_op.drop_column('social_instagram')
        batch_op.drop_column('social_twitter')
        batch_op.drop_column('support_hours')
        batch_op.drop_column('support_phone')
        batch_op.drop_column('support_whatsapp')
        batch_op.drop_column('support_email')
        batch_op.drop_column('og_image_public_id')
        batch_op.drop_column('og_image_url')
        batch_op.drop_column('meta_keywords')
        batch_op.drop_column('meta_description')
        batch_op.drop_column('meta_title')
        batch_op.drop_column('primary_color')
        batch_op.drop_column('favicon_public_id')
        batch_op.drop_column('favicon_url')
        batch_op.drop_column('logo_public_id')
        batch_op.drop_column('logo_url')
        batch_op.drop_column('tagline')
        batch_op.drop_column('site_name')

    op.drop_table('faq_items')
