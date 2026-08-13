"""Replace hero_bg columns on platform_settings with hero_bg_images table

Migrates any existing hero background image URL into the new table
before dropping the old columns so no data is lost.

Revision ID: d1c2b3a4f5e6
Revises: c9d8e7f6a5b4
Create Date: 2026-05-15 01:00:00.000000

"""
import uuid
from datetime import datetime
from alembic import op
import sqlalchemy as sa


revision = 'd1c2b3a4f5e6'
down_revision = 'c9d8e7f6a5b4'
branch_labels = None
depends_on = None


def upgrade():
    # 1. Create the new hero_bg_images table
    op.create_table(
        'hero_bg_images',
        sa.Column('id',            sa.String(length=36),  nullable=False),
        sa.Column('image_url',     sa.String(length=500), nullable=False),
        sa.Column('public_id',     sa.String(length=200), nullable=True),
        sa.Column('display_order', sa.Integer(),          nullable=False, server_default='0'),
        sa.Column('created_at',    sa.DateTime(),         nullable=False),
        sa.PrimaryKeyConstraint('id')
    )

    # 2. Migrate existing single image (if any) into the new table
    conn = op.get_bind()
    try:
        result = conn.execute(sa.text(
            "SELECT hero_bg_image_url, hero_bg_image_public_id "
            "FROM platform_settings WHERE id = 1"
        ))
        row = result.fetchone()
        if row and row[0]:
            conn.execute(sa.text(
                "INSERT INTO hero_bg_images "
                "(id, image_url, public_id, display_order, created_at) "
                "VALUES (:id, :url, :pid, :ord, :cat)"
            ), {
                "id":  str(uuid.uuid4()),
                "url": row[0],
                "pid": row[1],
                "ord": 0,
                "cat": datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
            })
    except Exception:
        # Columns may not exist if the schema was already partially applied
        pass

    # 3. Drop the now-redundant columns from platform_settings
    with op.batch_alter_table('platform_settings', schema=None) as batch_op:
        batch_op.drop_column('hero_bg_image_url')
        batch_op.drop_column('hero_bg_image_public_id')


def downgrade():
    # 1. Restore the single-image columns on platform_settings
    with op.batch_alter_table('platform_settings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('hero_bg_image_url',       sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column('hero_bg_image_public_id', sa.String(length=200), nullable=True))

    # 2. Copy the first image back into platform_settings
    conn = op.get_bind()
    result = conn.execute(sa.text(
        "SELECT image_url, public_id FROM hero_bg_images "
        "ORDER BY display_order ASC, created_at ASC LIMIT 1"
    ))
    row = result.fetchone()
    if row:
        conn.execute(sa.text(
            "UPDATE platform_settings "
            "SET hero_bg_image_url = :url, hero_bg_image_public_id = :pid "
            "WHERE id = 1"
        ), {"url": row[0], "pid": row[1]})

    # 3. Drop the table
    op.drop_table('hero_bg_images')
