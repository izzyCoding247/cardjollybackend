import uuid
from datetime import datetime

from app.extensions import db
from app.models import (
    Withdrawal,
    BankAccount,
    AdminCryptoWallet,
    Notification,
    PlatformSettings,
    User,
    Wallet,
    Ranking,
)
from app.services.wallet_service import lock_ngn
from app.utils.email_helpers import (
    send_withdrawal_requested_email,
    send_withdrawal_completed_email,
    send_withdrawal_rejected_email,
    send_admin_new_withdrawal_email,
)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _create_notification(user_id, title, message,
                         notification_type="withdrawal", related_url=None):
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
        print(f"NOTIFICATION CREATE ERROR: {e}")


def _notify_admins(title, message, related_url=None):
    """Creates a notification for every admin and sub_admin."""
    try:
        admins = User.query.filter(
            User.role.in_(["admin", "sub_admin"]),
            User.is_banned == False
        ).all()
        for admin in admins:
            _create_notification(
                admin.id, title, message,
                notification_type="withdrawal",
                related_url=related_url
            )
    except Exception as e:
        print(f"ADMIN NOTIFY ERROR: {e}")


def _validate_withdrawal_amount(user_id, amount_ngn):
    """
    Validates amount against:
      - Must be > 0
      - User must have sufficient available balance
      - Must meet tier-based minimum withdrawal amount
      - Must not exceed platform maximum withdrawal amount

    Returns (valid, error_message)
    """
    if not amount_ngn or float(amount_ngn) <= 0:
        return False, "Withdrawal amount must be greater than zero"

    wallet = Wallet.query.filter_by(user_id=user_id).first()
    if not wallet:
        return False, "Wallet not found"

    # Subtract locked bonus — that portion cannot be withdrawn until
    # the bonus criteria (phone verified + trade volume) are met.
    available = max(0.0, float(wallet.ngn_balance) - float(wallet.bonus_ngn_balance or 0))
    if float(amount_ngn) > available:
        return False, (
            f"Insufficient balance. "
            f"Available: ₦{available:,.2f}"
        )

    settings = PlatformSettings.get_settings()

    # Tier-based minimum
    ranking = Ranking.query.filter_by(user_id=user_id).first()
    tier = ranking.tier if ranking else "Bronze"
    min_amount = settings.get_min_withdrawal(tier)
    if float(amount_ngn) < min_amount:
        return False, (
            f"Minimum withdrawal for {tier} tier is "
            f"₦{min_amount:,.2f}"
        )

    # Platform maximum
    max_amount = float(settings.max_withdrawal_amount)
    if max_amount > 0 and float(amount_ngn) > max_amount:
        return False, (
            f"Maximum withdrawal amount is ₦{max_amount:,.2f}. "
            f"Please split into multiple requests."
        )

    return True, None


# ── Bank Withdrawal ────────────────────────────────────────────────────────────

