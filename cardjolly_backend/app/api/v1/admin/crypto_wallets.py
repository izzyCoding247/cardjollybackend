# NEW FILE — Phase 5.4
# Admin endpoints for managing admin crypto receiving wallets and their rates.
# Fully standalone — no dependency on SupportedCryptoPlatform.
#
# Endpoints:
#   Admin Crypto Wallets:
#     GET    /api/v1/admin/crypto-wallets
#     POST   /api/v1/admin/crypto-wallets          multipart/form-data
#     PATCH  /api/v1/admin/crypto-wallets/<id>     JSON
#     PATCH  /api/v1/admin/crypto-wallets/<id>/logo
#     PATCH  /api/v1/admin/crypto-wallets/<id>/qr-code
#     DELETE /api/v1/admin/crypto-wallets/<id>
#
#   Admin Crypto Wallet Rates:
#     GET    /api/v1/admin/crypto-wallet-rates
#     POST   /api/v1/admin/crypto-wallet-rates
#     PATCH  /api/v1/admin/crypto-wallet-rates/<id>
#     DELETE /api/v1/admin/crypto-wallet-rates/<id>

import uuid
from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity

from app.extensions import db
from app.models import (
    AdminCryptoWallet,
    AdminCryptoWalletRate,
    PlatformSettings,
    User,
)
from app.utils.responses import (
    success_response,
    error_response,
    validation_error_response,
    server_error_response,
)

crypto_wallets_bp = Blueprint(
    "admin_crypto_wallets",
    __name__,
    url_prefix="/api/v1/admin"
)


# ─── Helpers ──────────────────────────────────────────────────────────────────

def is_admin(user):
    """Returns True if the user has admin or sub_admin role."""
    return user.role in ("admin", "sub_admin")


def get_platform_margin():
    """Returns the default margin percentage from PlatformSettings."""
    settings = PlatformSettings.get_settings()
    return float(settings.default_margin_percentage)


# ─── Validation ───────────────────────────────────────────────────────────────

def validate_crypto_wallet(data, existing_id=None):
    """
    Validates POST/PATCH body for an admin crypto wallet.
    existing_id passed on PATCH to allow same combo to stay.

    Returns (is_valid, errors_dict).
    """
    errors = {}

    name = data.get("name", "").strip()
    symbol = data.get("symbol", "").strip().upper()
    wallet_address = data.get("wallet_address", "").strip()
    network = data.get("network", "").strip()
    label = data.get("label", "").strip() if data.get("label") else ""

    # name
    if "name" in data:
        if not name:
            errors["name"] = "Crypto name is required (e.g. Bitcoin, USDT TRC20)"
        elif len(name) > 100:
            errors["name"] = "Name must be 100 characters or less"

    # symbol
    if "symbol" in data:
        if not symbol:
            errors["symbol"] = "Symbol is required (e.g. BTC, USDT, ETH)"
        elif len(symbol) > 20:
            errors["symbol"] = "Symbol must be 20 characters or less"

    # wallet_address
    if "wallet_address" in data:
        if not wallet_address:
            errors["wallet_address"] = "Wallet address is required"
        elif len(wallet_address) > 200:
            errors["wallet_address"] = (
                "Wallet address must be 200 characters or less"
            )

    # network
    if "network" in data:
        if not network:
            errors["network"] = (
                "Network is required (e.g. BTC, TRC20, ERC20, BEP20)"
            )
        elif len(network) > 30:
            errors["network"] = "Network must be 30 characters or less"

    # label — optional
    if "label" in data and label:
        if len(label) > 100:
            errors["label"] = "Label must be 100 characters or less"

    # Duplicate check — same name+network cannot exist twice
    if (
        "name" in data
        and "network" in data
        and not errors.get("name")
        and not errors.get("network")
    ):
        query = AdminCryptoWallet.query.filter_by(
            name=name,
            network=network,
        )
        if existing_id:
            query = query.filter(AdminCryptoWallet.id != existing_id)
        if query.first():
            errors["name"] = (
                f"A wallet for {name} on {network} already exists"
            )

    # Withdrawal fields — all optional
    if "withdrawal_enabled" in data:
        if not isinstance(data["withdrawal_enabled"], bool):
            errors["withdrawal_enabled"] = "Must be true or false"

    if "withdrawal_rate_ngn_per_usd" in data and data["withdrawal_rate_ngn_per_usd"] is not None:
        try:
            v = float(data["withdrawal_rate_ngn_per_usd"])
            if v <= 0:
                errors["withdrawal_rate_ngn_per_usd"] = "Must be greater than 0"
        except (TypeError, ValueError):
            errors["withdrawal_rate_ngn_per_usd"] = "Must be a valid number"

    if "withdrawal_gas_fee_usd" in data and data["withdrawal_gas_fee_usd"] is not None:
        try:
            v = float(data["withdrawal_gas_fee_usd"])
            if v < 0:
                errors["withdrawal_gas_fee_usd"] = "Must be 0 or greater"
        except (TypeError, ValueError):
            errors["withdrawal_gas_fee_usd"] = "Must be a valid number"

    if "min_withdrawal_usd" in data and data["min_withdrawal_usd"] is not None:
        try:
            v = float(data["min_withdrawal_usd"])
            if v < 0:
                errors["min_withdrawal_usd"] = "Must be 0 or greater"
        except (TypeError, ValueError):
            errors["min_withdrawal_usd"] = "Must be a valid number"

    return len(errors) == 0, errors


