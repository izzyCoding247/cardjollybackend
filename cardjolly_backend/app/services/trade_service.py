import uuid
from datetime import datetime

from app.extensions import db
from app.models import (
    Transaction,
    TransactionImage,
    Notification,
    GiftcardRate,
    BankCategory,
    BankCategoryAccount,
    BankCategoryRate,
    AdminCryptoWallet,
    AdminCryptoWalletRate,
    PlatformSettings,
    User,
)
from app.services.cloudinary_service import (
    validate_image_file,
    upload_transaction_image,
)
from app.services.wallet_service import credit_ngn
from app.utils.email_helpers import (
    send_trade_received_email,
    send_trade_approved_email,
    send_trade_rejected_email,
    send_trade_completed_email,
    send_admin_new_trade_email,
)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _create_notification(user_id, title, message,
                         notification_type="trade", related_url=None):
    """
    Creates an in-app notification for a user.
    Never raises — notification failure should never crash a trade.
    """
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
    """
    Creates a notification for every admin and sub_admin user.
    Called when a new trade is submitted.
    """
    try:
        admins = User.query.filter(
            User.role.in_(["admin", "sub_admin"]),
            User.is_banned == False
        ).all()
        for admin in admins:
            _create_notification(
                admin.id, title, message,
                notification_type="trade",
                related_url=related_url
            )
    except Exception as e:
        print(f"ADMIN NOTIFY ERROR: {e}")


def _get_platform_margin():
    settings = PlatformSettings.get_settings()
    return float(settings.default_margin_percentage)


# ── Submit trade ───────────────────────────────────────────────────────────────

def submit_giftcard_trade(user_id, data, files):
    """
    Submits a gift card trade.

    data must contain:
      giftcard_rate_id  — the rate row ID
      card_value        — face value of the card (numeric)
      card_code         — optional

    files must contain:
      card_image        — required, the card photo
      receipt           — optional, proof of ownership

    Returns (transaction, error_message)
    """
    # Validate rate exists and is active
    rate = GiftcardRate.query.get(data.get("giftcard_rate_id"))
    if not rate or not rate.is_active:
        return None, "Selected rate is no longer available"

    card_value = data.get("card_value")
    if not card_value or float(card_value) <= 0:
        return None, "Card value must be greater than zero"

    min_val = float(rate.min_value) if rate.min_value else 10.0
    if float(card_value) < min_val:
        return None, (
            f"Minimum card value for {rate.currency} is "
            f"{rate.currency} {min_val:g}"
        )

    # Card image is required
    card_image_file = files.get("card_image")
    if not card_image_file:
        return None, "Card image is required"

    valid, err = validate_image_file(card_image_file)
    if not valid:
        return None, err

    # Receipt is optional — validate only if provided
    receipt_file = files.get("receipt")
    if receipt_file and receipt_file.filename:
        valid, err = validate_image_file(receipt_file)
        if not valid:
            return None, f"Receipt: {err}"

    platform_default = _get_platform_margin()
    user_rate = rate.calculate_user_rate(platform_default)
    payout = float(card_value) * user_rate
    gross_profit = round(
        float(card_value) * (float(rate.market_rate_per_unit) - user_rate), 2
    )

    try:
        transaction_id = str(uuid.uuid4())

        tx = Transaction(
            id=transaction_id,
            user_id=user_id,
            trade_type="giftcard",
            giftcard_rate_id=rate.id,
            card_value=float(card_value),
            rate_at_time=round(user_rate, 2),
            payout_amount=round(payout, 2),
            gross_profit_ngn=gross_profit,
            card_code=data.get("card_code") or None,
            status="pending",
        )
        db.session.add(tx)
        db.session.flush()

        # Upload card image
        url, public_id, err = upload_transaction_image(
            card_image_file, transaction_id, index=0
        )
        if err:
            db.session.rollback()
            return None, f"Image upload failed: {err}"

        img = TransactionImage(
            id=str(uuid.uuid4()),
            transaction_id=transaction_id,
            image_url=url,
            cloudinary_public_id=public_id,
        )
        db.session.add(img)

        # Upload receipt if provided
        if receipt_file and receipt_file.filename:
            r_url, r_pid, r_err = upload_transaction_image(
                receipt_file, transaction_id, index=1
            )
            if not r_err:
                receipt_img = TransactionImage(
                    id=str(uuid.uuid4()),
                    transaction_id=transaction_id,
                    image_url=r_url,
                    cloudinary_public_id=r_pid,
                )
                db.session.add(receipt_img)

        # Notify user
        _create_notification(
            user_id,
            "Trade Submitted",
            f"Your gift card trade (Order {tx.order_id}) has been submitted "
            f"and is awaiting review.",
            related_url=f"/transactions/{transaction_id}"
        )

        # Notify admins
        _notify_admins(
            "New Gift Card Trade",
            f"A new gift card trade {tx.order_id} has been submitted. "
            f"Payout: ₦{round(payout, 2):,.2f}",
            related_url=f"/admin/trades/{transaction_id}"
        )

        db.session.commit()

        # Re-query to get relationships loaded
        tx = Transaction.query.get(transaction_id)

        try:
            from app.services.sse_service import publish_to_user, broadcast_admin
            publish_to_user(str(user_id), "notification_created", {})
            broadcast_admin("new_trade", {"trade_type": "giftcard"})
        except Exception:
            pass

        # Send emails — after commit so relationships are loaded
        user = User.query.get(user_id)
        if user:
            send_trade_received_email(user, tx)
            send_admin_new_trade_email(user, tx)

        return tx, None

    except Exception as e:
        db.session.rollback()
        print(f"SUBMIT GIFTCARD TRADE ERROR: {e}")
        return None, "An error occurred while submitting your trade"