def submit_bank_withdrawal(user_id, amount_ngn, bank_account_id=None):
    """
    Submits a bank withdrawal request.

    Validates:
      - Amount is valid and within limits
      - User has an approved bank account (specific or default)

    bank_account_id is optional. If provided, uses that account.
    If not provided, falls back to the default approved account.

    Locks the NGN amount immediately so it cannot be spent again.

    Returns (withdrawal, error_message)
    """
    # Validate amount
    valid, err = _validate_withdrawal_amount(user_id, amount_ngn)
    if not valid:
        return None, err

    # Use specific account if provided
    if bank_account_id:
        account = BankAccount.query.filter_by(
            id=bank_account_id,
            user_id=user_id,
            account_type="bank",
            is_approved=True,
        ).first()
        if not account:
            return None, (
                "Selected bank account not found or not approved."
            )
    else:
        # Fall back to default approved bank account
        account = BankAccount.query.filter_by(
            user_id=user_id,
            account_type="bank",
            is_default=True,
            is_approved=True,
        ).first()

        if not account:
            account = BankAccount.query.filter_by(
                user_id=user_id,
                account_type="bank",
                is_approved=True,
            ).first()

        if not account:
            return None, (
                "No approved bank account found. "
                "Please add and verify a bank account before withdrawing."
            )

    try:
        withdrawal_id = str(uuid.uuid4())

        withdrawal = Withdrawal(
            id=withdrawal_id,
            user_id=user_id,
            withdrawal_type="bank",
            amount=float(amount_ngn),
            bank_account_id=account.id,
            status="pending",
        )
        db.session.add(withdrawal)
        db.session.flush()

        # Lock the amount — moves from ngn_balance to locked_ngn_balance
        success, lock_err = lock_ngn(user_id, float(amount_ngn))
        if not success:
            db.session.rollback()
            return None, f"Could not lock funds: {lock_err}"

        _create_notification(
            user_id,
            "Withdrawal Requested",
            f"Your bank withdrawal of ₦{float(amount_ngn):,.2f} has been "
            f"submitted and is awaiting admin approval.",
            related_url=f"/wallet"
        )

        _notify_admins(
            "New Bank Withdrawal Request",
            f"A bank withdrawal of ₦{float(amount_ngn):,.2f} has been "
            f"requested. Account: {account.account_name} — "
            f"{account.account_number}.",
            related_url=f"/admin/withdrawals/{withdrawal_id}"
        )

        db.session.commit()
        withdrawal = Withdrawal.query.get(withdrawal_id)

        try:
            from app.services.sse_service import publish_to_user, broadcast_admin
            publish_to_user(str(user_id), "notification_created", {})
            broadcast_admin("new_withdrawal", {})
        except Exception:
            pass

        # Send emails — user confirmation and admin alert
        user = User.query.get(user_id)
        if user:
            send_withdrawal_requested_email(user, withdrawal)
            send_admin_new_withdrawal_email(user, withdrawal)

        return withdrawal, None

    except Exception as e:
        db.session.rollback()
        print(f"SUBMIT BANK WITHDRAWAL ERROR: {e}")
        return None, "An error occurred while submitting your withdrawal"


# ── Crypto Withdrawal ──────────────────────────────────────────────────────────

