"""OTP composite index and token_blocklist table

Revision ID: f2e3d4c5b6a7
Revises: e1f2a3b4c5d6
Create Date: 2026-04-28 00:00:00.000000

What this migration does:

  1. otps — composite index on (user_id, purpose, is_used)
     Every OTP lookup filters by exactly these three columns.
     Without the index SQLite/Postgres scans the full otps table
     on every verification attempt. The index makes it a fast
     seek on the user_id prefix, which covers the most selective
     filter first.

  2. token_blocklist — new table
     Stores JTIs of explicitly logged-out tokens. Used for
     single-device logout: when a user logs out from one device,
     the access and refresh token JTIs are added here. The JWT
     blocklist checker in jwt_callbacks.py rejects any token
     whose JTI appears in this table.

     Rows can be deleted once expires_at < utcnow() — the token
     would be rejected by expiry anyway at that point.
"""
from alembic import op
import sqlalchemy as sa


revision = 'f2e3d4c5b6a7'
down_revision = 'e1f2a3b4c5d6'
branch_labels = None
depends_on = None


def upgrade():
    # Composite index on the three columns always used together in OTP lookups
    op.create_index(
        "ix_otps_user_purpose_used",
        "otps",
        ["user_id", "purpose", "is_used"],
    )

    # Token blocklist for single-device logout
    op.create_table(
        "token_blocklist",
        sa.Column("jti", sa.String(36), primary_key=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def downgrade():
    op.drop_table("token_blocklist")
    op.drop_index("ix_otps_user_purpose_used", table_name="otps")
