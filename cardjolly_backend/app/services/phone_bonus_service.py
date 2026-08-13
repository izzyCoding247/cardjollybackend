# Phone Bonus Service
#
# Awards the snapshotted bonus_amount to a user when BOTH conditions are met:
#   1. They have verified their phone number
#   2. Their cumulative completed trade payouts reach or exceed trade_volume_target
#      (stored as min_qualifying_payout on PhoneBonus, snapshotted at registration)
#
# Claiming is MANUAL — the user clicks "Claim Bonus" in the UI which calls
# claim_phone_bonus().  Auto-pay has been removed.  check_phone_bonus() still
# tracks progress; check_phone_bonus_on_verify() still marks phone_verified.
# Neither function credits the wallet anymore.

import uuid
from datetime import datetime

from app.extensions import db
from app.models import PhoneBonus, Notification, Transaction, User, BonusTransaction, Wallet
from app.services.wallet_service import credit_bonus_ngn, unlock_bonus_ngn


def _try_unlock_bonus(phone_bonus):
    """
    If the user has already claimed the bonus (bonus_paid=True) and both
    criteria are now met, unlock the locked bonus balance so it can be withdrawn,
    create the BonusTransaction record (so it appears in transaction history only
    at this point), and notify the user.
    Called after every trade completion and after phone verification.
    Never raises.
    """
    try:
        if not phone_bonus.bonus_paid:
            return
        criteria_met = (
            phone_bonus.phone_verified and
            float(phone_bonus.total_traded_ngn) >= float(phone_bonus.min_qualifying_payout)
        )
        if not criteria_met:
            return
        # Guard: only proceed if the bonus is still locked — prevents duplicate
        # BonusTransaction records if this function fires more than once.
        wallet = Wallet.query.filter_by(user_id=phone_bonus.user_id).first()
        if not wallet or float(wallet.bonus_ngn_balance or 0) <= 0:
            return

        unlock_bonus_ngn(phone_bonus.user_id)

        bonus_amount = float(phone_bonus.bonus_amount)
        db.session.add(BonusTransaction(
            id=str(uuid.uuid4()),
            user_id=phone_bonus.user_id,
            bonus_type="signup_bonus",
            amount=bonus_amount,
            description="Signup bonus unlocked — phone verified and trade volume goal reached",
        ))
        db.session.add(Notification(
            id=str(uuid.uuid4()),
            user_id=phone_bonus.user_id,
            title="Bonus Unlocked!",
            message=(
                f"Your ₦{bonus_amount:,.2f} signup bonus is now fully unlocked "
                f"and available for withdrawal."
            ),
            notification_type="bonus",
            related_url="/wallet",
        ))
        db.session.commit()

        # Pay the referrer now that the referred user has genuinely earned the bonus.
        try:
            from app.services.referral_service import process_referral_reward_on_bonus
            process_referral_reward_on_bonus(phone_bonus.user_id)
        except Exception as e:
            print(f"REFERRAL ON BONUS ERROR: {e}")
    except Exception as e:
        print(f"TRY UNLOCK BONUS ERROR: {e}")


def check_phone_bonus(user_id, transaction_id):
    """
    Called after every completed trade.
    Updates the running total and, if the user has already claimed the bonus,
    checks whether the criteria are now met and unlocks the bonus balance.

    Never raises — bonus failure must never affect the trade itself.
    """
    try:
        phone_bonus = PhoneBonus.query.filter_by(user_id=user_id).first()

        if not phone_bonus:
            return

        tx = Transaction.query.get(transaction_id)
        if not tx:
            return

        payout = float(tx.payout_amount or 0)
        if payout <= 0:
            return

        phone_bonus.total_traded_ngn = float(phone_bonus.total_traded_ngn) + payout
        db.session.flush()
        db.session.commit()
        _try_unlock_bonus(phone_bonus)

    except Exception as e:
        print(f"CHECK PHONE BONUS ERROR: {e}")
        try:
            db.session.rollback()
        except Exception:
            pass


