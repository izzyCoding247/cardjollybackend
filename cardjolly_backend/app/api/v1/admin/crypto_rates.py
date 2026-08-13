# Phase 6.3 — Admin: Manage Crypto Rates

import uuid
from flask import Blueprint, request
from collections import namedtuple
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from app.extensions import db
from app.models import CryptoRate, User, PlatformSettings
from app.utils.responses import (
    success_response,
    error_response,
    server_error_response,
)

crypto_rates_bp = Blueprint("crypto_rates", __name__)


_AdminClaims = namedtuple("_AdminClaims", ["id", "role"])


def _get_admin():
    """Returns (_AdminClaims, error_response). Reads role from JWT claims — no DB query."""
    claims = get_jwt()
    role = claims.get("role")
    user_id = get_jwt_identity()
    if role is None:
        user = User.query.get(user_id)
        if not user:
            return None, error_response("User not found", 404)
        role = user.role
    if role not in ("admin", "sub_admin"):
        return None, error_response("Unauthorized", 403)
    return _AdminClaims(id=user_id, role=role), None


def _get_platform_defaults():
    """Returns (buying_margin, withdrawal_markup, gas_fee_usd) from settings."""
    settings = PlatformSettings.get_settings()
    return (
        float(settings.default_crypto_margin_percentage),
        float(settings.crypto_withdrawal_markup_percentage),
        float(settings.crypto_withdrawal_gas_fee_usd),
    )


# ── List all crypto rates ──────────────────────────────────────────────────────

@crypto_rates_bp.route("", methods=["GET"])
@jwt_required()
def list_crypto_rates():
    """
    GET /api/v1/admin/crypto-rates

    Returns all crypto rates — active and inactive.
    Includes full admin fields (buying rate, markup, gas fee etc.)
    """
    admin, err = _get_admin()
    if err:
        return err

    try:
        buying_margin, _, _ = _get_platform_defaults()
        rates = CryptoRate.query.order_by(CryptoRate.crypto_symbol.asc()).all()
        return success_response(
            "Crypto rates fetched",
            {
                "rates": [r.to_dict(platform_buying_margin=buying_margin, admin=True) for r in rates],
                "total": len(rates),
            }
        )
    except Exception as e:
        print(f"LIST CRYPTO RATES ERROR: {e}")
        return server_error_response()


# ── Create a crypto rate ───────────────────────────────────────────────────────

