# Referral Service
#
# Two independent rewards — neither blocks the other:
#
#   Reward 1 — One-time fixed bonus (referral_first_trade_bonus, e.g. ₦500):
#     Paid to the referrer exactly once, triggered when the referred user
#     hits 100% on their phone bonus progress bar (phone verified + cumulative
#     trade volume reaches the admin-set target).
#     Called from phone_bonus_service.py — NOT from the trade hook.
#     has_traded guards against paying this twice.
#
#   Reward 2 — Ongoing percentage (referral_subsequent_trade_percentage, e.g. 0.20%):
#     Paid to the referrer on every qualifying trade the referred user makes,
#     starting from their very first trade — no phone verification or phone
#     bonus claim required. Only gate is the admin minimum qualifying trade amount.
#     Called from trade_service.py on every completed trade.

import uuid

from app.extensions import db
from app.models import Referral, Notification, User, PlatformSettings, BonusTransaction, Transaction
from app.services.wallet_service import credit_ngn


def process_referral_reward_on_bonus(referred_user_id):
    """
    Called from phone_bonus_service when the referred user hits 100%
    (phone verified + trade volume target met).

    Always sets has_traded = True so active-referral counts are accurate
    for all referrer roles.

    Only pays the one-time fixed cash bonus if the referrer is an ambassador.
    Regular users earn the ongoing % per trade via process_referral_reward
    and receive no fixed bonus here.

    Never raises.
    """
    try:
        referral = Referral.query.filter_by(referred_id=referred_user_id).first()
        if not referral:
            return

        referrer = User.query.get(referral.referrer_id)
        if not referrer or referrer.is_banned:
            return

        # Track whether this is the first time we're processing this event.
        # has_traded also serves as the double-payment guard for ambassadors.
        first_time = not referral.has_traded

        if first_time:
            referral.has_traded = True
            db.session.flush()

        # Fixed cash bonus is ambassador-only.
        if referrer.role != "ambassador":
            if first_time:
                db.session.commit()
            return

        # Fixed bonus already paid to this ambassador — nothing left to do.
        if not first_time:
            return

        settings = PlatformSettings.get_settings()
        reward_amount = float(settings.referral_first_trade_bonus)

        if reward_amount <= 0:
            db.session.commit()
            return

        referral.total_earned = float(referral.total_earned) + reward_amount
        db.session.flush()

        success, err = credit_ngn(referral.referrer_id, reward_amount)
        if not success:
            print(f"REFERRAL FIXED BONUS WALLET CREDIT FAILED: {err}")
            return

        referred_user = User.query.get(referred_user_id)
        referred_name = referred_user.username if referred_user else "Your referral"

        db.session.add(BonusTransaction(
            id=str(uuid.uuid4()),
            user_id=referral.referrer_id,
            bonus_type="referral_bonus",
            amount=reward_amount,
            description=f"Referral bonus — {referred_name} reached their trade volume goal",
            related_user_id=referred_user_id,
        ))

        _create_notification(
            referral.referrer_id,
            "Referral Bonus Earned!",
            f"{referred_name} completed their trade volume goal and you earned "
            f"₦{reward_amount:,.2f}. Thanks for sharing your referral code!",
            related_url="/referrals",
        )

        db.session.commit()

        try:
            from app.utils.email_helpers import send_referral_earned_email
            send_referral_earned_email(
                referrer=referrer,
                referred_username=referred_name,
                bonus_amount=reward_amount,
                referral_code=referrer.referral_code,
            )
        except Exception as e:
            print(f"REFERRAL EMAIL ERROR: {e}")

    except Exception as e:
        print(f"PROCESS REFERRAL REWARD ON BONUS ERROR: {e}")
        try:
            db.session.rollback()
        except Exception:
            pass


def process_referral_reward(user_id, payout_amount, usd_equivalent=None,
                            transaction_id=None):
    """
    Called from trade_service on every completed trade for both regular users
    and ambassadors. Pays the referrer the ongoing % of this trade's payout
    with no role restriction and no has_traded gate — every referrer earns
    the commission from trade 1 onwards.

    transaction_id — when provided, the referral cost is written back onto
    that transaction row so profit analytics stay accurate per trade.

    Never raises.
    """
    try:
        settings = PlatformSettings.get_settings()
        payout = float(payout_amount)

        qualifies = settings.trade_qualifies_for_bonus(
            settlement_ngn=payout, usd_equivalent=usd_equivalent
        )
        if not qualifies:
            return

        referral = Referral.query.filter_by(referred_id=user_id).first()
        if not referral:
            return

        referrer = User.query.get(referral.referrer_id)
        if not referrer or referrer.is_banned:
            return

        pct = float(settings.referral_subsequent_trade_percentage)
        reward_amount = round(payout * (pct / 100), 2)

        if reward_amount <= 0:
            return

        # Update total_earned and flush BEFORE crediting wallet
        referral.total_earned = float(referral.total_earned) + reward_amount
        db.session.flush()

        success, err = credit_ngn(referral.referrer_id, reward_amount)
        if not success:
            print(f"REFERRAL % WALLET CREDIT FAILED: {err}")
            return

        referred_user = User.query.get(user_id)
        referred_name = referred_user.username if referred_user else "Your referral"

        db.session.add(BonusTransaction(
            id=str(uuid.uuid4()),
            user_id=referral.referrer_id,
            bonus_type="referral_bonus",
            amount=reward_amount,
            description=f"Referral bonus ({pct}%) — {referred_name}'s trade",
            related_user_id=user_id,
        ))

        # Write referral cost back to the originating transaction so
        # per-trade net profit figures are accurate in analytics.
        if transaction_id:
            tx = Transaction.query.get(transaction_id)
            if tx:
                tx.referral_bonus_ngn = round(
                    float(tx.referral_bonus_ngn or 0) + reward_amount, 2
                )
                db.session.flush()

        _create_notification(
            referral.referrer_id,
            "Referral Bonus Earned!",
            f"{referred_name} just completed a trade and you earned "
            f"₦{reward_amount:,.2f} ({pct}%). Keep sharing your referral code!",
            related_url="/referrals",
        )

        db.session.commit()

        try:
            from app.utils.email_helpers import send_referral_earned_email
            send_referral_earned_email(
                referrer=referrer,
                referred_username=referred_name,
                bonus_amount=reward_amount,
                referral_code=referrer.referral_code,
            )
        except Exception as e:
            print(f"REFERRAL EMAIL ERROR: {e}")

    except Exception as e:
        print(f"PROCESS REFERRAL REWARD ERROR: {e}")
        try:
            db.session.rollback()
        except Exception:
            pass


def _create_notification(user_id, title, message, related_url=None):
    """Creates an in-app notification. Never raises."""
    try:
        notif = Notification(
            id=str(uuid.uuid4()),
            user_id=user_id,
            title=title,
            message=message,
            notification_type="referral",
            related_url=related_url,
        )
        db.session.add(notif)
        db.session.flush()
    except Exception as e:
        print(f"REFERRAL NOTIFICATION ERROR: {e}")