def submit_crypto_withdrawal(user_id, amount_ngn, crypto_wallet_id,
                             destination_wallet):
    """
    Submits a crypto withdrawal request using AdminCryptoWallet.

    Validates:
      - Amount is valid and within limits
      - AdminCryptoWallet exists, is active, and has withdrawal enabled
      - After-gas USD amount meets the wallet's min_withdrawal_usd
      - Destination wallet address is provided
      - Breakdown results in a positive crypto amount after gas fee

    Calculates the full breakdown at submission time and stores it
    as a snapshot — rate changes after submission do not affect this.

    Returns (withdrawal, error_message)
    """
    # Validate amount
    valid, err = _validate_withdrawal_amount(user_id, amount_ngn)
    if not valid:
        return None, err

    # Validate crypto wallet
    crypto_wallet = AdminCryptoWallet.query.get(crypto_wallet_id)
    if not crypto_wallet:
        return None, "Crypto not found"
    if not crypto_wallet.is_active:
        return None, "This crypto is not currently available"
    if not crypto_wallet.withdrawal_enabled:
        return None, (
            f"Crypto withdrawal is not currently enabled for "
            f"{crypto_wallet.symbol}. Please use bank withdrawal."
        )

    if not destination_wallet or not destination_wallet.strip():
        return None, "Destination wallet address is required"

    # Get platform defaults
    settings = PlatformSettings.get_settings()
    platform_gas = float(settings.crypto_withdrawal_gas_fee_usd)
    platform_markup = float(settings.crypto_withdrawal_markup_percentage)
    platform_margin = float(settings.default_margin_percentage)

    # Resolve withdrawal rate
    if crypto_wallet.withdrawal_rate_ngn_per_usd is not None:
        withdrawal_rate = float(crypto_wallet.withdrawal_rate_ngn_per_usd)
    else:
        # Use buying rate with platform markup applied
        wallet_rate = crypto_wallet.rates.first()
        if not wallet_rate:
            return None, (
                f"No rate configured for {crypto_wallet.symbol}. "
                f"Please contact support."
            )
        buying_rate = wallet_rate.calculate_user_rate(platform_margin)
        withdrawal_rate = round(buying_rate * (1 - platform_markup / 100), 2)

    if withdrawal_rate <= 0:
        return None, "Withdrawal rate is not configured. Please contact support."

    # Resolve gas fee
    gas_fee = (
        float(crypto_wallet.withdrawal_gas_fee_usd)
        if crypto_wallet.withdrawal_gas_fee_usd is not None
        else platform_gas
    )

    # Calculate breakdown
    ngn = float(amount_ngn)
    usd_before_gas = ngn / withdrawal_rate
    usd_after_gas = usd_before_gas - gas_fee

    if usd_after_gas <= 0:
        return None, (
            "The gas fee exceeds the withdrawal amount. "
            "Please withdraw a larger amount."
        )

    # Check minimum withdrawal in USD
    if crypto_wallet.min_withdrawal_usd is not None:
        min_usd = float(crypto_wallet.min_withdrawal_usd)
        if usd_after_gas < min_usd:
            return None, (
                f"Minimum withdrawal for {crypto_wallet.symbol} is "
                f"${min_usd:.2f} after fees. "
                f"Your amount after fees is ${usd_after_gas:.2f}. "
                f"Please increase your withdrawal amount."
            )

    # Crypto amount to send (for non-stablecoins priced per unit in NGN)
    # For USDT/stablecoins the rate IS NGN/$ so crypto_amount = usd_after_gas
    # For BTC where rate is NGN per BTC, crypto_amount = ngn / rate_per_btc
    # We store usd_after_gas as the crypto amount since withdrawal rate is NGN/$
    crypto_amount = round(usd_after_gas, 8)

    try:
        withdrawal_id = str(uuid.uuid4())

        withdrawal = Withdrawal(
            id=withdrawal_id,
            user_id=user_id,
            withdrawal_type="crypto",
            amount=ngn,
            destination_wallet_address=destination_wallet.strip(),
            # Snapshot all rate fields at submission time
            withdrawal_base_rate_at_time=withdrawal_rate,
            markup_percentage_at_time=platform_markup,
            crypto_rate_at_time=withdrawal_rate,
            gas_fee_usd_at_time=gas_fee,
            crypto_amount_to_send=crypto_amount,
            crypto_symbol_at_time=crypto_wallet.symbol,
            status="pending",
        )
        db.session.add(withdrawal)
        db.session.flush()

        # Lock the NGN amount
        success, lock_err = lock_ngn(user_id, ngn)
        if not success:
            db.session.rollback()
            return None, f"Could not lock funds: {lock_err}"

        _create_notification(
            user_id,
            "Withdrawal Requested",
            f"Your {crypto_wallet.symbol} withdrawal of "
            f"₦{ngn:,.2f} has been submitted. "
            f"You will receive ${crypto_amount:.4f} "
            f"{crypto_wallet.symbol} after fees.",
            related_url="/wallet"
        )

        _notify_admins(
            "New Crypto Withdrawal Request",
            f"A crypto withdrawal of ₦{ngn:,.2f} requested. "
            f"Send ${crypto_amount:.4f} {crypto_wallet.symbol} "
            f"to {destination_wallet.strip()[:20]}…",
            related_url=f"/admin/withdrawals/{withdrawal_id}"
        )

        db.session.commit()
        withdrawal = Withdrawal.query.get(withdrawal_id)

        try:
            from app.services.sse_service import publish_to_user, broadcast_admin
            publish_to_user(str(user_id), "notification_created", {})
            broadcast_admin("new_withdrawal", {})
        except Exception:
            pass

        # Send emails — user confirmation and admin alert
        user = User.query.get(user_id)
        if user:
            send_withdrawal_requested_email(user, withdrawal)
            send_admin_new_withdrawal_email(user, withdrawal)

        return withdrawal, None

    except Exception as e:
        db.session.rollback()
        print(f"SUBMIT CRYPTO WITHDRAWAL ERROR: {e}")
        return None, "An error occurred while submitting your withdrawal"


# ── Admin Actions ──────────────────────────────────────────────────────────────