@crypto_rates_bp.route("", methods=["POST"])
@jwt_required()
def create_crypto_rate():
    """
    POST /api/v1/admin/crypto-rates

    Creates a new crypto rate entry.

    Required fields:
      crypto_symbol         — e.g. "BTC", "USDT_TRC20"
      name                  — e.g. "Bitcoin", "Tether (TRC20)"
      buying_rate_per_unit  — NGN per 1 unit of this crypto
      withdrawal_base_rate  — NGN per $1 USD for withdrawal

    Optional fields:
      network_label             — e.g. "TRC20 Network"
      receiving_wallet_address  — your wallet address for this crypto
      buying_margin_percentage  — override platform default
      withdrawal_markup_percentage — override platform default
      gas_fee_usd               — override platform default
      min_buy_amount            — minimum crypto amount to sell
      max_buy_amount            — maximum crypto amount to sell
      min_withdrawal_ngn        — minimum NGN to withdraw as this crypto
      is_active                 — default true
      withdrawal_enabled        — default false
    """
    admin, err = _get_admin()
    if err:
        return err

    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON", 400)

    # Required fields
    crypto_symbol = (data.get("crypto_symbol") or "").strip().upper()
    name = (data.get("name") or "").strip()
    buying_rate = data.get("buying_rate_per_unit")
    withdrawal_base = data.get("withdrawal_base_rate")

    errors = {}
    if not crypto_symbol:
        errors["crypto_symbol"] = "crypto_symbol is required"
    if not name:
        errors["name"] = "name is required"
    if buying_rate is None:
        errors["buying_rate_per_unit"] = "buying_rate_per_unit is required"
    elif float(buying_rate) < 0:
        errors["buying_rate_per_unit"] = "buying_rate_per_unit must be 0 or greater"
    if withdrawal_base is None:
        errors["withdrawal_base_rate"] = "withdrawal_base_rate is required"
    elif float(withdrawal_base) < 0:
        errors["withdrawal_base_rate"] = "withdrawal_base_rate must be 0 or greater"

    if errors:
        from app.utils.responses import validation_error_response
        return validation_error_response(errors)

    # Check for duplicate symbol
    existing = CryptoRate.query.filter_by(crypto_symbol=crypto_symbol).first()
    if existing:
        return error_response(
            f"A crypto rate for {crypto_symbol} already exists. "
            f"Use the update endpoint to modify it.", 409
        )

    try:
        rate = CryptoRate(
            id=str(uuid.uuid4()),
            crypto_symbol=crypto_symbol,
            name=name,
            network_label=(data.get("network_label") or "").strip() or None,
            receiving_wallet_address=(data.get("receiving_wallet_address") or "").strip() or None,
            buying_rate_per_unit=float(buying_rate),
            buying_margin_percentage=(
                float(data["buying_margin_percentage"])
                if data.get("buying_margin_percentage") is not None else None
            ),
            withdrawal_base_rate=float(withdrawal_base),
            withdrawal_markup_percentage=(
                float(data["withdrawal_markup_percentage"])
                if data.get("withdrawal_markup_percentage") is not None else None
            ),
            gas_fee_usd=(
                float(data["gas_fee_usd"])
                if data.get("gas_fee_usd") is not None else None
            ),
            min_buy_amount=float(data.get("min_buy_amount") or 0.00000001),
            max_buy_amount=(
                float(data["max_buy_amount"])
                if data.get("max_buy_amount") is not None else None
            ),
            min_withdrawal_ngn=float(data.get("min_withdrawal_ngn") or 10000.00),
            is_active=bool(data.get("is_active", True)),
            withdrawal_enabled=bool(data.get("withdrawal_enabled", False)),
        )
        db.session.add(rate)
        db.session.commit()

        buying_margin, _, _ = _get_platform_defaults()
        return success_response(
            "Crypto rate created successfully",
            {"rate": rate.to_dict(platform_buying_margin=buying_margin, admin=True)},
            status_code=201
        )
    except Exception as e:
        db.session.rollback()
        print(f"CREATE CRYPTO RATE ERROR: {e}")
        return server_error_response()


# ── Update a crypto rate ───────────────────────────────────────────────────────

