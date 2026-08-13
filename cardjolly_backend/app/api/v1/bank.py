import uuid
from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity

from app.extensions import db
from app.models import BankAccount, SupportedBank, SupportedCryptoPlatform, User
from app.utils.auth_helpers import get_current_user
from app.utils.validators import check_name_match
from app.utils.responses import (
    success_response,
    error_response,
    validation_error_response,
    server_error_response,
)

bank_bp = Blueprint("bank", __name__)

# Maximum number of accounts (bank + crypto combined) per user
MAX_ACCOUNTS_PER_USER = 10

# Networks supported for wallet-address-based crypto withdrawals
SUPPORTED_NETWORKS = ("BTC", "TRC20", "ERC20")


# ======================================================================
# POST /api/v1/bank/accounts
# ======================================================================
@bank_bp.route("/accounts", methods=["POST"])
@jwt_required()
def add_bank_account():
    """
    Save a new bank account or crypto account for withdrawals.

    The user must have their first_name and last_name set on
    their profile before they can add any account. This is
    intentional — we do not enforce it at registration to keep
    signup seamless, but we do enforce it here because money
    is involved and the name is needed for verification.

    ---

    BANK ACCOUNT — expected JSON body:
    {
        "account_type":   "bank",
        "bank_id":        "<id from supported banks list>",
        "account_number": "0123456789",
        "account_name":   "John Doe",
        "label":          "My GTBank"    <-- optional
    }

    The bank_id must be the id of an active bank from:
      GET /api/v1/bank/supported-banks

    The account_name is checked against the user's profile
    first_name + last_name using a loose word match:
      - Match found  → name_verified=True,  is_approved=True
      - No match     → name_verified=False, is_approved=False
                       Account saved but flagged for admin review
                       User is told their account is pending review

    ---

    CRYPTO ACCOUNT (platform with Pay ID e.g. Binance, Bybit):
    {
        "account_type":       "crypto",
        "crypto_platform_id": "<id from supported platforms list>",
        "payment_id":         "123456789",
        "label":              "My Binance"    <-- optional
    }

    CRYPTO ACCOUNT (platform without Pay ID e.g. Trust Wallet):
    {
        "account_type":       "crypto",
        "crypto_platform_id": "<id from supported platforms list>",
        "wallet_address":     "TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE",
        "network":            "TRC20",
        "label":              "My Trust Wallet"    <-- optional
    }

    Supported networks: BTC, TRC20, ERC20

    The crypto_platform_id must be the id of an active platform from:
      GET /api/v1/bank/supported-crypto-platforms

    Whether to send payment_id or wallet_address+network depends
    on the has_pay_id field returned by the platforms list endpoint.
    The frontend should use that field to decide which form to show.

    Crypto accounts are auto-approved — there is no name to verify.

    ---

    DEFAULT ACCOUNT LOGIC:
    The very first account a user saves becomes their default
    automatically. Every account after that is not default unless
    they explicitly change it via the set-default endpoint.
    """

    # ------------------------------------------------------------------
    # 1. Authenticate the user
    # ------------------------------------------------------------------
    user, err = get_current_user()
    if err:
        return err

    # ------------------------------------------------------------------
    # 2. Enforce profile name requirement
    #    Both first_name and last_name must be set.
    #    We check this before reading the request body because
    #    there is no point validating anything else if this fails.
    # ------------------------------------------------------------------
    if not user.first_name or not user.last_name:
        return error_response(
            "Please update your profile with your full legal name "
            "before adding a bank account.",
            status_code=400
        )

    # ------------------------------------------------------------------
    # 3. Parse request body
    # ------------------------------------------------------------------
    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON")

    # ------------------------------------------------------------------
    # 4. Validate account_type — must be provided first because
    #    all further validation depends on it
    # ------------------------------------------------------------------
    account_type = (data.get("account_type") or "").strip().lower()
    if account_type not in ("bank", "crypto"):
        return validation_error_response({
            "account_type": "account_type must be 'bank' or 'crypto'"
        })

    # ------------------------------------------------------------------
    # 5. Check account limit
    # ------------------------------------------------------------------
    existing_count = BankAccount.query.filter_by(user_id=user.id).count()
    if existing_count >= MAX_ACCOUNTS_PER_USER:
        return error_response(
            f"You can save a maximum of {MAX_ACCOUNTS_PER_USER} accounts. "
            f"Please delete an existing account before adding a new one."
        )

    # ------------------------------------------------------------------
    # 6. Validate the optional label field
    #    We do this once here since it applies to both account types
    # ------------------------------------------------------------------
    label = (data.get("label") or "").strip() or None
    if label and len(label) > 100:
        return validation_error_response({
            "label": "Label must be 100 characters or less"
        })

    # First account saved becomes default automatically
    is_first_account = existing_count == 0

    # ==================================================================
    # BANK ACCOUNT FLOW
    # ==================================================================
    if account_type == "bank":

        # --------------------------------------------------------------
        # Collect and validate all bank-specific fields
        # We collect ALL errors before returning so the user sees
        # every problem at once, not one at a time
        # --------------------------------------------------------------
        errors = {}

        bank_id = (data.get("bank_id") or "").strip()
        account_number = (data.get("account_number") or "").strip()
        account_name = (data.get("account_name") or "").strip()

        # bank_id
        if not bank_id:
            errors["bank_id"] = "Please select a bank"

        # account_number
        if not account_number:
            errors["account_number"] = "Account number is required"
        elif not account_number.isdigit():
            errors["account_number"] = "Account number must contain digits only"
        elif len(account_number) != 10:
            errors["account_number"] = "Account number must be exactly 10 digits"

        # account_name
        if not account_name:
            errors["account_name"] = "Account name is required"
        elif len(account_name) > 100:
            errors["account_name"] = "Account name must be 100 characters or less"

        if errors:
            return validation_error_response(errors)

        # --------------------------------------------------------------
        # Confirm the selected bank exists and is currently active.
        # We query by both id AND is_active=True so that a deactivated
        # bank cannot be submitted even if the user somehow has its id.
        # --------------------------------------------------------------
        bank = SupportedBank.query.filter_by(
            id=bank_id,
            is_active=True
        ).first()

        if not bank:
            return validation_error_response({
                "bank_id": (
                    "The selected bank is not available. "
                    "Please choose from the supported banks list."
                )
            })

        # --------------------------------------------------------------
        # Name verification — loose word match between account_name
        # and the user's profile first_name + last_name
        # --------------------------------------------------------------
        name_matched = check_name_match(
            account_name,
            user.first_name,
            user.last_name
        )

        # Both flags are set together — if name matches, account is
        # immediately usable. If not, both are False and admin must
        # review before the account can be used for withdrawals.
        name_verified = name_matched
        is_approved = name_matched

        # --------------------------------------------------------------
        # Save the bank account
        # --------------------------------------------------------------
        try:
            account = BankAccount(
                id=str(uuid.uuid4()),
                user_id=user.id,
                account_type="bank",
                bank_id=bank_id,
                account_number=account_number,
                account_name=account_name,
                label=label,
                is_default=is_first_account,
                name_verified=name_verified,
                is_approved=is_approved,
            )
            db.session.add(account)
            db.session.commit()

        except Exception:
            db.session.rollback()
            return server_error_response()

        # --------------------------------------------------------------
        # Return appropriate message based on name verification result
        # --------------------------------------------------------------
        if name_verified:
            message = "Bank account saved successfully."
        else:
            message = (
                "Bank account saved but is pending review. "
                "The account name does not closely match your profile name. "
                "An admin will review and approve it shortly before "
                "you can use it for withdrawals."
            )

        return success_response(
            message,
            {"account": account.to_dict()},
            status_code=201
        )

    # ==================================================================
    # CRYPTO ACCOUNT FLOW
    # ==================================================================
    if account_type == "crypto":

        # --------------------------------------------------------------
        # Step 1 — Validate crypto_platform_id is provided
        # We do this before fetching the platform so we can return
        # a clean error if it is missing entirely
        # --------------------------------------------------------------
        errors = {}

        crypto_platform_id = (data.get("crypto_platform_id") or "").strip()

        if not crypto_platform_id:
            errors["crypto_platform_id"] = "Please select a crypto platform"

        if errors:
            return validation_error_response(errors)

        # --------------------------------------------------------------
        # Step 2 — Confirm the platform exists and is active
        # --------------------------------------------------------------
        platform = SupportedCryptoPlatform.query.filter_by(
            id=crypto_platform_id,
            is_active=True
        ).first()

        if not platform:
            return validation_error_response({
                "crypto_platform_id": (
                    "The selected platform is not available. "
                    "Please choose from the supported crypto platforms list."
                )
            })

        # --------------------------------------------------------------
        # Step 3 — Validate the remaining fields based on whether
        # this platform uses Pay ID or wallet address.
        # We read has_pay_id from the platform record itself —
        # the user cannot override this, it is always driven by
        # what the admin configured for that platform.
        # --------------------------------------------------------------
        payment_id = (data.get("payment_id") or "").strip() or None
        wallet_address = (data.get("wallet_address") or "").strip() or None
        network = (data.get("network") or "").strip().upper() or None

        if platform.has_pay_id:
            # This platform uses Pay ID (e.g. Binance, Bybit)
            # wallet_address and network are not needed and ignored
            if not payment_id:
                errors["payment_id"] = (
                    f"{platform.name} uses a Pay ID. "
                    f"Please enter your {platform.name} Pay ID."
                )
            elif len(payment_id) > 100:
                errors["payment_id"] = "Pay ID is too long"

        else:
            # This platform uses wallet address (e.g. Trust Wallet)
            # payment_id is not needed and ignored
            if not wallet_address:
                errors["wallet_address"] = "Wallet address is required"
            elif len(wallet_address) < 10:
                errors["wallet_address"] = "Wallet address is too short"
            elif len(wallet_address) > 200:
                errors["wallet_address"] = "Wallet address is too long"

            if not network:
                errors["network"] = "Please select a network"
            elif network not in SUPPORTED_NETWORKS:
                errors["network"] = (
                    f"Supported networks are: {', '.join(SUPPORTED_NETWORKS)}"
                )

        if errors:
            return validation_error_response(errors)

        # --------------------------------------------------------------
        # Step 4 — Save the crypto account
        # Crypto accounts are always auto-approved.
        # There is no name to verify for crypto — the wallet address
        # or Pay ID belongs to whoever controls it and we cannot
        # verify ownership programmatically.
        # --------------------------------------------------------------
        try:
            account = BankAccount(
                id=str(uuid.uuid4()),
                user_id=user.id,
                account_type="crypto",
                crypto_platform_id=crypto_platform_id,
                # Only one of these will be set depending on has_pay_id
                payment_id=payment_id if platform.has_pay_id else None,
                wallet_address=wallet_address if not platform.has_pay_id else None,
                network=network if not platform.has_pay_id else None,
                label=label,
                is_default=is_first_account,
                name_verified=True,
                is_approved=True,
            )
            db.session.add(account)
            db.session.commit()

        except Exception:
            db.session.rollback()
            return server_error_response()

        return success_response(
            "Crypto account saved successfully.",
            {"account": account.to_dict()},
            status_code=201
        )

