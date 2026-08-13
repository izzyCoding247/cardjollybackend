import uuid
from datetime import datetime, timedelta

from sqlalchemy import event, text

from .user import User


def _uuid():
    return str(uuid.uuid4())


@event.listens_for(User, "after_insert")
def auto_create_user_dependencies(mapper, connection, target):
    """
    Fires automatically immediately after every new User row is inserted.

    Creates three rows:
      - Wallet      — zero balances, ready for credits
      - Ranking     — Bronze tier, all counters at zero
      - PhoneBonus  — both conditions unmet, values snapshotted from
                      PlatformSettings at registration time

    Why connection.execute() and not db.session.add()?
    The SQLAlchemy session is mid-transaction at this point.
    Using db.session here causes conflicts. The raw connection
    is the correct safe approach inside after_insert events.

    Why snapshot phone bonus values instead of reading them live later?
    PlatformSettings can change after this user signed up. The snapshot
    locks in the rules that applied at registration time so admin changes
    don't retroactively affect users already in progress.
    """

    user_id = target.id
    now = datetime.utcnow()

    # ------------------------------------------------------------------
    # 1. WALLET
    # Exact columns from wallets table (no created_at in that model):
    #   id, user_id, ngn_balance, btc_balance, locked_ngn_balance,
    #   total_earned, total_withdrawn, updated_at
    # ------------------------------------------------------------------
    connection.execute(
        text("""
            INSERT INTO wallets (
                id,
                user_id,
                ngn_balance,
                btc_balance,
                locked_ngn_balance,
                total_earned,
                total_withdrawn,
                updated_at
            ) VALUES (
                :id,
                :user_id,
                0.00,
                0.00000000,
                0.00,
                0.00,
                0.00,
                :now
            )
        """),
        {
            "id": _uuid(),
            "user_id": user_id,
            "now": now,
        }
    )

    # ------------------------------------------------------------------
    # 2. RANKING
    # Exact columns from rankings table (no created_at in that model):
    #   id, user_id, tier, total_traded_ngn, total_trades_count,
    #   total_cashback_earned, total_monthly_bonuses_earned,
    #   current_month_traded, current_month_period,
    #   consecutive_months_missed, tier_upgraded_at, previous_tier,
    #   updated_at
    #
    # tier starts at Bronze.
    # current_month_period is NULL — set when they make their first trade.
    # tier_upgraded_at is NULL — they haven't upgraded from Bronze yet.
    # previous_tier is NULL — no previous tier for a new user.
    # ------------------------------------------------------------------
    connection.execute(
        text("""
            INSERT INTO rankings (
                id,
                user_id,
                tier,
                total_traded_ngn,
                total_trades_count,
                total_cashback_earned,
                total_monthly_bonuses_earned,
                current_month_traded,
                current_month_period,
                consecutive_months_missed,
                tier_upgraded_at,
                previous_tier,
                updated_at
            ) VALUES (
                :id,
                :user_id,
                'Bronze',
                0.00,
                0,
                0.00,
                0.00,
                0.00,
                NULL,
                0,
                NULL,
                NULL,
                :now
            )
        """),
        {
            "id": _uuid(),
            "user_id": user_id,
            "now": now,
        }
    )

    # ------------------------------------------------------------------
    # 3. PHONE BONUS
    # Exact columns from phone_bonuses table (no updated_at in that model):
    #   id, user_id, phone_verified, first_trade_completed,
    #   qualifying_transaction_id, min_qualifying_payout,
    #   bonus_paid, paid_at, bonus_amount, created_at
    #
    # We read phone_bonus_amount and phone_bonus_min_trade_amount
    # from platform_settings RIGHT NOW and snapshot them into this row.
    # This means changing PlatformSettings later doesn't affect users
    # who registered before the change.
    #
    # If no platform_settings row exists yet (first boot before seed),
    # we fall back to the model defaults: ₦3,000 and ₦27,000.
    # ------------------------------------------------------------------
    settings_row = connection.execute(
        text("""
            SELECT phone_bonus_amount, phone_bonus_min_trade_amount, bonus_expiry_days
            FROM platform_settings
            LIMIT 1
        """)
    ).fetchone()

    if settings_row:
        bonus_amount = settings_row[0]
        trade_volume_target = settings_row[1]
        expiry_days = int(settings_row[2]) if settings_row[2] is not None else 30
    else:
        bonus_amount = 3000.00
        trade_volume_target = 150000.00
        expiry_days = 30

    # Snapshot the expiry deadline. NULL means no expiry.
    expires_at = (now + timedelta(days=expiry_days)) if expiry_days > 0 else None

    connection.execute(
        text("""
            INSERT INTO phone_bonuses (
                id,
                user_id,
                phone_verified,
                first_trade_completed,
                qualifying_transaction_id,
                min_qualifying_payout,
                total_traded_ngn,
                bonus_paid,
                paid_at,
                bonus_amount,
                expires_at,
                created_at
            ) VALUES (
                :id,
                :user_id,
                :phone_verified,
                :first_trade_completed,
                NULL,
                :trade_volume_target,
                :total_traded_ngn,
                :bonus_paid,
                NULL,
                :bonus_amount,
                :expires_at,
                :now
            )
        """),
        {
            "id": _uuid(),
            "user_id": user_id,
            "phone_verified": False,
            "first_trade_completed": False,
            "trade_volume_target": trade_volume_target,
            "total_traded_ngn": 0.00,
            "bonus_paid": False,
            "bonus_amount": bonus_amount,
            "expires_at": expires_at,
            "now": now,
        }
    )