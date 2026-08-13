# Phase 6.4 — User Withdrawal Endpoints

from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.models import Withdrawal, User, AdminCryptoWallet, PlatformSettings
from app.utils.responses import (
    success_response,
    error_response,
    server_error_response,
)
from app.services.withdrawal_service import (
    submit_bank_withdrawal,
    submit_crypto_withdrawal,
)

withdrawal_bp = Blueprint("withdrawal", __name__)


# ── Submit a withdrawal ────────────────────────────────────────────────────────

@withdrawal_bp.route("", methods=["POST"])
@jwt_required()
def submit_withdrawal():
    """
    POST /api/v1/withdrawals

    Submits a withdrawal request.

    Required fields:
      withdrawal_type  — "bank" or "crypto"
      amount           — NGN amount to withdraw

    Additional fields for crypto withdrawal:
      crypto_rate_id         — ID of the CryptoRate to use
      destination_wallet     — wallet address to send crypto to

    Bank withdrawal uses the user's default approved bank account.
    If no default bank account exists, returns an error with instructions.
    """
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return error_response("User not found", 404)
    if user.is_banned:
        return error_response("Your account has been suspended", 403)
    if not user.is_email_verified:
        return error_response("Please verify your email before withdrawing", 403)

    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON", 400)

    withdrawal_type = (data.get("withdrawal_type") or "").strip().lower()
    if withdrawal_type not in ("bank", "crypto"):
        return error_response(
            "withdrawal_type must be 'bank' or 'crypto'", 422
        )

    amount = data.get("amount")
    if amount is None:
        return error_response("amount is required", 422)

    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return error_response("amount must be a number", 422)

    if withdrawal_type == "bank":
        bank_account_id = (data.get("bank_account_id") or "").strip() or None
        withdrawal, err = submit_bank_withdrawal(user_id, amount, bank_account_id=bank_account_id)
    else:
        crypto_wallet_id = (data.get("crypto_wallet_id") or "").strip()
        destination_wallet = (data.get("destination_wallet") or "").strip()

        if not crypto_wallet_id:
            return error_response("crypto_wallet_id is required for crypto withdrawal", 422)
        if not destination_wallet:
            return error_response("destination_wallet is required for crypto withdrawal", 422)

        withdrawal, err = submit_crypto_withdrawal(
            user_id, amount, crypto_wallet_id, destination_wallet
        )

    if err:
        return error_response(err, 422)

    return success_response(
        "Withdrawal request submitted successfully",
        {"withdrawal": withdrawal.to_dict()},
        status_code=201
    )


# ── Get withdrawal preview (breakdown before confirming) ───────────────────────

