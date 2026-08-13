# Phase 8 — Ranking Service
#
# Called from complete_trade() after wallet is credited.
# Never raises — ranking failure must never affect the trade.
#
# What this does on every completed trade:
#   1. Adds payout to total_traded_ngn (lifetime — always)
#   2. Increments total_trades_count
#   3. Checks if trade qualifies for cashback/bonuses
#   4. If qualifying — adds to current_month_traded
#   5. If qualifying — pays cashback instantly
#   6. Checks if lifetime total has crossed an upgrade threshold
#   7. If upgrade — sets new tier, creates notification, sends email

import uuid
from datetime import datetime

from app.extensions import db
from app.models import Ranking, Notification, User, PlatformSettings
from app.services.wallet_service import credit_ngn


def update_ranking(user_id, payout_amount, usd_equivalent=None):
    """
    Main entry point called from complete_trade().

    Arguments:
        user_id        — the user who completed the trade
        payout_amount  — float, NGN payout of the trade
        usd_equivalent — float or None, USD value of the trade
                         (amount_usd for bank/crypto, card_value × fx_rate for giftcard)
                         Passed to trade_qualifies_for_bonus so the USD
                         threshold check in platform settings is honoured.

    Never raises. All errors are caught and logged.
    """
    try:
        ranking = Ranking.query.filter_by(user_id=user_id).first()
        if not ranking:
            return

        settings = PlatformSettings.get_settings()
        payout = float(payout_amount)

        # Step 1 & 2 — Lifetime totals — always update regardless of trade size
        ranking.total_traded_ngn = float(ranking.total_traded_ngn) + payout
        ranking.total_trades_count = ranking.total_trades_count + 1
        ranking.updated_at = datetime.utcnow()

        # Step 3 — Does this trade qualify for bonuses and cashback?
        qualifies = settings.trade_qualifies_for_bonus(
            settlement_ngn=payout, usd_equivalent=usd_equivalent
        )

        if qualifies:
            # Step 4 — Add to current month traded
            current_period = datetime.utcnow().strftime("%Y-%m")
            if ranking.current_month_period != current_period:
                ranking.current_month_traded = payout
                ranking.current_month_period = current_period
            else:
                ranking.current_month_traded = (
                    float(ranking.current_month_traded) + payout
                )

            # Step 5 — Pay cashback instantly
            cashback_pct = settings.get_cashback_percentage(ranking.tier)
            if cashback_pct > 0:
                cashback_amount = round(payout * (cashback_pct / 100), 2)
                if cashback_amount > 0:
                    success, _ = credit_ngn(user_id, cashback_amount)
                    if success:
                        ranking.total_cashback_earned = (
                            float(ranking.total_cashback_earned) + cashback_amount
                        )
                        _create_notification(
                            user_id,
                            f"Cashback Credited — ₦{cashback_amount:,.2f}",
                            f"You earned ₦{cashback_amount:,.2f} cashback "
                            f"({cashback_pct}%) on your completed trade.",
                            notification_type="bonus",
                            related_url="/wallet",
                        )

        db.session.flush()

        # Step 6 & 7 — Check for tier upgrade
        _check_tier_upgrade(user_id, ranking, settings)

        db.session.commit()

    except Exception as e:
        print(f"UPDATE RANKING ERROR: {e}")
        try:
            db.session.rollback()
        except Exception:
            pass


def _check_tier_upgrade(user_id, ranking, settings):
    """
    Checks if lifetime total_traded_ngn has crossed any upgrade threshold.
    Walks from Platinum down so multi-tier jumps land at the correct tier.
    """
    current_total = float(ranking.total_traded_ngn)
    current_tier = ranking.tier

    # Find highest tier the user now qualifies for
    new_tier = "Bronze"
    for tier_name in ["Platinum", "Diamond", "Gold", "Silver"]:
        threshold = settings.get_upgrade_threshold(tier_name)
        if current_total >= threshold:
            new_tier = tier_name
            break

    # No change
    if new_tier == current_tier:
        return

    old_tier = current_tier
    ranking.previous_tier = old_tier
    ranking.tier = new_tier
    ranking.tier_upgraded_at = datetime.utcnow()
    ranking.consecutive_months_missed = 0

    db.session.flush()

    # Notify user
    _create_notification(
        user_id,
        f"🎉 You've reached {new_tier} tier!",
        f"Congratulations! You've been upgraded from {old_tier} to "
        f"{new_tier}. You now have access to higher cashback rates "
        f"and better rewards.",
        notification_type="ranking",
        related_url="/ranking",
    )

    # Send email
    try:
        user = User.query.get(user_id)
        if user:
            _send_tier_upgrade_email(user, old_tier, new_tier)
    except Exception as e:
        print(f"TIER UPGRADE EMAIL ERROR: {e}")


def _create_notification(user_id, title, message,
                         notification_type="ranking", related_url=None):
    """Creates an in-app notification. Never raises."""
    try:
        notif = Notification(
            id=str(uuid.uuid4()),
            user_id=user_id,
            title=title,
            message=message,
            notification_type=notification_type,
            related_url=related_url,
        )
        db.session.add(notif)
        db.session.flush()
    except Exception as e:
        print(f"RANKING NOTIFICATION ERROR: {e}")


def _send_tier_upgrade_email(user, old_tier, new_tier):
    """Sends tier upgrade congratulations email via shared template system. Never raises."""
    try:
        from app.utils.email_helpers import _send
        _send(
            subject=f"🎉 You've reached {new_tier} tier!",
            recipients=user.email,
            template="tier_upgrade.html",
            first_name=user.first_name or user.username,
            old_tier=old_tier,
            new_tier=new_tier,
        )
    except Exception as e:
        print(f"TIER UPGRADE EMAIL SEND ERROR: {e}")