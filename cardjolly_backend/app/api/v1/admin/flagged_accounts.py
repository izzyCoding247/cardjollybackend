from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import BankAccount, User
from app.utils.responses import (
    success_response,
    error_response,
    server_error_response,
)

flagged_accounts_bp = Blueprint("flagged_accounts", __name__)


def is_admin(user):
    return user.role in ("admin", "sub_admin")


@flagged_accounts_bp.route("/flagged-accounts", methods=["GET"])
@jwt_required()
def list_flagged_accounts():
    user_id = get_jwt_identity()
    admin = User.query.get(user_id)

    if not admin or not is_admin(admin):
        return error_response("Unauthorized", 403)

    accounts = (
        BankAccount.query
        .options(
            joinedload(BankAccount.supported_bank),
            joinedload(BankAccount.crypto_platform),
        )
        .filter_by(is_approved=False)
        .order_by(BankAccount.created_at.asc())
        .all()
    )

    result = []
    for account in accounts:
        data = account.to_dict()
        owner = account.user
        data["user"] = {
            "id":        owner.id,
            "username":  owner.username,
            "full_name": owner.get_full_name(),
            "email":     owner.email,
        } if owner else None
        result.append(data)

    return success_response(
        "Flagged accounts retrieved successfully",
        {
            "accounts": result,
            "total":    len(result),
        }
    )


@flagged_accounts_bp.route("/flagged-accounts/<account_id>/review", methods=["PATCH"])
@jwt_required()
def review_flagged_account(account_id):
    user_id = get_jwt_identity()
    admin = User.query.get(user_id)

    if not admin or not is_admin(admin):
        return error_response("Unauthorized", 403)

    account = BankAccount.query.get(account_id)

    if not account:
        return error_response("Account not found", 404)

    if account.is_approved:
        return success_response(
            "This account is already approved",
            {"account": account.to_dict()}
        )

    data = request.get_json()

    if not data or "action" not in data:
        return error_response("action is required: approve or reject", 422)

    action = data["action"].strip().lower()

    if action not in ("approve", "reject"):
        return error_response("action must be either approve or reject", 422)

    try:
        if action == "approve":
            account.is_approved = True
            db.session.commit()
            account = BankAccount.query.get(account.id)
            return success_response(
                "Account approved successfully",
                {"account": account.to_dict()}
            )

        if action == "reject":
            db.session.delete(account)
            db.session.commit()
            return success_response(
                "Account rejected and removed successfully",
                {}
            )

    except Exception as e:
        print("REVIEW FLAGGED ACCOUNT ERROR:", e)
        db.session.rollback()
        return server_error_response()