def submit_bank_trade(user_id, data, files):
    """
    Submits a bank transfer trade.

    data must contain:
      bank_category_id  — the bank category ID
      transfer_type     — "email" or "tag"
      amount_usd        — USD amount sent
      sender_name       — name on the sending account

    files may contain:
      receipt           — optional payment screenshot

    Returns (transaction, error_message)
    """
    import random

    category = BankCategory.query.get(data.get("bank_category_id"))
    if not category or not category.is_active:
        return None, "Selected bank platform is no longer available"

    transfer_type = data.get("transfer_type", "").strip().lower()
    if transfer_type not in ("email", "tag"):
        return None, "transfer_type must be 'email' or 'tag'"

    # Validate the category supports this transfer type
    if transfer_type == "email" and not category.supports_email:
        return None, f"{category.name} does not support email transfers"
    if transfer_type == "tag" and not category.supports_tag:
        return None, f"{category.name} does not support tag transfers"

    amount_usd = data.get("amount_usd")
    if not amount_usd or float(amount_usd) <= 0:
        return None, "Amount must be greater than zero"

    sender_name = (data.get("sender_name") or "").strip()
    if not sender_name:
        return None, "Sender account name is required"

    # Get active rate for this transfer type
    platform_default = _get_platform_margin()
    rate = BankCategoryRate.query.filter_by(
        bank_category_id=category.id,
        transfer_type=transfer_type,
        is_active=True
    ).first()
    if not rate:
        return None, "No active rate found for this transfer type"

    # Validate amount limits
    if rate.min_amount_usd and float(amount_usd) < float(rate.min_amount_usd):
        return None, f"Minimum amount is ${rate.min_amount_usd}"
    if rate.max_amount_usd and float(amount_usd) > float(rate.max_amount_usd):
        return None, f"Maximum amount is ${rate.max_amount_usd}"

    # Pick a random active account that has credentials for the chosen
    # transfer type. This account is locked to the transaction permanently —
    # the user will always see this same account on their payment screen.
    active_accounts = BankCategoryAccount.query.filter_by(
        bank_category_id=category.id,
        is_active=True
    ).all()
    if transfer_type == "email":
        eligible_accounts = [a for a in active_accounts if a.email]
    else:
        eligible_accounts = [a for a in active_accounts if a.tag]

    if not eligible_accounts:
        return None, (
            f"No active {transfer_type} account is available for "
            f"{category.name} right now. Please try again later."
        )

    chosen_account = random.choice(eligible_accounts)

    user_rate = rate.calculate_user_rate(platform_default)
    payout = float(amount_usd) * user_rate
    bank_gross_profit = round(
        float(amount_usd) * (float(rate.market_rate_per_usd) - user_rate), 2
    )

    # Validate receipt if provided
    receipt_file = files.get("receipt")
    if receipt_file and receipt_file.filename:
        valid, err = validate_image_file(receipt_file)
        if not valid:
            return None, f"Receipt: {err}"

    try:
        transaction_id = str(uuid.uuid4())

        tx = Transaction(
            id=transaction_id,
            user_id=user_id,
            trade_type="bank",
            bank_category_id=category.id,
            bank_category_account_id=chosen_account.id,
            transfer_type=transfer_type,
            sender_name=sender_name,
            amount_usd=float(amount_usd),
            rate_at_time=round(user_rate, 2),
            payout_amount=round(payout, 2),
            gross_profit_ngn=bank_gross_profit,
            status="pending",
        )
        db.session.add(tx)
        db.session.flush()

        # Upload receipt if provided
        if receipt_file and receipt_file.filename:
            r_url, r_pid, r_err = upload_transaction_image(
                receipt_file, transaction_id, index=0
            )
            if not r_err:
                receipt_img = TransactionImage(
                    id=str(uuid.uuid4()),
                    transaction_id=transaction_id,
                    image_url=r_url,
                    cloudinary_public_id=r_pid,
                )
                db.session.add(receipt_img)

        _create_notification(
            user_id,
            "Trade Submitted",
            f"Your bank transfer trade (Order {tx.order_id}) has been "
            f"submitted and is awaiting review.",
            related_url=f"/transactions/{transaction_id}"
        )

        _notify_admins(
            "New Bank Transfer Trade",
            f"A new bank transfer trade {tx.order_id} has been submitted. "
            f"Amount: ${amount_usd} via {category.name} ({transfer_type}). "
            f"Payout: ₦{round(payout, 2):,.2f}",
            related_url=f"/admin/trades/{transaction_id}"
        )

        db.session.commit()
        tx = Transaction.query.get(transaction_id)

        try:
            from app.services.sse_service import publish_to_user, broadcast_admin
            publish_to_user(str(user_id), "notification_created", {})
            broadcast_admin("new_trade", {"trade_type": "bank"})
        except Exception:
            pass

        # Send emails — after commit so relationships are loaded
        user = User.query.get(user_id)
        if user:
            send_trade_received_email(user, tx)
            send_admin_new_trade_email(user, tx)

        return tx, None

    except Exception as e:
        db.session.rollback()
        print(f"SUBMIT BANK TRADE ERROR: {e}")
        return None, "An error occurred while submitting your trade"


