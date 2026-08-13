# Admin endpoints for managing bank transfer categories, their accounts, and rates.
#
# Bank Categories   — brand-level (Chime, PayPal, etc.)
# Bank Accounts     — one or more accounts per brand (email, tag, QR per account)
# Bank Rates        — exchange rates per transfer type, brand-level
#
# Endpoints:
#   Bank Categories:
#     GET    /api/v1/admin/bank-categories
#     POST   /api/v1/admin/bank-categories          (multipart/form-data)
#     PATCH  /api/v1/admin/bank-categories/<id>
#     PATCH  /api/v1/admin/bank-categories/<id>/logo
#     DELETE /api/v1/admin/bank-categories/<id>
#
#   Bank Accounts:
#     GET    /api/v1/admin/bank-categories/<id>/accounts
#     POST   /api/v1/admin/bank-categories/<id>/accounts  (multipart/form-data)
#     PATCH  /api/v1/admin/bank-categories/<id>/accounts/<account_id>
#     PATCH  /api/v1/admin/bank-categories/<id>/accounts/<account_id>/qr-code
#     DELETE /api/v1/admin/bank-categories/<id>/accounts/<account_id>
#
#   Bank Category Rates:
#     GET    /api/v1/admin/bank-category-rates
#     POST   /api/v1/admin/bank-category-rates
#     PATCH  /api/v1/admin/bank-category-rates/<id>
#     DELETE /api/v1/admin/bank-category-rates/<id>

import uuid
from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity

from app.extensions import db
from app.models import (
    BankCategory,
    BankCategoryAccount,
    BankCategoryRate,
    PlatformSettings,
    User,
)
from app.utils.responses import (
    success_response,
    error_response,
    validation_error_response,
    server_error_response,
)

bank_categories_bp = Blueprint(
    "admin_bank_categories",
    __name__,
    url_prefix="/api/v1/admin"
)

VALID_TRANSFER_TYPES = ("email", "tag")


# ─── Helpers ──────────────────────────────────────────────────────────────────

def is_admin(user):
    return user.role in ("admin", "sub_admin")


def get_platform_margin():
    settings = PlatformSettings.get_settings()
    return float(settings.default_margin_percentage)


def is_valid_email(email):
    if not email or "@" not in email:
        return False
    parts = email.split("@")
    if len(parts) != 2:
        return False
    domain = parts[1]
    return "." in domain and len(domain) > 2


def parse_bool(val):
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.lower() == "true"
    return False


# ─── Category Validation ──────────────────────────────────────────────────────

def validate_bank_category(data, existing_id=None):
    """
    Validates POST/PATCH body for a bank category.
    No longer validates email/tag/account_name — those live on accounts now.
    """
    errors = {}

    name = data.get("name", "").strip() if data.get("name") else ""
    country = data.get("country", "").strip() if data.get("country") else ""
    supports_email = data.get("supports_email")
    supports_tag = data.get("supports_tag")

    if "name" in data:
        if not name:
            errors["name"] = "Platform name is required"
        elif len(name) > 100:
            errors["name"] = "Name must be 100 characters or less"
        else:
            query = BankCategory.query.filter(
                db.func.lower(BankCategory.name) == name.lower()
            )
            if existing_id:
                query = query.filter(BankCategory.id != existing_id)
            if query.first():
                errors["name"] = f"A platform named '{name}' already exists"

    if "country" in data:
        if not country:
            errors["country"] = "Country is required"
        elif len(country) > 100:
            errors["country"] = "Country must be 100 characters or less"

    if "supports_email" in data:
        if not isinstance(supports_email, bool):
            errors["supports_email"] = "Must be true or false"

    if "supports_tag" in data:
        if not isinstance(supports_tag, bool):
            errors["supports_tag"] = "Must be true or false"

    if (
        "supports_email" in data
        and "supports_tag" in data
        and not errors.get("supports_email")
        and not errors.get("supports_tag")
    ):
        if not supports_email and not supports_tag:
            errors["supports_email"] = (
                "At least one of supports_email or supports_tag must be true"
            )

    return len(errors) == 0, errors


