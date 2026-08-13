"""Hash OTP codes and add pending_email to users

Revision ID: e1f2a3b4c5d6
Revises: d1e2f3a4b5c6
Create Date: 2026-04-28 00:00:00.000000

What this migration does:
  1. otps.code — VARCHAR(6) → VARCHAR(64)
     OTP codes are now stored as HMAC-SHA256 hashes instead of
     plaintext. The hash is 64 hex characters. Any OTP rows that
     existed before this migration carry the old plaintext codes;
     they will not match the new hash format and will be treated
     as invalid. Since OTPs expire in 10 minutes this window is
     acceptable — affected users simply request a new code.

  2. users.pending_email — new nullable VARCHAR(120) column
     Holds the unverified new address during an email-change flow.
     Cleared back to NULL once the OTP is confirmed and the live
     email is updated.
"""
from alembic import op
import sqlalchemy as sa


revision = 'e1f2a3b4c5d6'
down_revision = 'd1e2f3a4b5c6'
branch_labels = None
depends_on = None


def upgrade():
    # Widen otps.code to hold a 64-character HMAC-SHA256 hex digest
    with op.batch_alter_table('otps', schema=None) as batch_op:
        batch_op.alter_column(
            'code',
            existing_type=sa.String(6),
            type_=sa.String(64),
            existing_nullable=False,
            nullable=False,
        )

    # Add pending_email to track in-progress email changes
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('pending_email', sa.String(120), nullable=True)
        )


def downgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('pending_email')

    # NOTE: downgrading truncates any stored hashes back to 6 chars,
    # which will invalidate all active OTPs. Acceptable for rollback.
    with op.batch_alter_table('otps', schema=None) as batch_op:
        batch_op.alter_column(
            'code',
            existing_type=sa.String(64),
            type_=sa.String(6),
            existing_nullable=False,
            nullable=False,
        )
