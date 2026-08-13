# Phase 7 — Email notification helpers
#
# All functions here wrap Resend HTTP API calls and NEVER raise.
# Email failure must never crash the API or block a trade/withdrawal.
# Every function catches exceptions silently and logs them.
#
# Templates are loaded from app/emails/ via Jinja2 FileSystemLoader.
# Flask's render_template() is NOT used because it only looks in
# app/templates/, which does not exist in this project.

import os
import resend
from datetime import datetime
from flask import current_app
# from flask_mail import Message
# from app.extensions import mail
from jinja2 import Environment, FileSystemLoader

# Jinja2 env pointing at app/emails/ — supports {% extends "base.html" %}
_EMAILS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "emails")
_jinja_env = Environment(loader=FileSystemLoader(_EMAILS_DIR), autoescape=True)


def _send(subject, recipients, template, **kwargs):
    """
    Internal send function. Renders the template and sends via Resend SDK.
    Never raises — logs errors silently.

    recipients can be a single email string or a list.
    """
    if isinstance(recipients, str):
        recipients = [recipients]

    recipients = [r for r in recipients if r and r.strip()]
    if not recipients:
        return

    try:
        site_ctx = _get_site_context()
        merged = {**site_ctx, **kwargs}
        html = _jinja_env.get_template(template).render(
            year=datetime.utcnow().year, **merged
        )

        resend.api_key = current_app.config.get("RESEND_API_KEY")
        from_email = current_app.config.get(
            "RESEND_FROM_EMAIL", "CardJolly <noreply@mail.cardjolly.com>"
        )
        resend.Emails.send({
            "from": from_email,
            "to": recipients,
            "subject": subject,
            "html": html,
        })

    except Exception as e:
        print(f"EMAIL SEND ERROR [{template}]: {e}")


def _get_frontend_url():
    """Returns the frontend URL from config."""
    try:
        return current_app.config.get("FRONTEND_URL", "https://cardjolly.com")
    except Exception:
        return "https://cardjolly.com"


def _format_ngn(amount):
    """Formats a number as NGN with commas."""
    try:
        return f"{float(amount):,.2f}"
    except Exception:
        return str(amount)


def _get_site_context():
    """
    Returns site branding variables from PlatformSettings.
    Passed to every email template so they use admin-configured values.
    Falls back to hardcoded defaults if settings are not configured yet.
    Never raises.
    """
    try:
        from app.models import PlatformSettings
        s = PlatformSettings.get_settings()
        return {
            "site_name": s.site_name or "CardJolly",
            "site_logo_url": s.logo_url or "",
            "primary_color": s.primary_color or "#6366f1",
            "support_email": s.support_email or "",
            "support_whatsapp": s.support_whatsapp or "",
            "support_phone": s.support_phone or "",
        }
    except Exception:
        return {
            "site_name": "CardJolly",
            "site_logo_url": "",
            "primary_color": "#6366f1",
            "support_email": "",
            "support_whatsapp": "",
            "support_phone": "",
        }


# ── Trade emails ───────────────────────────────────────────────────────────────

def send_trade_received_email(user, transaction):
    asset_name = _get_trade_asset_name(transaction)
    trade_type = _get_trade_type_label(transaction.trade_type)
    _send(
        subject=f"Trade Submitted — {transaction.order_id}",
        recipients=user.email,
        template="trade_received.html",
        first_name=user.first_name or user.username,
        order_id=transaction.order_id,
        trade_type=trade_type,
        asset_name=asset_name,
        payout_amount=_format_ngn(transaction.payout_amount),
        frontend_url=_get_frontend_url(),
    )


def send_trade_approved_email(user, transaction):
    asset_name = _get_trade_asset_name(transaction)
    trade_type = _get_trade_type_label(transaction.trade_type)
    _send(
        subject=f"Trade Approved — {transaction.order_id}",
        recipients=user.email,
        template="trade_approved.html",
        first_name=user.first_name or user.username,
        order_id=transaction.order_id,
        trade_type=trade_type,
        asset_name=asset_name,
        payout_amount=_format_ngn(transaction.payout_amount),
        frontend_url=_get_frontend_url(),
    )


def send_trade_rejected_email(user, transaction):
    asset_name = _get_trade_asset_name(transaction)
    trade_type = _get_trade_type_label(transaction.trade_type)
    _send(
        subject=f"Trade Update — {transaction.order_id}",
        recipients=user.email,
        template="trade_rejected.html",
        first_name=user.first_name or user.username,
        order_id=transaction.order_id,
        trade_type=trade_type,
        asset_name=asset_name,
        rejection_reason=transaction.rejection_reason or "No reason provided.",
        frontend_url=_get_frontend_url(),
    )