def submit_crypto_trade(user_id, data, files):
    """
    Submits a crypto trade.

    data must contain:
      admin_crypto_wallet_id  — the wallet ID
      amount_usd              — USD value being sent

    files may contain:
      receipt                 — optional payment screenshot

    Returns (transaction, error_message)
    """
    wallet = AdminCryptoWallet.query.get(data.get("admin_crypto_wallet_id"))
    if not wallet or not wallet.is_active:
        return None, "Selected crypto wallet is no longer available"

    amount_usd = data.get("amount_usd")
    if not amount_usd or float(amount_usd) <= 0:
        return None, "Amount must be greater than zero"

    platform_default = _get_platform_margin()
    rate = AdminCryptoWalletRate.query.filter_by(
        admin_crypto_wallet_id=wallet.id,
        is_active=True
    ).first()
    if not rate:
        return None, "No active rate found for this crypto wallet"

    if rate.min_amount_usd and float(amount_usd) < float(rate.min_amount_usd):
        return None, f"Minimum amount is ${rate.min_amount_usd}"
    if rate.max_amount_usd and float(amount_usd) > float(rate.max_amount_usd):
        return None, f"Maximum amount is ${rate.max_amount_usd}"

    user_rate = rate.calculate_user_rate(platform_default)
    payout = float(amount_usd) * user_rate
    crypto_gross_profit = round(
        float(amount_usd) * (float(rate.market_rate_per_unit) - user_rate), 2
    )

    receipt_file = files.get("receipt")
    if receipt_file and receipt_file.filename:
        valid, err = validate_image_file(receipt_file)
        if not valid:
            return None, f"Receipt: {err}"

    try:
        transaction_id = str(uuid.uuid4())

        tx = Transaction(
            id=transaction_id,
            user_id=user_id,
            trade_type="crypto",
            admin_crypto_wallet_id=wallet.id,
            amount_usd=float(amount_usd),
            rate_at_time=round(user_rate, 2),
            payout_amount=round(payout, 2),
            gross_profit_ngn=crypto_gross_profit,
            status="pending",
        )
        db.session.add(tx)
        db.session.flush()

        if receipt_file and receipt_file.filename:
            r_url, r_pid, r_err = upload_transaction_image(
                receipt_file, transaction_id, index=0
            )
            if not r_err:
                receipt_img = TransactionImage(
                    id=str(uuid.uuid4()),
                    transaction_id=transaction_id,
                    image_url=r_url,
                    cloudinary_public_id=r_pid,
                )
                db.session.add(receipt_img)

        _create_notification(
            user_id,
            "Trade Submitted",
            f"Your crypto trade (Order {tx.order_id}) has been submitted "
            f"and is awaiting review.",
            related_url=f"/transactions/{transaction_id}"
        )

        _notify_admins(
            "New Crypto Trade",
            f"A new crypto trade {tx.order_id} has been submitted. "
            f"Amount: ${amount_usd} ({wallet.name} / {wallet.network}). "
            f"Payout: ₦{round(payout, 2):,.2f}",
            related_url=f"/admin/trades/{transaction_id}"
        )

        db.session.commit()
        tx = Transaction.query.get(transaction_id)

        try:
            from app.services.sse_service import publish_to_user, broadcast_admin
            publish_to_user(str(user_id), "notification_created", {})
            broadcast_admin("new_trade", {"trade_type": "crypto"})
        except Exception:
            pass

        # Send emails — after commit so relationships are loaded
        user = User.query.get(user_id)
        if user:
            send_trade_received_email(user, tx)
            send_admin_new_trade_email(user, tx)

        return tx, None

    except Exception as e:
        db.session.rollback()
        print(f"SUBMIT CRYPTO TRADE ERROR: {e}")
        return None, "An error occurred while submitting your trade"