# ======================================================================
# GET /api/v1/bank/accounts
# ======================================================================
@bank_bp.route("/accounts", methods=["GET"])
@jwt_required()
def list_bank_accounts():
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return error_response("User not found", 404)

    accounts = (
        BankAccount.query
        .filter_by(user_id=user.id)
        .order_by(BankAccount.is_default.desc(), BankAccount.created_at.asc())
        .all()
    )

    return success_response(
        "Bank accounts retrieved successfully",
        {
            "accounts": [account.to_dict() for account in accounts],
            "total": len(accounts)
        }
    )


@bank_bp.route("/accounts/<account_id>/set-default", methods=["PATCH"])
@jwt_required()
def set_default_bank_account(account_id):
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return error_response("User not found", 404)

    # Find the account and make sure it belongs to this user
    account = BankAccount.query.filter_by(id=account_id, user_id=user.id).first()

    if not account:
        return error_response("Account not found", 404)

    if not account.is_approved:
        return error_response("This account is pending admin approval and cannot be set as default", 403)

    if account.is_default:
        return success_response("This account is already your default", {"account": account.to_dict()})

    # Unset all other defaults for this user first
    BankAccount.query.filter_by(user_id=user.id, is_default=True).update({"is_default": False})

    # Set this one as default
    account.is_default = True

    try:
        db.session.commit()
        account = BankAccount.query.get(account.id)
        return success_response("Default account updated successfully", {"account": account.to_dict()})
    except Exception as e:
        print("SET DEFAULT ERROR:", e)
        db.session.rollback()
        return server_error_response()