def send_trade_completed_email(user, transaction):
    asset_name = _get_trade_asset_name(transaction)
    trade_type = _get_trade_type_label(transaction.trade_type)
    _send(
        subject=f"Trade Completed — ₦{_format_ngn(transaction.payout_amount)} in Your Wallet",
        recipients=user.email,
        template="trade_completed.html",
        first_name=user.first_name or user.username,
        order_id=transaction.order_id,
        trade_type=trade_type,
        asset_name=asset_name,
        payout_amount=_format_ngn(transaction.payout_amount),
        frontend_url=_get_frontend_url(),
    )


def send_admin_new_trade_email(user, transaction):
    recipients = _get_admin_emails()
    if not recipients:
        return

    asset_name = _get_trade_asset_name(transaction)
    trade_type = _get_trade_type_label(transaction.trade_type)
    _send(
        subject=f"New Trade — {transaction.order_id} ({trade_type})",
        recipients=recipients,
        template="admin_new_trade.html",
        order_id=transaction.order_id,
        user_name=user.get_full_name() or user.username,
        user_email=user.email,
        trade_type=trade_type,
        asset_name=asset_name,
        payout_amount=_format_ngn(transaction.payout_amount),
        submitted_at=transaction.created_at.strftime("%d %b %Y, %I:%M %p UTC"),
        frontend_url=_get_frontend_url(),
    )


# ── Withdrawal emails ──────────────────────────────────────────────────────────

def send_withdrawal_requested_email(user, withdrawal):
    withdrawal_type = "Bank Transfer" if withdrawal.withdrawal_type == "bank" else "Crypto"
    account_details = _get_withdrawal_account_details(withdrawal)
    _send(
        subject="Withdrawal Request Received",
        recipients=user.email,
        template="withdrawal_processing.html",
        first_name=user.first_name or user.username,
        amount=_format_ngn(withdrawal.amount),
        withdrawal_type=withdrawal_type,
        account_details=account_details,
        frontend_url=_get_frontend_url(),
    )


def send_withdrawal_completed_email(user, withdrawal):
    withdrawal_type = "Bank Transfer" if withdrawal.withdrawal_type == "bank" else "Crypto"
    account_details = _get_withdrawal_account_details(withdrawal)
    kwargs = dict(
        first_name=user.first_name or user.username,
        amount=_format_ngn(withdrawal.amount),
        withdrawal_type=withdrawal_type,
        account_details=account_details,
        frontend_url=_get_frontend_url(),
        crypto_amount=None,
        crypto_symbol=None,
    )
    if withdrawal.withdrawal_type == "crypto" and withdrawal.crypto_amount_to_send:
        kwargs["crypto_amount"] = f"{float(withdrawal.crypto_amount_to_send):.8f}"
        kwargs["crypto_symbol"] = withdrawal.crypto_symbol_at_time or ""
    _send(
        subject=f"Withdrawal Completed — ₦{_format_ngn(withdrawal.amount)}",
        recipients=user.email,
        template="withdrawal_completed.html",
        **kwargs,
    )


def send_withdrawal_rejected_email(user, withdrawal):
    withdrawal_type = "Bank Transfer" if withdrawal.withdrawal_type == "bank" else "Crypto"
    _send(
        subject="Withdrawal Request Update",
        recipients=user.email,
        template="withdrawal_processing.html",
        first_name=user.first_name or user.username,
        amount=_format_ngn(withdrawal.amount),
        withdrawal_type=withdrawal_type,
        account_details=f"Rejected — {withdrawal.rejection_reason or 'No reason provided'}. Your funds have been returned to your wallet.",
        frontend_url=_get_frontend_url(),
    )


def send_welcome_email(user):
    try:
        from app.models import PlatformSettings
        name = PlatformSettings.get_settings().site_name or "CardJolly"
    except Exception:
        name = "CardJolly"
    _send(
        subject=f"Welcome to {name}! 🎉",
        recipients=user.email,
        template="welcome.html",
        first_name=user.first_name or user.username,
        username=user.username,
        email=user.email,
        referral_code=user.referral_code or "",
        frontend_url=_get_frontend_url(),
    )


def send_otp_email(user, otp_code, purpose, recipient=None):
    from datetime import datetime, timedelta
    expires_at = (datetime.utcnow() + timedelta(minutes=10)).strftime(
        "%I:%M %p UTC"
    )
    try:
        from app.models import PlatformSettings
        _name = PlatformSettings.get_settings().site_name or "CardJolly"
    except Exception:
        _name = "CardJolly"
    subject_map = {
        "email_verification": f"Verify your {_name} account",
        "password_reset": f"Reset your {_name} password",
        "phone_verification": f"Verify your phone number — {_name}",
        "email_change": f"Verify your new email address — {_name}",
    }
    subject = subject_map.get(purpose, f"Your {_name} verification code")
    # recipient overrides user.email — used for email_change where we
    # send to the new address to prove the user owns it
    _send(
        subject=subject,
        recipients=recipient or user.email,
        template="otp.html",
        first_name=user.first_name or user.username,
        otp_code=otp_code,
        expires_at=expires_at,
        frontend_url=_get_frontend_url(),
    )