# ── Admin actions ──────────────────────────────────────────────────────────────

def process_trade(transaction_id, admin_notes=None):
    """
    Admin marks a trade as processing (seen it, actively reviewing).
    Status: pending → processing
    User is notified so they know their trade has been picked up.

    Returns (transaction, error_message)
    """
    tx = Transaction.query.get(transaction_id)
    if not tx:
        return None, "Transaction not found"
    if tx.status != "pending":
        return None, f"Cannot mark a trade as processing when status is '{tx.status}'"

    try:
        tx.status = "processing"
        tx.reviewed_at = datetime.utcnow()
        if admin_notes:
            tx.admin_notes = admin_notes

        _create_notification(
            tx.user_id,
            "Trade Under Review",
            f"Your trade {tx.order_id} is currently being reviewed. "
            f"We'll update you once it's confirmed.",
            related_url=f"/transactions/{transaction_id}"
        )

        db.session.commit()
        tx = Transaction.query.get(transaction_id)

        try:
            from app.services.sse_service import publish_to_user
            _uid = str(tx.user_id)
            publish_to_user(_uid, "trade_updated", {
                "id": str(tx.id), "order_id": tx.order_id, "status": tx.status,
            })
            publish_to_user(_uid, "notification_created", {})
        except Exception:
            pass

        return tx, None

    except Exception as e:
        db.session.rollback()
        print(f"PROCESS TRADE ERROR: {e}")
        return None, "An error occurred while updating the trade"