@bank_bp.route("/accounts/<account_id>", methods=["DELETE"])
@jwt_required()
def delete_bank_account(account_id):
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return error_response("User not found", 404)

    account = BankAccount.query.filter_by(id=account_id, user_id=user.id).first()

    if not account:
        return error_response("Account not found", 404)

    all_accounts = BankAccount.query.filter_by(user_id=user.id).all()

    # Prevent deleting the only account if it is the default
    if len(all_accounts) == 1 and account.is_default:
        return error_response(
            "You cannot delete your only saved account. Add another account first before removing this one.",
            400
        )

    try:
        # If deleting the default, promote the oldest remaining account
        if account.is_default:
            next_account = (
                BankAccount.query
                .filter(BankAccount.user_id == user.id, BankAccount.id != account.id)
                .order_by(BankAccount.created_at.asc())
                .first()
            )
            if next_account:
                next_account.is_default = True

        db.session.delete(account)
        db.session.commit()
        return success_response("Account deleted successfully", {})

    except Exception as e:
        print("DELETE ACCOUNT ERROR:", e)
        db.session.rollback()
        return server_error_response()

# ======================================================================
# GET /api/v1/bank/supported-banks
# ======================================================================
@bank_bp.route("/supported-banks", methods=["GET"])
@jwt_required()
def get_supported_banks():
    """
    Returns the list of active banks the user can choose from
    when adding a bank account.

    Only banks where is_active=True are returned.
    Inactive banks are hidden from users — they can only be
    seen and managed by admins via the admin endpoints.

    This is what populates the bank name dropdown on the
    frontend's add bank account form. The frontend should
    display the bank name and send back the bank id when
    the user submits the form.
    """
    user, err = get_current_user()
    if err:
        return err

    banks = (
        SupportedBank.query
        .filter_by(is_active=True)
        .order_by(SupportedBank.name.asc())
        .all()
    )

    return success_response(
        "Supported banks retrieved successfully.",
        {"banks": [bank.to_dict() for bank in banks]}
    )


# ======================================================================
# GET /api/v1/bank/supported-crypto-platforms
# ======================================================================
@bank_bp.route("/supported-crypto-platforms", methods=["GET"])
@jwt_required()
def get_supported_crypto_platforms():
    """
    Returns the list of active crypto platforms the user can
    choose from when adding a crypto account.

    Only platforms where is_active=True are returned.

    The has_pay_id field is critical for the frontend —
    it tells the form which inputs to show the user:

      has_pay_id = true
        Show a single "Pay ID" or "UID" text input.
        The user enters their Binance Pay ID / Bybit UID.
        Do NOT show wallet address or network fields.

      has_pay_id = false
        Show a "Wallet Address" text input.
        Show a "Network" dropdown with options: BTC, TRC20, ERC20.
        Do NOT show a Pay ID field.
    """
    user, err = get_current_user()
    if err:
        return err

    platforms = (
        SupportedCryptoPlatform.query
        .filter_by(is_active=True)
        .order_by(SupportedCryptoPlatform.name.asc())
        .all()
    )

    return success_response(
        "Supported crypto platforms retrieved successfully.",
        {"platforms": [p.to_dict() for p in platforms]}
    )