@crypto_rates_bp.route("/<rate_id>", methods=["PATCH"])
@jwt_required()
def update_crypto_rate(rate_id):
    """
    PATCH /api/v1/admin/crypto-rates/<rate_id>

    Updates any fields on an existing crypto rate.
    Only fields present in the request body are updated.
    Send only what you want to change.
    """
    admin, err = _get_admin()
    if err:
        return err

    rate = CryptoRate.query.get(rate_id)
    if not rate:
        return error_response("Crypto rate not found", 404)

    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON", 400)

    try:
        if "name" in data:
            rate.name = (data["name"] or "").strip()
        if "network_label" in data:
            rate.network_label = (data["network_label"] or "").strip() or None
        if "receiving_wallet_address" in data:
            rate.receiving_wallet_address = (data["receiving_wallet_address"] or "").strip() or None
        if "buying_rate_per_unit" in data:
            rate.buying_rate_per_unit = float(data["buying_rate_per_unit"])
        if "buying_margin_percentage" in data:
            rate.buying_margin_percentage = (
                float(data["buying_margin_percentage"])
                if data["buying_margin_percentage"] is not None else None
            )
        if "withdrawal_base_rate" in data:
            rate.withdrawal_base_rate = float(data["withdrawal_base_rate"])
        if "withdrawal_markup_percentage" in data:
            rate.withdrawal_markup_percentage = (
                float(data["withdrawal_markup_percentage"])
                if data["withdrawal_markup_percentage"] is not None else None
            )
        if "gas_fee_usd" in data:
            rate.gas_fee_usd = (
                float(data["gas_fee_usd"])
                if data["gas_fee_usd"] is not None else None
            )
        if "min_buy_amount" in data:
            rate.min_buy_amount = float(data["min_buy_amount"])
        if "max_buy_amount" in data:
            rate.max_buy_amount = (
                float(data["max_buy_amount"])
                if data["max_buy_amount"] is not None else None
            )
        if "min_withdrawal_ngn" in data:
            rate.min_withdrawal_ngn = float(data["min_withdrawal_ngn"])
        if "is_active" in data:
            rate.is_active = bool(data["is_active"])
        if "withdrawal_enabled" in data:
            rate.withdrawal_enabled = bool(data["withdrawal_enabled"])

        db.session.commit()

        buying_margin, _, _ = _get_platform_defaults()
        return success_response(
            "Crypto rate updated successfully",
            {"rate": rate.to_dict(platform_buying_margin=buying_margin, admin=True)}
        )
    except Exception as e:
        db.session.rollback()
        print(f"UPDATE CRYPTO RATE ERROR: {e}")
        return server_error_response()


# ── Delete a crypto rate ───────────────────────────────────────────────────────

@crypto_rates_bp.route("/<rate_id>", methods=["DELETE"])
@jwt_required()
def delete_crypto_rate(rate_id):
    """
    DELETE /api/v1/admin/crypto-rates/<rate_id>

    Deletes a crypto rate permanently.
    Cannot delete if there are pending or approved withdrawals
    using this rate — deactivate it instead.
    """
    admin, err = _get_admin()
    if err:
        return err

    rate = CryptoRate.query.get(rate_id)
    if not rate:
        return error_response("Crypto rate not found", 404)

    # Block deletion if active withdrawals reference this rate
    from app.models import Withdrawal
    active_withdrawals = Withdrawal.query.filter(
        Withdrawal.crypto_rate_id == rate_id,
        Withdrawal.status.in_(("pending", "approved"))
    ).count()

    if active_withdrawals > 0:
        return error_response(
            f"Cannot delete — {active_withdrawals} active withdrawal(s) "
            f"reference this rate. Deactivate it instead.",
            409
        )

    try:
        db.session.delete(rate)
        db.session.commit()
        return success_response("Crypto rate deleted successfully", {})
    except Exception as e:
        db.session.rollback()
        print(f"DELETE CRYPTO RATE ERROR: {e}")
        return server_error_response()


# ── Toggle withdrawal enabled ──────────────────────────────────────────────────

@crypto_rates_bp.route("/<rate_id>/toggle-withdrawal", methods=["PATCH"])
@jwt_required()
def toggle_withdrawal(rate_id):
    """
    PATCH /api/v1/admin/crypto-rates/<rate_id>/toggle-withdrawal

    Quickly enables or disables crypto withdrawal for one crypto.
    Does not affect buying (selling crypto to you) — only withdrawal.
    """
    admin, err = _get_admin()
    if err:
        return err

    rate = CryptoRate.query.get(rate_id)
    if not rate:
        return error_response("Crypto rate not found", 404)

    try:
        rate.withdrawal_enabled = not rate.withdrawal_enabled
        db.session.commit()

        status = "enabled" if rate.withdrawal_enabled else "disabled"
        buying_margin, _, _ = _get_platform_defaults()
        return success_response(
            f"Crypto withdrawal {status} for {rate.crypto_symbol}",
            {"rate": rate.to_dict(platform_buying_margin=buying_margin, admin=True)}
        )
    except Exception as e:
        db.session.rollback()
        print(f"TOGGLE WITHDRAWAL ERROR: {e}")
        return server_error_response()