def validate_crypto_wallet_rate(data, existing_id=None):
    """
    Validates POST/PATCH body for an admin crypto wallet rate.
    existing_id passed on PATCH to skip the duplicate check for this row.

    Returns (is_valid, errors_dict).
    """
    errors = {}

    wallet_id = data.get("admin_crypto_wallet_id", "").strip()
    market_rate = data.get("market_rate_per_unit")
    margin = data.get("margin_percentage")
    min_amt = data.get("min_amount_usd")
    max_amt = data.get("max_amount_usd")

    # admin_crypto_wallet_id
    if "admin_crypto_wallet_id" in data:
        if not wallet_id:
            errors["admin_crypto_wallet_id"] = "Crypto wallet is required"
        else:
            wallet = AdminCryptoWallet.query.get(wallet_id)
            if not wallet:
                errors["admin_crypto_wallet_id"] = "Crypto wallet not found"

    # market_rate_per_unit
    if "market_rate_per_unit" in data:
        try:
            if float(market_rate) <= 0:
                errors["market_rate_per_unit"] = (
                    "Rate must be greater than 0"
                )
        except (TypeError, ValueError):
            errors["market_rate_per_unit"] = (
                "Rate must be a valid number"
            )

    # margin_percentage — optional, send null to clear
    if margin is not None:
        try:
            m = float(margin)
            if not (0 <= m <= 100):
                errors["margin_percentage"] = (
                    "Margin must be between 0 and 100"
                )
        except (TypeError, ValueError):
            errors["margin_percentage"] = "Margin must be a valid number"

    # min_amount_usd
    if min_amt is not None:
        try:
            if float(min_amt) <= 0:
                errors["min_amount_usd"] = (
                    "Min amount must be greater than 0"
                )
        except (TypeError, ValueError):
            errors["min_amount_usd"] = "Min amount must be a valid number"

    # max_amount_usd
    if max_amt is not None:
        try:
            max_f = float(max_amt)
            min_f = float(min_amt) if min_amt is not None else 1.0
            if max_f <= 0:
                errors["max_amount_usd"] = (
                    "Max amount must be greater than 0"
                )
            elif max_f <= min_f:
                errors["max_amount_usd"] = (
                    "Max amount must be greater than min amount"
                )
        except (TypeError, ValueError):
            errors["max_amount_usd"] = "Max amount must be a valid number"

    # Duplicate check — only one rate allowed per wallet
    if (
        "admin_crypto_wallet_id" in data
        and not errors.get("admin_crypto_wallet_id")
    ):
        query = AdminCryptoWalletRate.query.filter_by(
            admin_crypto_wallet_id=wallet_id
        )
        if existing_id:
            query = query.filter(AdminCryptoWalletRate.id != existing_id)
        if query.first():
            errors["admin_crypto_wallet_id"] = (
                "A rate already exists for this wallet. "
                "Edit the existing rate instead."
            )

    return len(errors) == 0, errors


# ==============================================================================
# ADMIN CRYPTO WALLETS
# ==============================================================================

