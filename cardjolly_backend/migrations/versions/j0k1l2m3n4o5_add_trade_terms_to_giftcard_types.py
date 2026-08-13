"""add trade_terms to giftcard_types

Revision ID: j0k1l2m3n4o5
Revises: i9j0k1l2m3n4
Create Date: 2026-05-24 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.engine.reflection import Inspector

revision = 'j0k1l2m3n4o5'
down_revision = 'i9j0k1l2m3n4'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = Inspector.from_engine(conn)
    columns = [c["name"] for c in inspector.get_columns("giftcard_types")]
    if "trade_terms" not in columns:
        op.add_column(
            "giftcard_types",
            sa.Column("trade_terms", sa.Text(), nullable=True, server_default=""),
        )


def downgrade():
    conn = op.get_bind()
    inspector = Inspector.from_engine(conn)
    columns = [c["name"] for c in inspector.get_columns("giftcard_types")]
    if "trade_terms" in columns:
        op.drop_column("giftcard_types", "trade_terms")