def approve_withdrawal(withdrawal_id, admin_notes=None):
    """
    Admin approves a withdrawal.
    Status: pending → completed

    For bank withdrawals:
      Debits NGN from locked balance and adds to total_withdrawn.
      Admin is expected to have already sent the bank transfer.

    For crypto withdrawals:
      Same — admin is expected to have already sent the crypto.

    Returns (withdrawal, error_message)
    """
    from app.services.wallet_service import debit_locked_ngn

    withdrawal = Withdrawal.query.get(withdrawal_id)
    if not withdrawal:
        return None, "Withdrawal not found"
    if withdrawal.status != "pending":
        return None, f"Cannot approve a withdrawal with status '{withdrawal.status}'"

    try:
        withdrawal.status = "completed"
        withdrawal.completed_at = datetime.utcnow()
        if admin_notes:
            withdrawal.admin_notes = admin_notes

        db.session.flush()

        # Debit from locked balance — funds were moved there on submission
        success, err = debit_locked_ngn(withdrawal.user_id, float(withdrawal.amount))
        if not success:
            db.session.rollback()
            return None, f"Wallet debit failed: {err}"

        _create_notification(
            withdrawal.user_id,
            "Withdrawal Completed",
            f"Your withdrawal of ₦{float(withdrawal.amount):,.2f} has been "
            f"approved and processed successfully.",
            related_url=f"/wallet"
        )

        db.session.commit()
        withdrawal = Withdrawal.query.get(withdrawal_id)

        try:
            from app.services.sse_service import publish_to_user
            _uid = str(withdrawal.user_id)
            publish_to_user(_uid, "withdrawal_updated", {
                "id": str(withdrawal.id), "status": "completed",
            })
            publish_to_user(_uid, "balance_updated", {})
            publish_to_user(_uid, "notification_created", {})
        except Exception:
            pass

        # Send email
        user = User.query.get(withdrawal.user_id)
        if user:
            send_withdrawal_completed_email(user, withdrawal)

        return withdrawal, None

    except Exception as e:
        db.session.rollback()
        print(f"APPROVE WITHDRAWAL ERROR: {e}")
        return None, "An error occurred while approving the withdrawal"


def reject_withdrawal(withdrawal_id, rejection_reason, admin_notes=None):
    """
    Admin rejects a withdrawal.
    Status: pending → rejected

    Returns the locked NGN back to the user's available balance.

    Returns (withdrawal, error_message)
    """
    from app.services.wallet_service import unlock_ngn

    if not rejection_reason or not rejection_reason.strip():
        return None, "Rejection reason is required"

    withdrawal = Withdrawal.query.get(withdrawal_id)
    if not withdrawal:
        return None, "Withdrawal not found"
    if withdrawal.status != "pending":
        return None, f"Cannot reject a withdrawal with status '{withdrawal.status}'"

    try:
        withdrawal.status = "rejected"
        withdrawal.rejection_reason = rejection_reason.strip()
        if admin_notes:
            withdrawal.admin_notes = admin_notes

        db.session.flush()

        # Unlock the NGN — returns it to available balance
        success, err = unlock_ngn(withdrawal.user_id, float(withdrawal.amount))
        if not success:
            db.session.rollback()
            return None, f"Wallet unlock failed: {err}"

        _create_notification(
            withdrawal.user_id,
            "Withdrawal Rejected",
            f"Your withdrawal of ₦{float(withdrawal.amount):,.2f} was rejected. "
            f"Reason: {rejection_reason.strip()}. "
            f"Your funds have been returned to your wallet.",
            related_url=f"/wallet"
        )

        db.session.commit()
        withdrawal = Withdrawal.query.get(withdrawal_id)

        try:
            from app.services.sse_service import publish_to_user
            _uid = str(withdrawal.user_id)
            publish_to_user(_uid, "withdrawal_updated", {
                "id": str(withdrawal.id), "status": "rejected",
            })
            publish_to_user(_uid, "balance_updated", {})
            publish_to_user(_uid, "notification_created", {})
        except Exception:
            pass

        # Send email
        user = User.query.get(withdrawal.user_id)
        if user:
            send_withdrawal_rejected_email(user, withdrawal)

        return withdrawal, None

    except Exception as e:
        db.session.rollback()
        print(f"REJECT WITHDRAWAL ERROR: {e}")
        return None, "An error occurred while rejecting the withdrawal"