# ─── Account Validation ───────────────────────────────────────────────────────

def validate_bank_account(data, category, existing_id=None):
    """
    Validates POST/PATCH body for a bank category account.
    category — the BankCategory this account belongs to (for support flags).
    """
    errors = {}

    account_name = (
        data.get("account_name", "").strip()
        if data.get("account_name") else ""
    )
    email = data.get("email", "").strip() if data.get("email") else ""
    tag = data.get("tag", "").strip() if data.get("tag") else ""
    label = data.get("label", "").strip() if data.get("label") else ""

    if "account_name" in data:
        if not account_name:
            errors["account_name"] = "Account name is required"
        elif len(account_name) > 200:
            errors["account_name"] = "Account name must be 200 characters or less"

    if "label" in data and label and len(label) > 100:
        errors["label"] = "Label must be 100 characters or less"

    if "email" in data:
        if not category.supports_email:
            errors["email"] = (
                f"'{category.name}' does not support email transfers. "
                "Enable supports_email on the category first."
            )
        elif email and not is_valid_email(email):
            errors["email"] = "Please enter a valid email address"
        elif email and len(email) > 200:
            errors["email"] = "Email must be 200 characters or less"

    if "tag" in data:
        if not category.supports_tag:
            errors["tag"] = (
                f"'{category.name}' does not support tag transfers. "
                "Enable supports_tag on the category first."
            )
        elif tag and len(tag) > 100:
            errors["tag"] = "Tag must be 100 characters or less"

    # On create (no existing_id): must supply at least email or tag
    if not existing_id:
        provided_email = data.get("email", "").strip() if data.get("email") else ""
        provided_tag = data.get("tag", "").strip() if data.get("tag") else ""
        if not errors.get("email") and not errors.get("tag"):
            if not provided_email and not provided_tag:
                errors["email"] = (
                    "At least one of email or tag is required for an account"
                )

    return len(errors) == 0, errors


# ─── Rate Validation ──────────────────────────────────────────────────────────

def validate_bank_category_rate(data, existing_id=None):
    errors = {}

    category_id = data.get("bank_category_id", "").strip()
    transfer_type = data.get("transfer_type", "").strip().lower()
    market_rate = data.get("market_rate_per_usd")
    margin = data.get("margin_percentage")
    min_amt = data.get("min_amount_usd")
    max_amt = data.get("max_amount_usd")

    category = None

    if "bank_category_id" in data:
        if not category_id:
            errors["bank_category_id"] = "Bank category is required"
        else:
            category = BankCategory.query.get(category_id)
            if not category:
                errors["bank_category_id"] = "Bank category not found"

    if "transfer_type" in data:
        if transfer_type not in VALID_TRANSFER_TYPES:
            errors["transfer_type"] = "transfer_type must be 'email' or 'tag'"
        elif category:
            if transfer_type == "email" and not category.supports_email:
                errors["transfer_type"] = (
                    f"'{category.name}' does not support email transfers. "
                    "Enable supports_email on the category first."
                )
            elif transfer_type == "tag" and not category.supports_tag:
                errors["transfer_type"] = (
                    f"'{category.name}' does not support tag transfers. "
                    "Enable supports_tag on the category first."
                )

    if "market_rate_per_usd" in data:
        try:
            if float(market_rate) <= 0:
                errors["market_rate_per_usd"] = "Market rate must be greater than 0"
        except (TypeError, ValueError):
            errors["market_rate_per_usd"] = "Market rate must be a valid number"

    if margin is not None:
        try:
            m = float(margin)
            if not (0 <= m <= 100):
                errors["margin_percentage"] = "Margin must be between 0 and 100"
        except (TypeError, ValueError):
            errors["margin_percentage"] = "Margin must be a valid number"

    if min_amt is not None:
        try:
            if float(min_amt) <= 0:
                errors["min_amount_usd"] = "Min amount must be greater than 0"
        except (TypeError, ValueError):
            errors["min_amount_usd"] = "Min amount must be a valid number"

    if max_amt is not None:
        try:
            max_f = float(max_amt)
            min_f = float(min_amt) if min_amt is not None else 1.0
            if max_f <= 0:
                errors["max_amount_usd"] = "Max amount must be greater than 0"
            elif max_f <= min_f:
                errors["max_amount_usd"] = "Max amount must be greater than min amount"
        except (TypeError, ValueError):
            errors["max_amount_usd"] = "Max amount must be a valid number"

    if (
        "bank_category_id" in data
        and "transfer_type" in data
        and not errors.get("bank_category_id")
        and not errors.get("transfer_type")
    ):
        query = BankCategoryRate.query.filter_by(
            bank_category_id=category_id,
            transfer_type=transfer_type,
        )
        if existing_id:
            query = query.filter(BankCategoryRate.id != existing_id)
        if query.first():
            errors["transfer_type"] = (
                f"A {transfer_type} rate already exists for this category"
            )

    return len(errors) == 0, errors