def approve_trade(transaction_id, admin_notes=None):
    """
    Admin approves a trade.
    Status: pending|processing → approved
    User gets notified. Wallet is NOT credited yet — that happens on complete.

    Returns (transaction, error_message)
    """
    tx = Transaction.query.get(transaction_id)
    if not tx:
        return None, "Transaction not found"
    if tx.status not in ("pending", "processing"):
        return None, f"Cannot approve a trade with status '{tx.status}'"

    try:
        tx.status = "approved"
        tx.reviewed_at = datetime.utcnow()
        if admin_notes:
            tx.admin_notes = admin_notes

        _create_notification(
            tx.user_id,
            "Trade Approved",
            f"Your trade {tx.order_id} has been approved. "
            f"We are processing your payment of ₦{tx.payout_amount:,.2f}.",
            related_url=f"/transactions/{transaction_id}"
        )

        db.session.commit()
        tx = Transaction.query.get(transaction_id)

        try:
            from app.services.sse_service import publish_to_user
            _uid = str(tx.user_id)
            publish_to_user(_uid, "trade_updated", {
                "id": str(tx.id), "order_id": tx.order_id, "status": tx.status,
            })
            publish_to_user(_uid, "notification_created", {})
        except Exception:
            pass

        # Send email
        user = User.query.get(tx.user_id)
        if user:
            send_trade_approved_email(user, tx)

        return tx, None

    except Exception as e:
        db.session.rollback()
        print(f"APPROVE TRADE ERROR: {e}")
        return None, "An error occurred while approving the trade"


def reject_trade(transaction_id, rejection_reason,
                 admin_notes=None, rejection_image_file=None):
    """
    Admin rejects a trade.
    Status: pending → rejected
    User gets notified with the rejection reason.

    rejection_image_file is optional — a screenshot the admin
    attaches to help the user understand why the trade was rejected.
    Shown in the user's transaction history.

    Returns (transaction, error_message)
    """
    if not rejection_reason or not rejection_reason.strip():
        return None, "Rejection reason is required"

    tx = Transaction.query.get(transaction_id)
    if not tx:
        return None, "Transaction not found"
    if tx.status not in ("pending", "processing", "approved"):
        return None, f"Cannot reject a trade with status '{tx.status}'"

    try:
        tx.status = "rejected"
        tx.rejection_reason = rejection_reason.strip()
        tx.reviewed_at = datetime.utcnow()
        if admin_notes:
            tx.admin_notes = admin_notes

        # Upload rejection screenshot if admin provided one
        if rejection_image_file and rejection_image_file.filename:
            valid, val_err = validate_image_file(rejection_image_file)
            if valid:
                r_url, r_pid, r_err = upload_transaction_image(
                    rejection_image_file,
                    transaction_id,
                    index=99  # index 99 reserved for rejection image
                )
                if not r_err:
                    tx.rejection_image_url = r_url
                    tx.rejection_image_public_id = r_pid

        _create_notification(
            tx.user_id,
            "Trade Rejected",
            f"Your trade {tx.order_id} was rejected. "
            f"Reason: {rejection_reason.strip()}",
            related_url=f"/transactions/{transaction_id}"
        )

        db.session.commit()
        tx = Transaction.query.get(transaction_id)

        try:
            from app.services.sse_service import publish_to_user
            _uid = str(tx.user_id)
            publish_to_user(_uid, "trade_updated", {
                "id": str(tx.id), "order_id": tx.order_id, "status": tx.status,
            })
            publish_to_user(_uid, "notification_created", {})
        except Exception:
            pass

        # Send email
        user = User.query.get(tx.user_id)
        if user:
            send_trade_rejected_email(user, tx)

        return tx, None

    except Exception as e:
        db.session.rollback()
        print(f"REJECT TRADE ERROR: {e}")
        return None, "An error occurred while rejecting the trade"


