import uuid
from flask import Blueprint, request
from flask_jwt_extended import jwt_required

from app.extensions import db
from app.models import SupportedBank
from app.utils.auth_helpers import get_current_admin
from app.utils.responses import (
    success_response,
    error_response,
    validation_error_response,
    not_found_response,
    server_error_response,
)

admin_banks_bp = Blueprint("admin_banks", __name__)


# ------------------------------------------------------------------
# POST /api/v1/admin/banks
# ------------------------------------------------------------------
@admin_banks_bp.route("", methods=["POST"])
@jwt_required()
def add_bank():
    """
    Add a new bank to the supported banks list.

    Expected JSON body:
      {
        "name": "GTBank",
        "code": "058"       (optional but recommended)
      }

    The bank is active by default when created.
    Users will immediately see it in their dropdown.
    """
    admin, err = get_current_admin()
    if err:
        return err

    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON")

    name = (data.get("name") or "").strip()
    code = (data.get("code") or "").strip() or None

    if not name:
        return validation_error_response({"name": "Bank name is required"})
    if len(name) > 100:
        return validation_error_response({"name": "Bank name must be 100 characters or less"})
    if code and len(code) > 10:
        return validation_error_response({"code": "Bank code must be 10 characters or less"})

    # Check for duplicate name
    existing = SupportedBank.query.filter(
        db.func.lower(SupportedBank.name) == name.lower()
    ).first()
    if existing:
        return validation_error_response({"name": "A bank with this name already exists"})

    try:
        bank = SupportedBank(
            id=str(uuid.uuid4()),
            name=name,
            code=code,
            is_active=True
        )
        db.session.add(bank)
        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    return success_response(
        "Bank added successfully.",
        {"bank": bank.to_dict()},
        status_code=201
    )


# ------------------------------------------------------------------
# GET /api/v1/admin/banks
# ------------------------------------------------------------------
@admin_banks_bp.route("", methods=["GET"])
@jwt_required()
def list_banks():
    """
    List all banks — both active and inactive.
    Admin sees everything, users only see active ones
    via the public endpoint we build
    """
    admin, err = get_current_admin()
    if err:
        return err

    banks = SupportedBank.query.order_by(SupportedBank.name.asc()).all()

    return success_response(
        "Banks retrieved successfully.",
        {"banks": [bank.to_dict() for bank in banks]}
    )


# ------------------------------------------------------------------
# PATCH /api/v1/admin/banks/<bank_id>
# ------------------------------------------------------------------
@admin_banks_bp.route("/<bank_id>", methods=["PATCH"])
@jwt_required()
def update_bank(bank_id):
    """
    Update a bank's name, code, or active status.

    Expected JSON body (all fields optional):
      {
        "name":      "GTBank",
        "code":      "058",
        "is_active": false
      }

    Setting is_active to false hides the bank from the user
    dropdown immediately. Existing saved accounts using this
    bank are not deleted — users just cannot add new ones.
    """
    admin, err = get_current_admin()
    if err:
        return err

    bank = SupportedBank.query.get(bank_id)
    if not bank:
        return not_found_response("Bank")

    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON")

    errors = {}

    if "name" in data:
        name = (data["name"] or "").strip()
        if not name:
            errors["name"] = "Bank name cannot be empty"
        elif len(name) > 100:
            errors["name"] = "Bank name must be 100 characters or less"
        else:
            # Check duplicate — exclude current bank from the check
            existing = SupportedBank.query.filter(
                db.func.lower(SupportedBank.name) == name.lower(),
                SupportedBank.id != bank_id
            ).first()
            if existing:
                errors["name"] = "A bank with this name already exists"

    if "code" in data:
        code = (data["code"] or "").strip()
        if code and len(code) > 10:
            errors["code"] = "Bank code must be 10 characters or less"

    if errors:
        return validation_error_response(errors)

    try:
        if "name" in data:
            bank.name = data["name"].strip()
        if "code" in data:
            bank.code = (data["code"] or "").strip() or None
        if "is_active" in data:
            bank.is_active = bool(data["is_active"])

        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    return success_response(
        "Bank updated successfully.",
        {"bank": bank.to_dict()}
    )


# ------------------------------------------------------------------
# DELETE /api/v1/admin/banks/<bank_id>
# ------------------------------------------------------------------
@admin_banks_bp.route("/<bank_id>", methods=["DELETE"])
@jwt_required()
def delete_bank(bank_id):
    """
    Permanently delete a bank.

    This is a hard delete. Only use this if the bank was added
    by mistake and no users have saved accounts using it yet.

    If users already have accounts linked to this bank, the
    deletion is blocked to protect data integrity — use
    is_active = false instead to hide it from new users.
    """
    admin, err = get_current_admin()
    if err:
        return err

    bank = SupportedBank.query.get(bank_id)
    if not bank:
        return not_found_response("Bank")

    # Block deletion if any user has an account linked to this bank
    linked_count = bank.bank_accounts.count()
    if linked_count > 0:
        return error_response(
            f"Cannot delete this bank — {linked_count} user account(s) are linked to it. "
            f"Deactivate it instead by setting is_active to false."
        )

    try:
        db.session.delete(bank)
        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    return success_response("Bank deleted successfully.")