def check_phone_bonus_on_verify(user_id):
    """
    Called from the phone verification route after a user verifies their phone.
    Updates phone_verified on the PhoneBonus record and, if the user has already
    claimed the bonus, checks whether the criteria are now met and unlocks the
    bonus balance.

    Always returns (False, 0) — kept for backwards compatibility.
    """
    try:
        phone_bonus = PhoneBonus.query.filter_by(user_id=user_id).first()
        if phone_bonus:
            phone_bonus.phone_verified = True
            db.session.flush()
            db.session.commit()
            _try_unlock_bonus(phone_bonus)
    except Exception as e:
        print(f"CHECK PHONE BONUS ON VERIFY ERROR: {e}")
        try:
            db.session.rollback()
        except Exception:
            pass
    return False, 0


def claim_phone_bonus(user_id):
    """
    Called when the user explicitly clicks "Claim Bonus".

    The bonus is credited immediately to the user's wallet balance so they
    can see it, but it is locked (bonus_ngn_balance) and cannot be withdrawn
    until both criteria are met:
      - Phone number verified
      - Cumulative trade volume reaches the target

    Once those criteria are met (detected in check_phone_bonus /
    check_phone_bonus_on_verify), the lock is lifted automatically.

    Returns:
        (success: bool, message: str, bonus_amount: float)

    Checks:
      1. PhoneBonus record exists
      2. Not already claimed
      3. Bonus window has not expired
    """
    try:
        phone_bonus = PhoneBonus.query.filter_by(user_id=user_id).first()

        if not phone_bonus:
            return False, "Bonus record not found.", 0

        if phone_bonus.bonus_paid:
            return False, "Your bonus has already been credited to your wallet.", 0

        if phone_bonus.is_expired():
            return False, "Your bonus window has expired and can no longer be claimed.", 0

        bonus_amount = float(phone_bonus.bonus_amount)
        user = User.query.get(user_id)

        # Mark paid and flush BEFORE crediting wallet to prevent double-payment
        phone_bonus.bonus_paid = True
        phone_bonus.paid_at = datetime.utcnow()
        db.session.flush()

        success, err = credit_bonus_ngn(user_id, bonus_amount)
        if not success:
            print(f"CLAIM PHONE BONUS WALLET CREDIT FAILED: {err}")
            return False, "Failed to credit your wallet. Please try again.", 0

        notif = Notification(
            id=str(uuid.uuid4()),
            user_id=user_id,
            title="Signup Bonus Credited!",
            message=(
                f"₦{bonus_amount:,.2f} signup bonus has been added to your wallet. "
                f"Verify your phone and reach the trade volume target to unlock it for withdrawal."
            ),
            notification_type="bonus",
            related_url="/wallet",
        )
        db.session.add(notif)
        db.session.commit()

        # If both criteria were already met before claiming, unlock immediately.
        # The referral reward is triggered inside _try_unlock_bonus, not here,
        # so the referrer is only paid when the criteria are genuinely met.
        _try_unlock_bonus(phone_bonus)

        try:
            if user:
                _send_phone_bonus_email(user, bonus_amount)
        except Exception as e:
            print(f"PHONE BONUS EMAIL ERROR: {e}")

        return True, f"₦{bonus_amount:,.0f} signup bonus has been added to your wallet!", bonus_amount

    except Exception as e:
        print(f"CLAIM PHONE BONUS ERROR: {e}")
        try:
            db.session.rollback()
        except Exception:
            pass
        return False, "An unexpected error occurred. Please try again.", 0


def _send_phone_bonus_email(user, bonus_amount):
    """Sends a signup bonus credited email. Never raises."""
    try:
        from app.utils.email_helpers import _send
        _send(
            subject="Your ₦{:,.0f} signup bonus has been credited!".format(bonus_amount),
            recipients=user.email,
            template="phone_bonus.html",
            first_name=user.first_name or user.username,
            bonus_amount=f"{bonus_amount:,.2f}",
        )
    except Exception as e:
        print(f"PHONE BONUS EMAIL SEND ERROR: {e}")