# ==============================================================================
# BANK CATEGORIES
# ==============================================================================

@bank_categories_bp.route("/bank-categories", methods=["GET"])
@jwt_required()
def list_bank_categories():
    """
    GET /api/v1/admin/bank-categories
    Returns all bank categories with their accounts and rates.

    Query params:
      ?include_rates=true    — include full rate details (default false)
      ?include_accounts=true — include accounts list (default true)
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        include_rates = (
            request.args.get("include_rates", "false").lower() == "true"
        )
        include_accounts = (
            request.args.get("include_accounts", "true").lower() == "true"
        )

        categories = BankCategory.query.order_by(BankCategory.name.asc()).all()
        platform_default = get_platform_margin()

        result = []
        for cat in categories:
            data = cat.to_dict(
                include_rates=False,
                include_accounts=include_accounts,
                admin=True
            )
            if include_rates:
                data["rates"] = [
                    r.to_dict(platform_default=platform_default, admin=True)
                    for r in cat.rates.all()
                ]
            data["total_rates"] = cat.rates.count()
            data["active_rates"] = cat.rates.filter_by(is_active=True).count()
            data["total_accounts"] = cat.accounts.count()
            data["active_accounts"] = cat.accounts.filter_by(is_active=True).count()
            result.append(data)

        return success_response(
            "Bank categories fetched",
            {"categories": result, "total": len(result)}
        )

    except Exception:
        return server_error_response()


@bank_categories_bp.route("/bank-categories", methods=["POST"])
@jwt_required()
def create_bank_category():
    """
    POST /api/v1/admin/bank-categories
    Creates a new bank transfer brand (no account credentials here —
    add accounts separately via the /accounts sub-endpoint).

    Content-Type: multipart/form-data
    Body:
      name            string   required
      country         string   required  e.g. "US", "UK"
      supports_email  string   required  "true" or "false"
      supports_tag    string   required  "true" or "false"
      logo            file     optional  brand logo
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        data = {
            "name": request.form.get("name", "").strip(),
            "country": request.form.get("country", "").strip(),
            "supports_email": parse_bool(
                request.form.get("supports_email", "false")
            ),
            "supports_tag": parse_bool(
                request.form.get("supports_tag", "false")
            ),
        }

        is_valid, errors = validate_bank_category(data)
        if not is_valid:
            return validation_error_response(errors)

        category_id = str(uuid.uuid4())
        logo_url = None

        from app.services.cloudinary_service import (
            validate_image_file,
            upload_bank_category_logo,
        )

        logo_file = request.files.get("logo")
        if logo_file and logo_file.filename != "":
            is_valid_file, file_error = validate_image_file(logo_file)
            if not is_valid_file:
                return error_response(f"Logo: {file_error}", 400)
            url, _, upload_error = upload_bank_category_logo(
                logo_file, category_id
            )
            if upload_error:
                return error_response(f"Logo upload failed: {upload_error}", 500)
            logo_url = url

        category = BankCategory(
            id=category_id,
            name=data["name"],
            country=data["country"],
            supports_email=data["supports_email"],
            supports_tag=data["supports_tag"],
            logo_url=logo_url,
        )
        db.session.add(category)
        db.session.commit()

        return success_response(
            f"'{data['name']}' added successfully",
            {"category": category.to_dict(include_accounts=True, admin=True)},
            201
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@bank_categories_bp.route(
    "/bank-categories/<string:category_id>", methods=["PATCH"]
)
@jwt_required()
def update_bank_category(category_id):
    """
    PATCH /api/v1/admin/bank-categories/<id>
    Edit name, country, support flags, or is_active.
    For logo use the /logo sub-endpoint.

    Body (raw JSON, all optional):
      name            string
      country         string
      supports_email  bool
      supports_tag    bool
      is_active       bool
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        category = BankCategory.query.get(category_id)
        if not category:
            return error_response("Bank category not found", 404)

        data = request.get_json() or {}
        if not data:
            return error_response("No fields provided to update", 400)

        is_valid, errors = validate_bank_category(data, existing_id=category_id)
        if not is_valid:
            return validation_error_response(errors)

        if "name" in data:
            category.name = data["name"].strip()
        if "country" in data:
            category.country = data["country"].strip()
        if "supports_email" in data:
            category.supports_email = data["supports_email"]
        if "supports_tag" in data:
            category.supports_tag = data["supports_tag"]
        if "is_active" in data:
            if not isinstance(data["is_active"], bool):
                return error_response("is_active must be true or false", 400)
            category.is_active = data["is_active"]

        db.session.commit()

        return success_response(
            f"'{category.name}' updated successfully",
            {"category": category.to_dict(include_accounts=True, admin=True)}
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@bank_categories_bp.route(
    "/bank-categories/<string:category_id>/logo", methods=["PATCH"]
)
@jwt_required()
def upload_bank_category_logo_endpoint(category_id):
    """
    PATCH /api/v1/admin/bank-categories/<id>/logo
    Upload or replace the brand logo.

    Content-Type: multipart/form-data
    Body:
      logo   file   required   JPEG, PNG or WebP, max 5MB
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        category = BankCategory.query.get(category_id)
        if not category:
            return error_response("Bank category not found", 404)

        file = request.files.get("logo")

        from app.services.cloudinary_service import (
            validate_image_file,
            upload_bank_category_logo,
        )

        is_valid, error_msg = validate_image_file(file)
        if not is_valid:
            return error_response(error_msg, 400)

        url, _, upload_error = upload_bank_category_logo(file, category_id)
        if upload_error:
            return error_response(f"Logo upload failed: {upload_error}", 500)

        category.logo_url = url
        db.session.commit()

        return success_response(
            f"Logo uploaded for '{category.name}'",
            {"category": category.to_dict(include_accounts=True, admin=True)}
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@bank_categories_bp.route(
    "/bank-categories/<string:category_id>", methods=["DELETE"]
)
@jwt_required()
def delete_bank_category(category_id):
    """
    DELETE /api/v1/admin/bank-categories/<id>
    Deletes a category, all its accounts, and all its rates (cascade).
    Blocked if any approved/completed transactions are linked.
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        category = BankCategory.query.get(category_id)
        if not category:
            return error_response("Bank category not found", 404)

        from app.models import Transaction
        live_count = Transaction.query.filter(
            Transaction.bank_category_id == category_id,
            Transaction.status.in_(["approved", "completed"])
        ).count()

        if live_count > 0:
            return error_response(
                f"Cannot delete '{category.name}' — {live_count} approved "
                "or completed transaction(s) are linked to it. "
                "Deactivate it instead.",
                409
            )

        name = category.name
        db.session.delete(category)
        db.session.commit()

        return success_response(
            f"'{name}' and all its accounts and rates have been deleted"
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


# ==============================================================================
# BANK CATEGORY ACCOUNTS
# ==============================================================================

@bank_categories_bp.route(
    "/bank-categories/<string:category_id>/accounts", methods=["GET"]
)
@jwt_required()
def list_bank_category_accounts(category_id):
    """
    GET /api/v1/admin/bank-categories/<id>/accounts
    Returns all accounts for a category.
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        category = BankCategory.query.get(category_id)
        if not category:
            return error_response("Bank category not found", 404)

        accounts = category.accounts.order_by(
            BankCategoryAccount.created_at.asc()
        ).all()

        return success_response(
            "Accounts fetched",
            {
                "accounts": [a.to_dict(admin=True) for a in accounts],
                "total": len(accounts),
            }
        )

    except Exception:
        return server_error_response()


@bank_categories_bp.route(
    "/bank-categories/<string:category_id>/accounts", methods=["POST"]
)
@jwt_required()
def create_bank_category_account(category_id):
    """
    POST /api/v1/admin/bank-categories/<id>/accounts
    Adds a new account to an existing bank category.

    Content-Type: multipart/form-data
    Body:
      account_name  string   required
      label         string   optional  e.g. "Main", "Backup"
      email         string   required if category supports_email
      tag           string   required if category supports_tag
      qr_code       file     optional  QR code image for this account
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        category = BankCategory.query.get(category_id)
        if not category:
            return error_response("Bank category not found", 404)

        data = {
            "account_name": request.form.get("account_name", "").strip(),
            "label": request.form.get("label", "").strip() or None,
            "email": request.form.get("email", "").strip() or None,
            "tag": request.form.get("tag", "").strip() or None,
        }

        required_fields = ["account_name"]
        missing = [f for f in required_fields if not data.get(f)]
        if missing:
            return validation_error_response(
                {f: "This field is required" for f in missing}
            )

        is_valid, errors = validate_bank_account(data, category)
        if not is_valid:
            return validation_error_response(errors)

        account_id = str(uuid.uuid4())
        qr_code_url = None

        qr_file = request.files.get("qr_code")
        if qr_file and qr_file.filename != "":
            from app.services.cloudinary_service import (
                validate_image_file,
                upload_bank_category_account_qr,
            )
            is_valid_file, file_error = validate_image_file(qr_file)
            if not is_valid_file:
                return error_response(f"QR code: {file_error}", 400)
            url, _, upload_error = upload_bank_category_account_qr(
                qr_file, account_id
            )
            if upload_error:
                return error_response(
                    f"QR code upload failed: {upload_error}", 500
                )
            qr_code_url = url

        account = BankCategoryAccount(
            id=account_id,
            bank_category_id=category_id,
            label=data["label"],
            account_name=data["account_name"],
            email=data["email"] if category.supports_email else None,
            tag=data["tag"] if category.supports_tag else None,
            qr_code_url=qr_code_url,
        )
        db.session.add(account)
        db.session.commit()

        return success_response(
            "Account added successfully",
            {"account": account.to_dict(admin=True)},
            201
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@bank_categories_bp.route(
    "/bank-categories/<string:category_id>/accounts/<string:account_id>",
    methods=["PATCH"]
)
@jwt_required()
def update_bank_category_account(category_id, account_id):
    """
    PATCH /api/v1/admin/bank-categories/<id>/accounts/<account_id>
    Update any text field on an account. Only sent fields are changed.
    For QR code image use the /qr-code sub-endpoint.

    Body (raw JSON, all optional):
      label         string
      account_name  string
      email         string
      tag           string
      is_active     bool
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        category = BankCategory.query.get(category_id)
        if not category:
            return error_response("Bank category not found", 404)

        account = BankCategoryAccount.query.filter_by(
            id=account_id,
            bank_category_id=category_id
        ).first()
        if not account:
            return error_response("Account not found", 404)

        data = request.get_json() or {}
        if not data:
            return error_response("No fields provided to update", 400)

        is_valid, errors = validate_bank_account(
            data, category, existing_id=account_id
        )
        if not is_valid:
            return validation_error_response(errors)

        if "label" in data:
            account.label = data["label"].strip() or None if data["label"] else None
        if "account_name" in data:
            account.account_name = data["account_name"].strip()
        if "email" in data:
            account.email = data["email"].strip() or None if data["email"] else None
        if "tag" in data:
            account.tag = data["tag"].strip() or None if data["tag"] else None
        if "is_active" in data:
            if not isinstance(data["is_active"], bool):
                return error_response("is_active must be true or false", 400)
            account.is_active = data["is_active"]

        db.session.commit()

        return success_response(
            "Account updated successfully",
            {"account": account.to_dict(admin=True)}
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@bank_categories_bp.route(
    "/bank-categories/<string:category_id>/accounts/<string:account_id>/qr-code",
    methods=["PATCH"]
)
@jwt_required()
def upload_bank_account_qr(category_id, account_id):
    """
    PATCH /api/v1/admin/bank-categories/<id>/accounts/<account_id>/qr-code
    Upload or replace the QR code for a specific account.

    Content-Type: multipart/form-data
    Body:
      qr_code   file   required   JPEG, PNG or WebP, max 5MB
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        category = BankCategory.query.get(category_id)
        if not category:
            return error_response("Bank category not found", 404)

        account = BankCategoryAccount.query.filter_by(
            id=account_id,
            bank_category_id=category_id
        ).first()
        if not account:
            return error_response("Account not found", 404)

        file = request.files.get("qr_code")

        from app.services.cloudinary_service import (
            validate_image_file,
            upload_bank_category_account_qr,
        )

        is_valid, error_msg = validate_image_file(file)
        if not is_valid:
            return error_response(error_msg, 400)

        url, _, upload_error = upload_bank_category_account_qr(
            file, account_id
        )
        if upload_error:
            return error_response(
                f"QR code upload failed: {upload_error}", 500
            )

        account.qr_code_url = url
        db.session.commit()

        return success_response(
            "QR code uploaded successfully",
            {"account": account.to_dict(admin=True)}
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@bank_categories_bp.route(
    "/bank-categories/<string:category_id>/accounts/<string:account_id>",
    methods=["DELETE"]
)
@jwt_required()
def delete_bank_category_account(category_id, account_id):
    """
    DELETE /api/v1/admin/bank-categories/<id>/accounts/<account_id>
    Deletes an account from a category.
    Blocked if it's the only active account on an active category.
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        category = BankCategory.query.get(category_id)
        if not category:
            return error_response("Bank category not found", 404)

        account = BankCategoryAccount.query.filter_by(
            id=account_id,
            bank_category_id=category_id
        ).first()
        if not account:
            return error_response("Account not found", 404)

        # Block deletion if it's the last active account on an active category
        if category.is_active and account.is_active:
            active_count = category.accounts.filter_by(is_active=True).count()
            if active_count <= 1:
                return error_response(
                    "Cannot delete the only active account on an active category. "
                    "Add another account first, or deactivate the category.",
                    409
                )

        db.session.delete(account)
        db.session.commit()

        return success_response("Account deleted successfully")

    except Exception:
        db.session.rollback()
        return server_error_response()


# ==============================================================================
# BANK CATEGORY RATES
# ==============================================================================

@bank_categories_bp.route("/bank-category-rates", methods=["GET"])
@jwt_required()
def list_bank_category_rates():
    """
    GET /api/v1/admin/bank-category-rates
    Returns all rates (active + inactive) with admin view.

    Query params:
      ?bank_category_id=xxx  — filter by one category (optional)
      ?active_only=true      — only active rates (default false)
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        category_id_filter = request.args.get("bank_category_id")
        active_only = (
            request.args.get("active_only", "false").lower() == "true"
        )

        query = BankCategoryRate.query

        if category_id_filter:
            if not BankCategory.query.get(category_id_filter):
                return error_response("Bank category not found", 404)
            query = query.filter_by(bank_category_id=category_id_filter)

        if active_only:
            query = query.filter_by(is_active=True)

        rates = query.order_by(
            BankCategoryRate.bank_category_id.asc(),
            BankCategoryRate.transfer_type.asc()
        ).all()

        platform_default = get_platform_margin()

        return success_response(
            "Bank category rates fetched",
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


@bank_categories_bp.route("/bank-category-rates", methods=["POST"])
@jwt_required()
def create_bank_category_rate():
    """
    POST /api/v1/admin/bank-category-rates

    Body (raw JSON):
      bank_category_id    string   required
      transfer_type       string   required  "email" or "tag"
      market_rate_per_usd number   required
      margin_percentage   number   optional
      min_amount_usd      number   optional  default 1.00
      max_amount_usd      number   optional
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        data = request.get_json() or {}

        required = ["bank_category_id", "transfer_type", "market_rate_per_usd"]
        missing = [f for f in required if f not in data]
        if missing:
            return validation_error_response(
                {f: "This field is required" for f in missing}
            )

        is_valid, errors = validate_bank_category_rate(data)
        if not is_valid:
            return validation_error_response(errors)

        rate = BankCategoryRate(
            id=str(uuid.uuid4()),
            bank_category_id=data["bank_category_id"].strip(),
            transfer_type=data["transfer_type"].strip().lower(),
            market_rate_per_usd=float(data["market_rate_per_usd"]),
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
        broadcast_all("rates_updated", {"category": "bank"})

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


@bank_categories_bp.route(
    "/bank-category-rates/<string:rate_id>", methods=["PATCH"]
)
@jwt_required()
def update_bank_category_rate(rate_id):
    """
    PATCH /api/v1/admin/bank-category-rates/<id>
    Update any field on a rate. Send null for margin_percentage to clear override.

    Body (raw JSON, all optional):
      market_rate_per_usd   number
      margin_percentage     number  (null to clear)
      min_amount_usd        number
      max_amount_usd        number
      is_active             bool
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        rate = BankCategoryRate.query.get(rate_id)
        if not rate:
            return error_response("Rate not found", 404)

        data = request.get_json() or {}
        if not data:
            return error_response("No fields provided to update", 400)

        is_valid, errors = validate_bank_category_rate(data, existing_id=rate_id)
        if not is_valid:
            return validation_error_response(errors)

        if "market_rate_per_usd" in data:
            rate.previous_market_rate_per_usd = rate.market_rate_per_usd
            rate.market_rate_per_usd = float(data["market_rate_per_usd"])

        if "margin_percentage" in data:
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
        broadcast_all("rates_updated", {"category": "bank"})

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


@bank_categories_bp.route(
    "/bank-category-rates/<string:rate_id>", methods=["DELETE"]
)
@jwt_required()
def delete_bank_category_rate(rate_id):
    """
    DELETE /api/v1/admin/bank-category-rates/<id>
    Deletes a single rate row.
    Blocked if any approved/completed transactions used this rate.
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        rate = BankCategoryRate.query.get(rate_id)
        if not rate:
            return error_response("Rate not found", 404)

        from app.models import Transaction
        live_count = Transaction.query.filter(
            Transaction.bank_category_rate_id == rate_id,
            Transaction.status.in_(["approved", "completed"])
        ).count()

        if live_count > 0:
            return error_response(
                f"Cannot delete this rate — {live_count} approved or "
                "completed transaction(s) used it. Deactivate it instead.",
                409
            )

        category_name = rate.bank_category.name if rate.bank_category else ""
        description = f"{rate.transfer_type} rate for {category_name}"

        db.session.delete(rate)
        db.session.commit()

        return success_response(f"{description} deleted successfully")

    except Exception:
        db.session.rollback()
        return server_error_response()
