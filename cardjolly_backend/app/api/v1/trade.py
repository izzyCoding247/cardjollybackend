# Phase 5.5 — Public dropdown endpoints (no auth required)
# Phase 5.6 — Authenticated trade submission and history endpoints

from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import limiter
from app.models import (
    GiftcardType,
    BankCategory,
    AdminCryptoWallet,
    PlatformSettings,
    Transaction,
    BonusTransaction,
    User,
)
from app.utils.responses import (
    success_response,
    error_response,
    server_error_response,
)
from app.services.trade_service import (
    submit_giftcard_trade,
    submit_bank_trade,
    submit_crypto_trade,
)

trade_bp = Blueprint("trade", __name__)


def get_platform_margin():
    settings = PlatformSettings.get_settings()
    return float(settings.default_margin_percentage)


# ── Phase 5.5 — Public endpoints ──────────────────────────────────────────────

@trade_bp.route("/giftcard-types", methods=["GET"])
@limiter.exempt
def list_tradeable_giftcard_types():
    try:
        platform_default = get_platform_margin()
        types = GiftcardType.query.filter_by(
            is_active=True
        ).order_by(GiftcardType.name.asc()).all()

        result = []
        for gt in types:
            active_rates = gt.rates.filter_by(is_active=True).all()
            if not active_rates:
                continue
            data = gt.to_dict(include_rates=False)
            data["rates"] = [
                r.to_dict(platform_default=platform_default, admin=False)
                for r in active_rates
            ]
            result.append(data)

        return success_response(
            "Gift card types fetched",
            {"types": result, "total": len(result)}
        )
    except Exception:
        return server_error_response()


@trade_bp.route("/bank-categories", methods=["GET"])
@limiter.exempt
def list_tradeable_bank_categories():
    try:
        platform_default = get_platform_margin()
        categories = BankCategory.query.filter_by(
            is_active=True
        ).order_by(BankCategory.name.asc()).all()

        result = []
        for cat in categories:
            data = cat.to_dict(include_rates=False, admin=False)
            # Account details (email/tag/QR) are NOT exposed here.
            # They are assigned randomly at trade submission time and
            # returned as part of the transaction response.
            # This endpoint only needs to tell the user what the category
            # is and what rates it offers.
            active_rates = cat.rates.filter_by(is_active=True).all()
            data["rates"] = [
                r.to_dict(platform_default=platform_default, admin=False)
                for r in active_rates
            ]
            result.append(data)

        return success_response(
            "Bank categories fetched",
            {"categories": result, "total": len(result)}
        )
    except Exception:
        return server_error_response()


@trade_bp.route("/crypto-wallets", methods=["GET"])
@limiter.exempt
def list_tradeable_crypto_wallets():
    try:
        platform_default = get_platform_margin()
        wallets = AdminCryptoWallet.query.filter_by(
            is_active=True
        ).order_by(
            AdminCryptoWallet.name.asc(),
            AdminCryptoWallet.network.asc()
        ).all()

        result = []
        for wallet in wallets:
            rate = wallet.rates.filter_by(is_active=True).first()
            if not rate:
                continue
            data = wallet.to_dict(admin=False)
            data["rate"] = rate.to_dict(
                platform_default=platform_default,
                admin=False
            )
            result.append(data)

        return success_response(
            "Crypto wallets fetched",
            {"wallets": result, "total": len(result)}
        )
    except Exception:
        return server_error_response()


# ── Phase 5.6 — Authenticated trade endpoints ─────────────────────────────────

@trade_bp.route("/submit", methods=["POST"])
@jwt_required()
def submit_trade():
    """
    POST /api/v1/trade/submit

    Submits a new trade. Accepts multipart/form-data.

    Required fields (all trade types):
      trade_type  — "giftcard", "bank", or "crypto"

    Gift card fields:
      giftcard_rate_id, card_value
      card_code (optional)
      card_image (file, required)
      receipt (file, optional)

    Bank transfer fields:
      bank_category_id, transfer_type, amount_usd, sender_name
      receipt (file, optional)

    Crypto fields:
      admin_crypto_wallet_id, amount_usd
      receipt (file, optional)
    """
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return error_response("User not found", 404)
    if user.is_banned:
        return error_response("Your account has been suspended", 403)
    if not user.is_email_verified:
        return error_response("Please verify your email before trading", 403)

    data = request.form.to_dict()
    files = request.files

    trade_type = data.get("trade_type", "").strip().lower()
    if trade_type not in ("giftcard", "bank", "crypto"):
        return error_response(
            "trade_type must be 'giftcard', 'bank', or 'crypto'", 422
        )

    if trade_type == "giftcard":
        tx, err = submit_giftcard_trade(user_id, data, files)
    elif trade_type == "bank":
        tx, err = submit_bank_trade(user_id, data, files)
    else:
        tx, err = submit_crypto_trade(user_id, data, files)

    if err:
        return error_response(err, status_code=422)

    return success_response(
        "Trade submitted successfully",
        {"transaction": tx.to_dict()},
        status_code=201
    )


@trade_bp.route("/my-trades", methods=["GET"])
@jwt_required()
def list_my_trades():
    """
    GET /api/v1/trade/my-trades

    Returns the authenticated user's trade history, newest first.

    Query params:
      page       — page number (default 1)
      per_page   — results per page (default 20, max 50)
      status     — filter: pending, approved, rejected, completed
      trade_type — filter: giftcard, bank, crypto
    """
    user_id = get_jwt_identity()
    query = Transaction.query.filter_by(user_id=user_id)

    status = request.args.get("status")
    if status and status in ("pending", "approved", "rejected", "completed"):
        query = query.filter_by(status=status)

    trade_type = request.args.get("trade_type")
    if trade_type and trade_type in ("giftcard", "bank", "crypto"):
        query = query.filter_by(trade_type=trade_type)

    query = query.order_by(Transaction.created_at.desc())

    try:
        page = int(request.args.get("page", 1))
        per_page = min(int(request.args.get("per_page", 20)), 50)
    except ValueError:
        page, per_page = 1, 20

    total = query.count()
    transactions = query.offset((page - 1) * per_page).limit(per_page).all()

    return success_response(
        "Trades fetched",
        {
            "transactions": [tx.to_dict() for tx in transactions],
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": (total + per_page - 1) // per_page,
        }
    )


@trade_bp.route("/my-trades/<transaction_id>", methods=["GET"])
@jwt_required()
def get_my_trade(transaction_id):
    """
    GET /api/v1/trade/my-trades/<transaction_id>

    Returns a single trade belonging to the authenticated user.
    Returns 404 if the trade belongs to someone else.
    """
    user_id = get_jwt_identity()

    tx = Transaction.query.filter_by(
        id=transaction_id,
        user_id=user_id
    ).first()

    if not tx:
        return error_response("Transaction not found", 404)

    return success_response(
        "Transaction fetched",
        {"transaction": tx.to_dict()}
    )


@trade_bp.route("/my-bonuses", methods=["GET"])
@jwt_required()
def list_my_bonuses():
    """
    GET /api/v1/trade/my-bonuses

    Returns all bonus credits for the authenticated user, newest first.
    Includes signup bonuses and referral bonuses.
    """
    user_id = get_jwt_identity()

    bonuses = (
        BonusTransaction.query
        .filter_by(user_id=user_id)
        .order_by(BonusTransaction.created_at.desc())
        .all()
    )

    return success_response(
        "Bonuses fetched",
        {"bonuses": [b.to_dict() for b in bonuses]}
    )