@crypto_wallets_bp.route("/crypto-wallets", methods=["GET"])
@jwt_required()
def list_crypto_wallets():
    """
    GET /api/v1/admin/crypto-wallets
    Returns all admin crypto wallets (active + inactive).

    Query params:
      ?include_rates=true  — embed the rate object on each wallet (default false)
      ?active_only=true    — only active wallets (default false)
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        include_rates = (
            request.args.get("include_rates", "false").lower() == "true"
        )
        active_only = (
            request.args.get("active_only", "false").lower() == "true"
        )

        query = AdminCryptoWallet.query
        if active_only:
            query = query.filter_by(is_active=True)

        wallets = query.order_by(
            AdminCryptoWallet.name.asc(),
            AdminCryptoWallet.network.asc()
        ).all()

        platform_default = get_platform_margin()

        result = []
        for wallet in wallets:
            data = wallet.to_dict(admin=True)
            rate = wallet.rates.first()
            data["has_rate"] = rate is not None
            if include_rates:
                data["rate"] = rate.to_dict(
                    platform_default=platform_default,
                    admin=True
                ) if rate else None
            result.append(data)

        return success_response(
            "Crypto wallets fetched",
            {"wallets": result, "total": len(result)}
        )

    except Exception:
        return server_error_response()


@crypto_wallets_bp.route("/crypto-wallets", methods=["POST"])
@jwt_required()
def create_crypto_wallet():
    """
    POST /api/v1/admin/crypto-wallets
    Creates a new admin crypto receiving wallet.

    Content-Type: multipart/form-data
    Body:
      name            string  required  e.g. "Bitcoin", "USDT TRC20"
      symbol          string  required  e.g. "BTC", "USDT", "ETH"
      wallet_address  string  required  e.g. "bc1qxxxxxxxxxxxxxxxxxx"
      network         string  required  e.g. "BTC", "TRC20", "ERC20"
      label           string  optional  admin-only note
      logo            file    optional  JPEG/PNG/WebP, max 5MB
      qr_code         file    optional  JPEG/PNG/WebP, max 5MB

    Why multipart/form-data:
      Allows logo and QR code to be uploaded together with the
      text fields in one request — same pattern as BankCategory.
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        def _form_float(key):
            v = request.form.get(key)
            if v is None or v.strip() == "":
                return None
            try:
                return float(v)
            except (TypeError, ValueError):
                return None

        def _form_bool(key, default=False):
            v = request.form.get(key, "").strip().lower()
            if v in ("true", "1", "yes"):
                return True
            if v in ("false", "0", "no"):
                return False
            return default

        data = {
            "name":                      request.form.get("name", "").strip(),
            "symbol":                    request.form.get("symbol", "").strip().upper(),
            "wallet_address":            request.form.get("wallet_address", "").strip(),
            "network":                   request.form.get("network", "").strip(),
            "label":                     request.form.get("label", "").strip() or None,
            "withdrawal_enabled":        _form_bool("withdrawal_enabled", False),
            "withdrawal_rate_ngn_per_usd": _form_float("withdrawal_rate_ngn_per_usd"),
            "withdrawal_gas_fee_usd":    _form_float("withdrawal_gas_fee_usd"),
            "min_withdrawal_usd":        _form_float("min_withdrawal_usd"),
        }

        # Validate text fields before touching Cloudinary
        is_valid, errors = validate_crypto_wallet(data)
        if not is_valid:
            return validation_error_response(errors)

        wallet_id = str(uuid.uuid4())
        logo_url = None
        qr_code_url = None

        from app.services.cloudinary_service import (
            validate_image_file,
            upload_crypto_wallet_logo,
            upload_crypto_wallet_qr,
        )

        # Handle optional logo upload
        logo_file = request.files.get("logo")
        if logo_file and logo_file.filename != "":
            is_valid_file, file_error = validate_image_file(logo_file)
            if not is_valid_file:
                return error_response(f"Logo: {file_error}", 400)
            url, _, upload_error = upload_crypto_wallet_logo(
                logo_file, wallet_id
            )
            if upload_error:
                return error_response(
                    f"Logo upload failed: {upload_error}", 500
                )
            logo_url = url

        # Handle optional QR code upload
        qr_file = request.files.get("qr_code")
        if qr_file and qr_file.filename != "":
            is_valid_file, file_error = validate_image_file(qr_file)
            if not is_valid_file:
                return error_response(f"QR code: {file_error}", 400)
            url, _, upload_error = upload_crypto_wallet_qr(
                qr_file, wallet_id
            )
            if upload_error:
                return error_response(
                    f"QR code upload failed: {upload_error}", 500
                )
            qr_code_url = url

        wallet = AdminCryptoWallet(
            id=wallet_id,
            name=data["name"],
            symbol=data["symbol"],
            wallet_address=data["wallet_address"],
            network=data["network"],
            label=data["label"],
            logo_url=logo_url,
            qr_code_url=qr_code_url,
            withdrawal_enabled=data.get("withdrawal_enabled", False),
            withdrawal_rate_ngn_per_usd=data.get("withdrawal_rate_ngn_per_usd"),
            withdrawal_gas_fee_usd=data.get("withdrawal_gas_fee_usd"),
            min_withdrawal_usd=data.get("min_withdrawal_usd"),
        )
        db.session.add(wallet)
        db.session.commit()

        return success_response(
            f"{data['name']} wallet added successfully",
            {"wallet": wallet.to_dict(admin=True)},
            201
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@crypto_wallets_bp.route(
    "/crypto-wallets/<string:wallet_id>", methods=["PATCH"]
)
@jwt_required()
def update_crypto_wallet(wallet_id):
    """
    PATCH /api/v1/admin/crypto-wallets/<id>
    Edit any text field or toggle is_active.
    Only fields sent in the body are changed.
    For image updates use /logo and /qr-code sub-endpoints.

    Body (raw JSON, all optional):
      name            string
      symbol          string
      wallet_address  string
      network         string
      label           string  (send "" to clear)
      is_active       bool
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        wallet = AdminCryptoWallet.query.get(wallet_id)
        if not wallet:
            return error_response("Crypto wallet not found", 404)

        data = request.get_json() or {}
        if not data:
            return error_response("No fields provided to update", 400)

        is_valid, errors = validate_crypto_wallet(
            data, existing_id=wallet_id
        )
        if not is_valid:
            return validation_error_response(errors)

        if "name" in data:
            wallet.name = data["name"].strip()
        if "symbol" in data:
            wallet.symbol = data["symbol"].strip().upper()
        if "wallet_address" in data:
            wallet.wallet_address = data["wallet_address"].strip()
        if "network" in data:
            wallet.network = data["network"].strip()
        if "label" in data:
            wallet.label = data["label"].strip() if data["label"] else None
        if "is_active" in data:
            if not isinstance(data["is_active"], bool):
                return error_response("is_active must be true or false", 400)
            wallet.is_active = data["is_active"]

        # Withdrawal fields
        if "withdrawal_enabled" in data:
            if not isinstance(data["withdrawal_enabled"], bool):
                return error_response("withdrawal_enabled must be true or false", 400)
            wallet.withdrawal_enabled = data["withdrawal_enabled"]

        if "withdrawal_rate_ngn_per_usd" in data:
            wallet.withdrawal_rate_ngn_per_usd = (
                float(data["withdrawal_rate_ngn_per_usd"])
                if data["withdrawal_rate_ngn_per_usd"] is not None else None
            )

        if "withdrawal_gas_fee_usd" in data:
            wallet.withdrawal_gas_fee_usd = (
                float(data["withdrawal_gas_fee_usd"])
                if data["withdrawal_gas_fee_usd"] is not None else None
            )

        if "min_withdrawal_usd" in data:
            wallet.min_withdrawal_usd = (
                float(data["min_withdrawal_usd"])
                if data["min_withdrawal_usd"] is not None else None
            )

        db.session.commit()

        return success_response(
            "Crypto wallet updated successfully",
            {"wallet": wallet.to_dict(admin=True)}
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@crypto_wallets_bp.route(
    "/crypto-wallets/<string:wallet_id>/logo", methods=["PATCH"]
)
@jwt_required()
def upload_crypto_wallet_logo_endpoint(wallet_id):
    """
    PATCH /api/v1/admin/crypto-wallets/<id>/logo
    Upload or replace the crypto logo image.

    Content-Type: multipart/form-data
    Body:
      logo   file   required   JPEG, PNG or WebP, max 5MB
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        wallet = AdminCryptoWallet.query.get(wallet_id)
        if not wallet:
            return error_response("Crypto wallet not found", 404)

        file = request.files.get("logo")

        from app.services.cloudinary_service import (
            validate_image_file,
            upload_crypto_wallet_logo,
        )

        is_valid, error_msg = validate_image_file(file)
        if not is_valid:
            return error_response(error_msg, 400)

        url, _, upload_error = upload_crypto_wallet_logo(file, wallet_id)
        if upload_error:
            return error_response(
                f"Logo upload failed: {upload_error}", 500
            )

        wallet.logo_url = url
        db.session.commit()

        return success_response(
            "Logo uploaded successfully",
            {"wallet": wallet.to_dict(admin=True)}
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@crypto_wallets_bp.route(
    "/crypto-wallets/<string:wallet_id>/qr-code", methods=["PATCH"]
)
@jwt_required()
def upload_crypto_wallet_qr_endpoint(wallet_id):
    """
    PATCH /api/v1/admin/crypto-wallets/<id>/qr-code
    Upload or replace the QR code image shown to users
    when they are about to send crypto.

    Content-Type: multipart/form-data
    Body:
      qr_code   file   required   JPEG, PNG or WebP, max 5MB
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        wallet = AdminCryptoWallet.query.get(wallet_id)
        if not wallet:
            return error_response("Crypto wallet not found", 404)

        file = request.files.get("qr_code")

        from app.services.cloudinary_service import (
            validate_image_file,
            upload_crypto_wallet_qr,
        )

        is_valid, error_msg = validate_image_file(file)
        if not is_valid:
            return error_response(error_msg, 400)

        url, _, upload_error = upload_crypto_wallet_qr(file, wallet_id)
        if upload_error:
            return error_response(
                f"QR code upload failed: {upload_error}", 500
            )

        wallet.qr_code_url = url
        db.session.commit()

        return success_response(
            "QR code uploaded successfully",
            {"wallet": wallet.to_dict(admin=True)}
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@crypto_wallets_bp.route(
    "/crypto-wallets/<string:wallet_id>", methods=["DELETE"]
)
@jwt_required()
def delete_crypto_wallet(wallet_id):
    """
    DELETE /api/v1/admin/crypto-wallets/<id>
    Deletes a crypto wallet and its rate (cascade).

    Blocked if any approved/completed transactions are linked.
    Admin should deactivate instead in that case.
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        wallet = AdminCryptoWallet.query.get(wallet_id)
        if not wallet:
            return error_response("Crypto wallet not found", 404)

        # Safety check — block if live transactions exist
        from app.models import Transaction
        live_count = Transaction.query.filter(
            Transaction.admin_crypto_wallet_id == wallet_id,
            Transaction.status.in_(["approved", "completed"])
        ).count()

        if live_count > 0:
            return error_response(
                f"Cannot delete this wallet — {live_count} approved or "
                "completed transaction(s) are linked to it. "
                "Deactivate it instead.",
                409
            )

        name = wallet.name
        network = wallet.network
        db.session.delete(wallet)
        db.session.commit()

        return success_response(
            f"{name} ({network}) wallet deleted successfully"
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


# ==============================================================================
# ADMIN CRYPTO WALLET RATES
# ==============================================================================

@crypto_wallets_bp.route("/crypto-wallet-rates", methods=["GET"])
@jwt_required()
def list_crypto_wallet_rates():
    """
    GET /api/v1/admin/crypto-wallet-rates
    Returns all crypto wallet rates (active + inactive).

    Query params:
      ?admin_crypto_wallet_id=xxx  — filter by one wallet (optional)
      ?active_only=true            — only active rates (default false)
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        wallet_filter = request.args.get("admin_crypto_wallet_id")
        active_only = (
            request.args.get("active_only", "false").lower() == "true"
        )

        query = AdminCryptoWalletRate.query

        if wallet_filter:
            if not AdminCryptoWallet.query.get(wallet_filter):
                return error_response("Crypto wallet not found", 404)
            query = query.filter_by(admin_crypto_wallet_id=wallet_filter)

        if active_only:
            query = query.filter_by(is_active=True)

        rates = query.order_by(
            AdminCryptoWalletRate.admin_crypto_wallet_id.asc()
        ).all()

        platform_default = get_platform_margin()

        return success_response(
            "Crypto wallet rates fetched",
            {
                "rates": [
                    r.to_dict(platform_default=platform_default, admin=True)
                    for r in rates
                ],
                "total": len(rates)
            }
        )

    except Exception:
        return server_error_response()


@crypto_wallets_bp.route("/crypto-wallet-rates", methods=["POST"])
@jwt_required()
def create_crypto_wallet_rate():
    """
    POST /api/v1/admin/crypto-wallet-rates
    Creates a rate for a crypto wallet.
    Each wallet can only have one rate row.

    Body (raw JSON):
      admin_crypto_wallet_id  string   required
      market_rate_per_unit    number   required  NGN per 1 unit of the crypto
                                                 e.g. 95000000 for BTC
                                                 e.g. 1550 for USDT
      margin_percentage       number   optional  deducted from user rate if set
      min_amount_usd          number   optional  default 1.00
      max_amount_usd          number   optional
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        data = request.get_json() or {}

        required = ["admin_crypto_wallet_id", "market_rate_per_unit"]
        missing = [f for f in required if f not in data]
        if missing:
            return validation_error_response(
                {f: "This field is required" for f in missing}
            )

        is_valid, errors = validate_crypto_wallet_rate(data)
        if not is_valid:
            return validation_error_response(errors)

        rate = AdminCryptoWalletRate(
            id=str(uuid.uuid4()),
            admin_crypto_wallet_id=data["admin_crypto_wallet_id"].strip(),
            market_rate_per_unit=float(data["market_rate_per_unit"]),
            margin_percentage=(
                float(data["margin_percentage"])
                if data.get("margin_percentage") is not None
                else None
            ),
            min_amount_usd=float(data.get("min_amount_usd", 1.00)),
            max_amount_usd=(
                float(data["max_amount_usd"])
                if data.get("max_amount_usd") is not None
                else None
            ),
        )

        db.session.add(rate)
        db.session.commit()

        from app.services.sse_service import broadcast_all
        broadcast_all("rates_updated", {"category": "crypto"})

        platform_default = get_platform_margin()

        return success_response(
            "Rate added successfully",
            {
                "rate": rate.to_dict(
                    platform_default=platform_default,
                    admin=True
                )
            },
            201
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@crypto_wallets_bp.route(
    "/crypto-wallet-rates/<string:rate_id>", methods=["PATCH"]
)
@jwt_required()
def update_crypto_wallet_rate(rate_id):
    """
    PATCH /api/v1/admin/crypto-wallet-rates/<id>
    Update any field on a rate. Only sent fields are changed.
    Send null for margin_percentage to clear it back to no deduction.

    Body (raw JSON, all optional):
      market_rate_per_unit    number
      margin_percentage       number  (null to clear)
      min_amount_usd          number
      max_amount_usd          number  (null to remove limit)
      is_active               bool
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        rate = AdminCryptoWalletRate.query.get(rate_id)
        if not rate:
            return error_response("Rate not found", 404)

        data = request.get_json() or {}
        if not data:
            return error_response("No fields provided to update", 400)

        is_valid, errors = validate_crypto_wallet_rate(
            data, existing_id=rate_id
        )
        if not is_valid:
            return validation_error_response(errors)

        if "market_rate_per_unit" in data:
            rate.previous_market_rate_per_unit = rate.market_rate_per_unit
            rate.market_rate_per_unit = float(data["market_rate_per_unit"])

        if "margin_percentage" in data:
            # null clears the override → 0% deduction (Option A)
            rate.margin_percentage = (
                float(data["margin_percentage"])
                if data["margin_percentage"] is not None
                else None
            )

        if "min_amount_usd" in data:
            rate.min_amount_usd = float(data["min_amount_usd"])

        if "max_amount_usd" in data:
            rate.max_amount_usd = (
                float(data["max_amount_usd"])
                if data["max_amount_usd"] is not None
                else None
            )

        if "is_active" in data:
            if not isinstance(data["is_active"], bool):
                return error_response("is_active must be true or false", 400)
            rate.is_active = data["is_active"]

        db.session.commit()

        from app.services.sse_service import broadcast_all
        broadcast_all("rates_updated", {"category": "crypto"})

        platform_default = get_platform_margin()

        return success_response(
            "Rate updated successfully",
            {
                "rate": rate.to_dict(
                    platform_default=platform_default,
                    admin=True
                )
            }
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@crypto_wallets_bp.route(
    "/crypto-wallet-rates/<string:rate_id>", methods=["DELETE"]
)
@jwt_required()
def delete_crypto_wallet_rate(rate_id):
    """
    DELETE /api/v1/admin/crypto-wallet-rates/<id>
    Deletes a single rate row.

    Blocked if any approved/completed transactions used this wallet.
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        rate = AdminCryptoWalletRate.query.get(rate_id)
        if not rate:
            return error_response("Rate not found", 404)

        from app.models import Transaction
        live_count = Transaction.query.filter(
            Transaction.admin_crypto_wallet_id == rate.admin_crypto_wallet_id,
            Transaction.status.in_(["approved", "completed"])
        ).count()

        if live_count > 0:
            return error_response(
                f"Cannot delete this rate — {live_count} approved or "
                "completed transaction(s) used this wallet. "
                "Deactivate it instead.",
                409
            )

        db.session.delete(rate)
        db.session.commit()

        return success_response("Rate deleted successfully")

    except Exception:
        db.session.rollback()
        return server_error_response()