import uuid
from flask import Blueprint, request
from flask_jwt_extended import jwt_required

from app.extensions import db
from app.models import SupportedCryptoPlatform
from app.utils.auth_helpers import get_current_admin
from app.utils.responses import (
    success_response,
    error_response,
    validation_error_response,
    not_found_response,
    server_error_response,
)

admin_crypto_platforms_bp = Blueprint("admin_crypto_platforms", __name__)


# ------------------------------------------------------------------
# POST /api/v1/admin/crypto-platforms
# ------------------------------------------------------------------
@admin_crypto_platforms_bp.route("", methods=["POST"])
@jwt_required()
def add_crypto_platform():
    """
    Add a new crypto platform to the supported list.

    Expected JSON body:
      {
        "name":       "Binance",
        "has_pay_id": true
      }

    has_pay_id controls which input the user sees:
      true  — user enters a Pay ID / UID (short number)
      false — user enters a full wallet address + selects network
    """
    admin, err = get_current_admin()
    if err:
        return err

    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON")

    name = (data.get("name") or "").strip()
    has_pay_id = data.get("has_pay_id")

    errors = {}

    if not name:
        errors["name"] = "Platform name is required"
    elif len(name) > 100:
        errors["name"] = "Platform name must be 100 characters or less"

    if has_pay_id is None:
        errors["has_pay_id"] = "has_pay_id is required (true or false)"
    elif not isinstance(has_pay_id, bool):
        errors["has_pay_id"] = "has_pay_id must be true or false"

    if errors:
        return validation_error_response(errors)

    # Check for duplicate name
    existing = SupportedCryptoPlatform.query.filter(
        db.func.lower(SupportedCryptoPlatform.name) == name.lower()
    ).first()
    if existing:
        return validation_error_response({"name": "A platform with this name already exists"})

    try:
        platform = SupportedCryptoPlatform(
            id=str(uuid.uuid4()),
            name=name,
            has_pay_id=has_pay_id,
            is_active=True
        )
        db.session.add(platform)
        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    return success_response(
        "Crypto platform added successfully.",
        {"platform": platform.to_dict()},
        status_code=201
    )


# ------------------------------------------------------------------
# GET /api/v1/admin/crypto-platforms
# ------------------------------------------------------------------
@admin_crypto_platforms_bp.route("", methods=["GET"])
@jwt_required()
def list_crypto_platforms():
    """
    List all crypto platforms — both active and inactive.
    """
    admin, err = get_current_admin()
    if err:
        return err

    platforms = SupportedCryptoPlatform.query.order_by(
        SupportedCryptoPlatform.name.asc()
    ).all()

    return success_response(
        "Crypto platforms retrieved successfully.",
        {"platforms": [p.to_dict() for p in platforms]}
    )


# ------------------------------------------------------------------
# PATCH /api/v1/admin/crypto-platforms/<platform_id>
# ------------------------------------------------------------------
@admin_crypto_platforms_bp.route("/<platform_id>", methods=["PATCH"])
@jwt_required()
def update_crypto_platform(platform_id):
    """
    Update a crypto platform's name, has_pay_id, or active status.

    Expected JSON body (all fields optional):
      {
        "name":       "Binance",
        "has_pay_id": true,
        "is_active":  false
      }

    Setting is_active to false hides the platform from the user
    dropdown immediately.
    """
    admin, err = get_current_admin()
    if err:
        return err

    platform = SupportedCryptoPlatform.query.get(platform_id)
    if not platform:
        return not_found_response("Crypto platform")

    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON")

    errors = {}

    if "name" in data:
        name = (data["name"] or "").strip()
        if not name:
            errors["name"] = "Platform name cannot be empty"
        elif len(name) > 100:
            errors["name"] = "Platform name must be 100 characters or less"
        else:
            existing = SupportedCryptoPlatform.query.filter(
                db.func.lower(SupportedCryptoPlatform.name) == name.lower(),
                SupportedCryptoPlatform.id != platform_id
            ).first()
            if existing:
                errors["name"] = "A platform with this name already exists"

    if "has_pay_id" in data:
        if not isinstance(data["has_pay_id"], bool):
            errors["has_pay_id"] = "has_pay_id must be true or false"

    if errors:
        return validation_error_response(errors)

    try:
        if "name" in data:
            platform.name = data["name"].strip()
        if "has_pay_id" in data:
            platform.has_pay_id = data["has_pay_id"]
        if "is_active" in data:
            platform.is_active = bool(data["is_active"])

        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    return success_response(
        "Crypto platform updated successfully.",
        {"platform": platform.to_dict()}
    )


# ------------------------------------------------------------------
# DELETE /api/v1/admin/crypto-platforms/<platform_id>
# ------------------------------------------------------------------
@admin_crypto_platforms_bp.route("/<platform_id>", methods=["DELETE"])
@jwt_required()
def delete_crypto_platform(platform_id):
    """
    Permanently delete a crypto platform.

    Blocked if any users have accounts linked to this platform.
    Use is_active = false to hide it instead.
    """
    admin, err = get_current_admin()
    if err:
        return err

    platform = SupportedCryptoPlatform.query.get(platform_id)
    if not platform:
        return not_found_response("Crypto platform")

    linked_count = platform.bank_accounts.count()
    if linked_count > 0:
        return error_response(
            f"Cannot delete this platform — {linked_count} user account(s) are linked to it. "
            f"Deactivate it instead by setting is_active to false."
        )

    try:
        db.session.delete(platform)
        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    return success_response("Crypto platform deleted successfully.")