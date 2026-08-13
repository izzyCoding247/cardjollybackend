"""Add total_traded_ngn to phone_bonuses and update phone_bonus_min_trade_amount default

Revision ID: 3f8a1b2c9d4e
Revises: acdaf6c77d9b
Create Date: 2026-04-18

What this migration does:
  1. Adds total_traded_ngn column to phone_bonuses (NUMERIC 20,2, default 0.00)
     This tracks the running cumulative total of all completed trade payouts
     for each user, used to drive the signup bonus progress bar.

  2. Updates the default value of phone_bonus_min_trade_amount in platform_settings
     from 27000 to 150000 to reflect its new meaning as a cumulative trade
     volume target rather than a single-trade minimum.

  Existing users:
  - total_traded_ngn starts at 0 for all existing users. Their trade history
    is NOT backfilled. Users who had bonus_paid=True are unaffected.
  - The platform_settings default change only applies to rows where the value
    is still the old default (27000). If admin has already customised it,
    it is left as-is.
"""

from alembic import op
import sqlalchemy as sa


revision = '3f8a1b2c9d4e'
down_revision = 'acdaf6c77d9b'
branch_labels = None
depends_on = None


def upgrade():
    # Add total_traded_ngn to phone_bonuses
    op.add_column(
        'phone_bonuses',
        sa.Column(
            'total_traded_ngn',
            sa.Numeric(20, 2),
            nullable=False,
            server_default='0.00'
        )
    )

    # Update the platform_settings default for phone_bonus_min_trade_amount
    # from the old single-trade minimum (27000) to the new cumulative target
    # default (150000). Only updates rows where the value is still the old
    # default — admin-customised values are preserved.
    op.execute(
        """
        UPDATE platform_settings
        SET phone_bonus_min_trade_amount = 150000.00
        WHERE phone_bonus_min_trade_amount = 27000.00
        """
    )


def downgrade():
    op.drop_column('phone_bonuses', 'total_traded_ngn')

    # Restore the old default on downgrade
    op.execute(
        """
        UPDATE platform_settings
        SET phone_bonus_min_trade_amount = 27000.00
        WHERE phone_bonus_min_trade_amount = 150000.00
        """
    )