def send_password_reset_success_email(user):
    _send(
        subject=f"Your password has been changed",
        recipients=user.email,
        template="password_reset_success.html",
        first_name=user.first_name or user.username,
        reset_at=datetime.utcnow().strftime("%d %b %Y at %I:%M %p UTC"),
        frontend_url=_get_frontend_url(),
    )


def send_admin_new_withdrawal_email(user, withdrawal):
    recipients = _get_admin_emails()
    if not recipients:
        return

    withdrawal_type = (
        "Bank Transfer" if withdrawal.withdrawal_type == "bank" else "Crypto"
    )
    account_details = _get_withdrawal_account_details(withdrawal)
    kwargs = dict(
        user_name=user.get_full_name() or user.username,
        user_email=user.email,
        amount=_format_ngn(withdrawal.amount),
        withdrawal_type=withdrawal_type,
        account_details=account_details,
        requested_at=withdrawal.created_at.strftime("%d %b %Y, %I:%M %p UTC"),
        frontend_url=_get_frontend_url(),
        crypto_amount=None,
        crypto_symbol=None,
    )
    if withdrawal.withdrawal_type == "crypto" and withdrawal.crypto_amount_to_send:
        kwargs["crypto_amount"] = f"{float(withdrawal.crypto_amount_to_send):.8f}"
        kwargs["crypto_symbol"] = withdrawal.crypto_symbol_at_time or ""
    _send(
        subject=f"New Withdrawal — ₦{_format_ngn(withdrawal.amount)} ({withdrawal_type})",
        recipients=recipients,
        template="admin_new_withdrawal.html",
        **kwargs,
    )


def send_referral_earned_email(referrer, referred_username, bonus_amount, referral_code):
    _send(
        subject="You earned a referral bonus! 🤝",
        recipients=referrer.email,
        template="referral_earned.html",
        first_name=referrer.first_name or referrer.username,
        referred_username=referred_username,
        bonus_amount=_format_ngn(bonus_amount),
        referral_code=referral_code or "",
        frontend_url=_get_frontend_url(),
    )


# ── Internal helpers ───────────────────────────────────────────────────────────

def _get_admin_emails():
    """
    Returns a list of email addresses for all admin and sub_admin users.
    Falls back to ADMIN_EMAIL from config if no admin users exist in the DB.
    Never raises.
    """
    try:
        from app.models import User
        admins = User.query.filter(
            User.role.in_(["admin", "sub_admin"])
        ).all()
        emails = [u.email for u in admins if u.email]
        if emails:
            return emails
    except Exception as e:
        print(f"GET ADMIN EMAILS ERROR: {e}")

    # Fallback to config
    try:
        fallback = current_app.config.get("ADMIN_EMAIL")
        if fallback:
            return [fallback]
    except Exception:
        pass

    return []

def _get_trade_asset_name(transaction):
    try:
        if transaction.trade_type == "giftcard" and transaction.giftcard_rate:
            gt = transaction.giftcard_rate.giftcard_type
            return gt.name if gt else "Gift Card"
        if transaction.trade_type == "bank" and transaction.bank_category:
            return transaction.bank_category.name
        if transaction.trade_type == "crypto" and transaction.crypto_wallet:
            return f"{transaction.crypto_wallet.name} ({transaction.crypto_wallet.network})"
    except Exception:
        pass
    return "Unknown"


def _get_trade_type_label(trade_type):
    mapping = {
        "giftcard": "Gift Card",
        "bank": "Bank Transfer",
        "crypto": "Crypto",
    }
    return mapping.get(trade_type, trade_type.capitalize() if trade_type else "Unknown")


def _get_withdrawal_account_details(withdrawal):
    try:
        if withdrawal.withdrawal_type == "bank" and withdrawal.bank_account:
            acc = withdrawal.bank_account
            bank_name = acc.bank.name if acc.bank else "Bank"
            return f"{acc.account_name} — {bank_name} ({acc.account_number})"
        if withdrawal.withdrawal_type == "crypto":
            addr = withdrawal.destination_wallet_address or ""
            symbol = withdrawal.crypto_symbol_at_time or "Crypto"
            if addr:
                short = f"{addr[:8]}…{addr[-6:]}" if len(addr) > 14 else addr
                return f"{symbol} — {short}"
            return symbol
    except Exception:
        pass
    return ""