def complete_trade(transaction_id, admin_notes=None):
    """
    Admin marks a trade as completed.
    Status: approved → completed

    This triggers all the side effects:
      1. Credits NGN to user wallet
      2. Notifies the user

    Ranking, referral and phone bonus checks are stubbed here —
    they will be wired up in their respective phases.

    Returns (transaction, error_message)
    """
    tx = Transaction.query.get(transaction_id)
    if not tx:
        return None, "Transaction not found"
    if tx.status != "approved":
        return None, f"Cannot complete a trade with status '{tx.status}'"

    try:
        tx.status = "completed"
        tx.completed_at = datetime.utcnow()
        if admin_notes:
            tx.admin_notes = admin_notes

        db.session.flush()

        # Credit user wallet
        success, err = credit_ngn(tx.user_id, float(tx.payout_amount))
        if not success:
            db.session.rollback()
            return None, f"Wallet credit failed: {err}"

        # Notify user
        _create_notification(
            tx.user_id,
            "Payment Sent",
            f"Your trade {tx.order_id} is complete. "
            f"₦{tx.payout_amount:,.2f} has been credited to your wallet.",
            related_url=f"/transactions/{transaction_id}"
        )

        db.session.commit()

        try:
            from app.services.sse_service import publish_to_user
            _uid = str(tx.user_id)
            publish_to_user(_uid, "trade_updated", {
                "id": str(tx.id), "order_id": tx.order_id, "status": "completed",
            })
            publish_to_user(_uid, "balance_updated", {})
            publish_to_user(_uid, "notification_created", {})
        except Exception:
            pass

        # Send completion email
        user = User.query.get(tx.user_id)
        if user:
            send_trade_completed_email(user, tx)

        # Compute USD equivalent so ranking and referral services can apply
        # the min_qualifying_trade_usd threshold from platform settings.
        #   bank/crypto — amount_usd is already in USD
        #   giftcard    — card_value × fx_rate_to_usd on the rate row
        usd_equivalent = None
        if tx.trade_type in ("bank", "crypto") and tx.amount_usd:
            usd_equivalent = float(tx.amount_usd)
        elif tx.trade_type == "giftcard" and tx.giftcard_rate and tx.card_value:
            usd_equivalent = tx.giftcard_rate.calculate_usd_equivalent(
                float(tx.card_value)
            )

        # ── Phase 8 hook: ranking update ─────────────────────────────────
        from app.services.ranking_service import update_ranking
        update_ranking(tx.user_id, float(tx.payout_amount),
                       usd_equivalent=usd_equivalent)

        # ── Phase 9 hook: referral % reward ──────────────────────────────
        from app.services.referral_service import process_referral_reward
        process_referral_reward(tx.user_id, float(tx.payout_amount),
                                usd_equivalent=usd_equivalent,
                                transaction_id=transaction_id)

        # ── Phone bonus hook ──────────────────────────────────────────────
        from app.services.phone_bonus_service import check_phone_bonus
        check_phone_bonus(tx.user_id, transaction_id)

        tx = Transaction.query.get(transaction_id)
        return tx, None

    except Exception as e:
        db.session.rollback()
        print(f"COMPLETE TRADE ERROR: {e}")
        return None, "An error occurred while completing the trade"