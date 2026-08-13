# UPDATED — Phase 11 (partial, built early)
# Admin endpoints for viewing and updating all platform settings.
# Built early so admin can configure margins, bonuses and thresholds
# before Phase 5 trade testing begins.
#
# Endpoints:
#   GET   /api/v1/admin/settings   — view all current settings
#   PATCH /api/v1/admin/settings   — update any setting(s)
#
# The settings table always has exactly one row (id=1).
# PlatformSettings.get_settings() creates it with defaults
# if it does not exist yet.

from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity

from app.extensions import db
from app.models import PlatformSettings, User
from app.utils.responses import (
    success_response,
    error_response,
    validation_error_response,
    server_error_response,
)

admin_settings_bp = Blueprint(
    "admin_settings",
    __name__,
    url_prefix="/api/v1/admin/settings"
)


# ─── Helper ───────────────────────────────────────────────────────────────────

def is_admin(user):
    return user.role in ("admin", "sub_admin")


# ─── Validation ───────────────────────────────────────────────────────────────

def validate_settings(data):
    """
    Validates a PATCH body for platform settings.
    Only validates fields that are present in the request.
    All fields are optional — only sent fields are changed.
    Returns (is_valid, errors_dict).
    """
    errors = {}

    def check_percentage(key, min_val=0, max_val=100):
        """Validates a percentage field — must be between min and max."""
        if key in data:
            try:
                v = float(data[key])
                if not (min_val <= v <= max_val):
                    errors[key] = (
                        f"Must be between {min_val} and {max_val}"
                    )
            except (TypeError, ValueError):
                errors[key] = "Must be a valid number"

    def check_positive(key):
        """Validates a field that must be zero or greater."""
        if key in data:
            try:
                v = float(data[key])
                if v < 0:
                    errors[key] = "Must be 0 or greater"
            except (TypeError, ValueError):
                errors[key] = "Must be a valid number"

    def check_positive_int(key):
        """Validates a field that must be a positive integer."""
        if key in data:
            try:
                v = int(data[key])
                if v <= 0:
                    errors[key] = "Must be greater than 0"
            except (TypeError, ValueError):
                errors[key] = "Must be a valid whole number"

    def check_bool(key):
        """Validates a boolean field."""
        if key in data:
            if not isinstance(data[key], bool):
                errors[key] = "Must be true or false"

    # ── Margin percentages ─────────────────────────────────────────────────
    check_percentage("default_margin_percentage", 0, 100)
    check_percentage("default_crypto_margin_percentage", 0, 100)
    check_percentage("crypto_withdrawal_markup_percentage", 0, 100)

    # ── Crypto gas fee ────────────────────────────────────────────────────
    check_positive("crypto_withdrawal_gas_fee_usd")

    # ── Bank transfer ─────────────────────────────────────────────────────
    check_positive_int("bank_transfer_expiry_minutes")

    # ── Tier upgrade thresholds (NGN) ─────────────────────────────────────
    check_positive("silver_upgrade_threshold")
    check_positive("gold_upgrade_threshold")
    check_positive("diamond_upgrade_threshold")
    check_positive("platinum_upgrade_threshold")

    # ── Monthly maintenance thresholds (NGN) ──────────────────────────────
    check_positive("silver_maintenance_threshold")
    check_positive("gold_maintenance_threshold")
    check_positive("diamond_maintenance_threshold")
    check_positive("platinum_maintenance_threshold")

    # ── Monthly bonus thresholds (NGN) ────────────────────────────────────
    check_positive("silver_bonus_threshold")
    check_positive("gold_bonus_threshold")
    check_positive("diamond_bonus_threshold")
    check_positive("platinum_bonus_threshold")

    # ── Monthly bonus amounts (NGN) ───────────────────────────────────────
    check_positive("silver_monthly_bonus_amount")
    check_positive("gold_monthly_bonus_amount")
    check_positive("diamond_monthly_bonus_amount")
    check_positive("platinum_monthly_bonus_amount")

    # ── Cashback percentages ──────────────────────────────────────────────
    check_percentage("silver_cashback_percentage", 0, 100)
    check_percentage("gold_cashback_percentage", 0, 100)
    check_percentage("diamond_cashback_percentage", 0, 100)
    check_percentage("platinum_cashback_percentage", 0, 100)

    # ── Qualifying trade amount ───────────────────────────────────────────
    check_positive("min_qualifying_trade_amount")
    check_positive("min_qualifying_trade_usd")

    # ── Target profit per USD (Option 2 rate logic) ───────────────────────
    check_positive("target_profit_per_usd")

    # ── Referral rewards ──────────────────────────────────────────────────
    check_positive("referral_first_trade_bonus")
    check_percentage("referral_subsequent_trade_percentage", 0, 100)

    # ── Withdrawal limits ─────────────────────────────────────────────────
    check_positive("min_withdrawal_amount")
    check_positive("silver_min_withdrawal_amount")
    check_positive("gold_min_withdrawal_amount")
    check_positive("diamond_min_withdrawal_amount")
    check_positive("max_withdrawal_amount")

    # Cross-field check: min withdrawal must be less than max
    if (
        "min_withdrawal_amount" in data
        and "max_withdrawal_amount" in data
        and not errors.get("min_withdrawal_amount")
        and not errors.get("max_withdrawal_amount")
    ):
        if float(data["min_withdrawal_amount"]) >= float(
            data["max_withdrawal_amount"]
        ):
            errors["min_withdrawal_amount"] = (
                "Min withdrawal must be less than max withdrawal"
            )

    # ── Phone bonus ───────────────────────────────────────────────────────
    check_positive("phone_bonus_amount")
    check_positive("phone_bonus_min_trade_amount")
    if "bonus_expiry_days" in data:
        try:
            v = int(data["bonus_expiry_days"])
            if v < 0:
                errors["bonus_expiry_days"] = "Must be 0 or greater (0 = never expires)"
        except (TypeError, ValueError):
            errors["bonus_expiry_days"] = "Must be a valid whole number"

    # ── Banner slides ─────────────────────────────────────────────────────
    for i in [1, 2, 3]:
        check_bool(f"banner{i}_active")
        for field, max_len in [
            ("title", 100), ("description", 300),
            ("action_url", 200), ("gradient", 100), ("image_url", 500)
        ]:
            key = f"banner{i}_{field}"
            if key in data:
                v = str(data[key] or "").strip()
                if len(v) > max_len:
                    errors[key] = f"Must be {max_len} characters or less"

    # ── Kill switches ─────────────────────────────────────────────────────
    check_bool("trading_enabled")
    check_bool("registration_enabled")
    check_bool("admin_email_notifications")

    return len(errors) == 0, errors