@withdrawal_bp.route("/preview", methods=["POST"])
@jwt_required()
def preview_withdrawal():
    """
    POST /api/v1/withdrawals/preview

    Returns a fee breakdown for a crypto withdrawal BEFORE the user confirms.
    Does NOT lock funds or create any record — purely informational.

    Required fields:
      crypto_rate_id  — ID of the CryptoRate
      amount          — NGN amount to withdraw
    """
    user_id = get_jwt_identity()
    user = User.query.get(user_id)
    if not user:
        return error_response("User not found", 404)

    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON", 400)

    crypto_wallet_id = (data.get("crypto_wallet_id") or "").strip()
    amount = data.get("amount")

    if not crypto_wallet_id:
        return error_response("crypto_wallet_id is required", 422)
    if amount is None:
        return error_response("amount is required", 422)

    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return error_response("amount must be a number", 422)

    if amount <= 0:
        return error_response("amount must be greater than zero", 422)

    crypto_wallet = AdminCryptoWallet.query.get(crypto_wallet_id)
    if not crypto_wallet or not crypto_wallet.is_active or not crypto_wallet.withdrawal_enabled:
        return error_response("Crypto not available for withdrawal", 404)

    settings = PlatformSettings.get_settings()
    platform_gas = float(settings.crypto_withdrawal_gas_fee_usd)
    platform_markup = float(settings.crypto_withdrawal_markup_percentage)
    platform_margin = float(settings.default_margin_percentage)

    # Resolve withdrawal rate
    if crypto_wallet.withdrawal_rate_ngn_per_usd is not None:
        withdrawal_rate = float(crypto_wallet.withdrawal_rate_ngn_per_usd)
    else:
        wallet_rate = crypto_wallet.rates.first()
        if not wallet_rate:
            return error_response("No rate configured for this crypto", 422)
        buying_rate = wallet_rate.calculate_user_rate(platform_margin)
        withdrawal_rate = round(buying_rate * (1 - platform_markup / 100), 2)

    # Resolve gas fee
    gas_fee = (
        float(crypto_wallet.withdrawal_gas_fee_usd)
        if crypto_wallet.withdrawal_gas_fee_usd is not None
        else platform_gas
    )

    usd_before_gas = amount / withdrawal_rate
    usd_after_gas = usd_before_gas - gas_fee

    if usd_after_gas <= 0:
        return error_response(
            "The gas fee exceeds the withdrawal amount. "
            "Please withdraw a larger amount.", 422
        )

    # Check minimum
    if crypto_wallet.min_withdrawal_usd is not None:
        min_usd = float(crypto_wallet.min_withdrawal_usd)
        if usd_after_gas < min_usd:
            return error_response(
                f"Minimum withdrawal is ${min_usd:.2f} after fees. "
                f"Your amount is ${usd_after_gas:.2f}.", 422
            )

    breakdown = {
        "ngn_amount": amount,
        "withdrawal_rate_ngn_per_usd": withdrawal_rate,
        "usd_before_gas": round(usd_before_gas, 4),
        "gas_fee_usd": gas_fee,
        "usd_after_gas": round(usd_after_gas, 4),
        "crypto_symbol": crypto_wallet.symbol,
        "crypto_amount": round(usd_after_gas, 8),
    }

    return success_response("Withdrawal preview calculated", {"breakdown": breakdown})


# ── List user withdrawals ──────────────────────────────────────────────────────

@withdrawal_bp.route("", methods=["GET"])
@jwt_required()
def list_withdrawals():
    """
    GET /api/v1/withdrawals

    Returns the authenticated user's withdrawal history, newest first.

    Query params:
      page             — default 1
      per_page         — default 20, max 50
      status           — filter: pending, completed, rejected
      withdrawal_type  — filter: bank, crypto
    """
    user_id = get_jwt_identity()

    query = Withdrawal.query.filter_by(user_id=user_id)

    status = request.args.get("status")
    if status and status in ("pending", "completed", "rejected"):
        query = query.filter_by(status=status)

    withdrawal_type = request.args.get("withdrawal_type")
    if withdrawal_type and withdrawal_type in ("bank", "crypto"):
        query = query.filter_by(withdrawal_type=withdrawal_type)

    query = query.order_by(Withdrawal.created_at.desc())

    try:
        page = int(request.args.get("page", 1))
        per_page = min(int(request.args.get("per_page", 20)), 50)
    except ValueError:
        page, per_page = 1, 20

    total = query.count()
    withdrawals = query.offset((page - 1) * per_page).limit(per_page).all()

    return success_response(
        "Withdrawals fetched",
        {
            "withdrawals": [w.to_dict() for w in withdrawals],
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": (total + per_page - 1) // per_page,
        }
    )


# ── Get single withdrawal ──────────────────────────────────────────────────────

@withdrawal_bp.route("/<withdrawal_id>", methods=["GET"])
@jwt_required()
def get_withdrawal(withdrawal_id):
    """
    GET /api/v1/withdrawals/<withdrawal_id>

    Returns a single withdrawal belonging to the authenticated user.
    Returns 404 if the withdrawal belongs to someone else.
    """
    user_id = get_jwt_identity()

    withdrawal = Withdrawal.query.filter_by(
        id=withdrawal_id,
        user_id=user_id
    ).first()

    if not withdrawal:
        return error_response("Withdrawal not found", 404)

    return success_response(
        "Withdrawal fetched",
        {"withdrawal": withdrawal.to_dict()}
    )