# ==============================================================================
# SETTINGS ENDPOINTS
# ==============================================================================

@admin_settings_bp.route("", methods=["GET"])
@jwt_required()
def get_settings():
    """
    GET /api/v1/admin/settings
    Returns all current platform settings.
    Only accessible by admin and sub_admin.
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        settings = PlatformSettings.get_settings()

        return success_response(
            "Platform settings fetched",
            {"settings": settings.to_dict()}
        )

    except Exception:
        return server_error_response()


@admin_settings_bp.route("", methods=["PATCH"])
@jwt_required()
def update_settings():
    """
    PATCH /api/v1/admin/settings
    Update any platform setting(s).
    Only fields sent in the body are changed.
    All other settings remain untouched.

    Only accessible by admin (not sub_admin) since these are
    platform-wide financial settings.

    Example — change just the gift card margin:
      { "default_margin_percentage": 8 }

    Example — change margin and phone bonus together:
      {
        "default_margin_percentage": 8,
        "phone_bonus_amount": 1500
      }

    Full list of editable fields:

    MARGINS:
      default_margin_percentage            — gift card margin %
      default_crypto_margin_percentage     — crypto buying margin %
      crypto_withdrawal_markup_percentage  — crypto withdrawal markup %
      crypto_withdrawal_gas_fee_usd        — crypto gas fee in USD
      target_profit_per_usd               — Option 2 profit per USD equiv

    BANK TRANSFER:
      bank_transfer_expiry_minutes         — countdown timer length

    TIER UPGRADES (NGN lifetime volume):
      silver_upgrade_threshold
      gold_upgrade_threshold
      diamond_upgrade_threshold
      platinum_upgrade_threshold

    MONTHLY MAINTENANCE (NGN per month to keep tier):
      silver_maintenance_threshold
      gold_maintenance_threshold
      diamond_maintenance_threshold
      platinum_maintenance_threshold

    MONTHLY BONUS THRESHOLDS (NGN per month to earn bonus):
      silver_bonus_threshold
      gold_bonus_threshold
      diamond_bonus_threshold
      platinum_bonus_threshold

    MONTHLY BONUS AMOUNTS (NGN paid when threshold exceeded):
      silver_monthly_bonus_amount
      gold_monthly_bonus_amount
      diamond_monthly_bonus_amount
      platinum_monthly_bonus_amount

    CASHBACK PERCENTAGES:
      silver_cashback_percentage
      gold_cashback_percentage
      diamond_cashback_percentage
      platinum_cashback_percentage

    QUALIFYING TRADE:
      min_qualifying_trade_amount          — minimum NGN payout for bonuses
      min_qualifying_trade_usd             — minimum USD equiv for bonuses

    REFERRAL:
      referral_first_trade_bonus           — fixed NGN for first trade
      referral_subsequent_trade_percentage — % of payout for all trades after

    WITHDRAWAL LIMITS:
      min_withdrawal_amount                — Bronze minimum
      silver_min_withdrawal_amount
      gold_min_withdrawal_amount
      diamond_min_withdrawal_amount
      max_withdrawal_amount                — cap per request

    PHONE BONUS:
      phone_bonus_amount                   — NGN amount
      phone_bonus_min_trade_amount         — minimum NGN trade to unlock it

    KILL SWITCHES:
      trading_enabled                      — true/false
      registration_enabled                 — true/false
      admin_email_notifications            — true/false
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        # Only full admin can change financial settings
        # sub_admin can view but not edit
        if user.role != "admin":
            return error_response(
                "Only the main admin can change platform settings", 403
            )

        data = request.get_json() or {}
        if not data:
            return error_response("No fields provided to update", 400)

        is_valid, errors = validate_settings(data)
        if not is_valid:
            return validation_error_response(errors)

        settings = PlatformSettings.query.first()
        prev_trading_enabled = settings.trading_enabled

        # ── Apply updates — only fields present in the request ─────────────

        # Margins
        if "default_margin_percentage" in data:
            settings.default_margin_percentage = float(
                data["default_margin_percentage"]
            )
        if "default_crypto_margin_percentage" in data:
            settings.default_crypto_margin_percentage = float(
                data["default_crypto_margin_percentage"]
            )
        if "crypto_withdrawal_markup_percentage" in data:
            settings.crypto_withdrawal_markup_percentage = float(
                data["crypto_withdrawal_markup_percentage"]
            )
        if "crypto_withdrawal_gas_fee_usd" in data:
            settings.crypto_withdrawal_gas_fee_usd = float(
                data["crypto_withdrawal_gas_fee_usd"]
            )
        if "target_profit_per_usd" in data:
            settings.target_profit_per_usd = float(
                data["target_profit_per_usd"]
            )

        # Bank transfer
        if "bank_transfer_expiry_minutes" in data:
            settings.bank_transfer_expiry_minutes = int(
                data["bank_transfer_expiry_minutes"]
            )

        # Tier upgrade thresholds
        if "silver_upgrade_threshold" in data:
            settings.silver_upgrade_threshold = float(
                data["silver_upgrade_threshold"]
            )
        if "gold_upgrade_threshold" in data:
            settings.gold_upgrade_threshold = float(
                data["gold_upgrade_threshold"]
            )
        if "diamond_upgrade_threshold" in data:
            settings.diamond_upgrade_threshold = float(
                data["diamond_upgrade_threshold"]
            )
        if "platinum_upgrade_threshold" in data:
            settings.platinum_upgrade_threshold = float(
                data["platinum_upgrade_threshold"]
            )

        # Monthly maintenance thresholds
        if "silver_maintenance_threshold" in data:
            settings.silver_maintenance_threshold = float(
                data["silver_maintenance_threshold"]
            )
        if "gold_maintenance_threshold" in data:
            settings.gold_maintenance_threshold = float(
                data["gold_maintenance_threshold"]
            )
        if "diamond_maintenance_threshold" in data:
            settings.diamond_maintenance_threshold = float(
                data["diamond_maintenance_threshold"]
            )
        if "platinum_maintenance_threshold" in data:
            settings.platinum_maintenance_threshold = float(
                data["platinum_maintenance_threshold"]
            )

        # Monthly bonus thresholds
        if "silver_bonus_threshold" in data:
            settings.silver_bonus_threshold = float(
                data["silver_bonus_threshold"]
            )
        if "gold_bonus_threshold" in data:
            settings.gold_bonus_threshold = float(
                data["gold_bonus_threshold"]
            )
        if "diamond_bonus_threshold" in data:
            settings.diamond_bonus_threshold = float(
                data["diamond_bonus_threshold"]
            )
        if "platinum_bonus_threshold" in data:
            settings.platinum_bonus_threshold = float(
                data["platinum_bonus_threshold"]
            )

        # Monthly bonus amounts
        if "silver_monthly_bonus_amount" in data:
            settings.silver_monthly_bonus_amount = float(
                data["silver_monthly_bonus_amount"]
            )
        if "gold_monthly_bonus_amount" in data:
            settings.gold_monthly_bonus_amount = float(
                data["gold_monthly_bonus_amount"]
            )
        if "diamond_monthly_bonus_amount" in data:
            settings.diamond_monthly_bonus_amount = float(
                data["diamond_monthly_bonus_amount"]
            )
        if "platinum_monthly_bonus_amount" in data:
            settings.platinum_monthly_bonus_amount = float(
                data["platinum_monthly_bonus_amount"]
            )

        # Cashback percentages
        if "silver_cashback_percentage" in data:
            settings.silver_cashback_percentage = float(
                data["silver_cashback_percentage"]
            )
        if "gold_cashback_percentage" in data:
            settings.gold_cashback_percentage = float(
                data["gold_cashback_percentage"]
            )
        if "diamond_cashback_percentage" in data:
            settings.diamond_cashback_percentage = float(
                data["diamond_cashback_percentage"]
            )
        if "platinum_cashback_percentage" in data:
            settings.platinum_cashback_percentage = float(
                data["platinum_cashback_percentage"]
            )

        # Qualifying trade
        if "min_qualifying_trade_amount" in data:
            settings.min_qualifying_trade_amount = float(
                data["min_qualifying_trade_amount"]
            )
        if "min_qualifying_trade_usd" in data:
            settings.min_qualifying_trade_usd = float(
                data["min_qualifying_trade_usd"]
            )

        # Referral
        if "referral_first_trade_bonus" in data:
            settings.referral_first_trade_bonus = float(
                data["referral_first_trade_bonus"]
            )
        if "referral_subsequent_trade_percentage" in data:
            settings.referral_subsequent_trade_percentage = float(
                data["referral_subsequent_trade_percentage"]
            )

        # Withdrawal limits
        if "min_withdrawal_amount" in data:
            settings.min_withdrawal_amount = float(
                data["min_withdrawal_amount"]
            )
        if "silver_min_withdrawal_amount" in data:
            settings.silver_min_withdrawal_amount = float(
                data["silver_min_withdrawal_amount"]
            )
        if "gold_min_withdrawal_amount" in data:
            settings.gold_min_withdrawal_amount = float(
                data["gold_min_withdrawal_amount"]
            )
        if "diamond_min_withdrawal_amount" in data:
            settings.diamond_min_withdrawal_amount = float(
                data["diamond_min_withdrawal_amount"]
            )
        if "max_withdrawal_amount" in data:
            settings.max_withdrawal_amount = float(
                data["max_withdrawal_amount"]
            )

        # Phone bonus
        if "phone_bonus_amount" in data:
            settings.phone_bonus_amount = float(data["phone_bonus_amount"])
        if "phone_bonus_min_trade_amount" in data:
            settings.phone_bonus_min_trade_amount = float(
                data["phone_bonus_min_trade_amount"]
            )
        if "bonus_expiry_days" in data:
            settings.bonus_expiry_days = int(data["bonus_expiry_days"])

        # Kill switches
        if "trading_enabled" in data:
            settings.trading_enabled = data["trading_enabled"]
        if "registration_enabled" in data:
            settings.registration_enabled = data["registration_enabled"]
        if "admin_email_notifications" in data:
            settings.admin_email_notifications = (
                data["admin_email_notifications"]
            )

        db.session.commit()
        PlatformSettings.invalidate_cache()

        # Notify all connected clients when the trading kill switch changes.
        if (
            "trading_enabled" in data
            and prev_trading_enabled != settings.trading_enabled
        ):
            from app.services.sse_service import broadcast_all
            event = "trading_resumed" if settings.trading_enabled else "trading_paused"
            broadcast_all(event, {})

        return success_response(
            "Platform settings updated",
            {"settings": settings.to_dict()}
        )

    except Exception:
        db.session.rollback()
        return server_error_response()