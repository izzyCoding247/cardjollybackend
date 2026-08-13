# Phase 6.5 — Admin: Review Withdrawals

from flask import Blueprint, request
from collections import namedtuple
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from app.extensions import db
from app.models import Withdrawal, User
from app.utils.responses import (
    success_response,
    error_response,
    server_error_response,
)
from app.services.withdrawal_service import (
    approve_withdrawal,
    reject_withdrawal,
)
from app.services.audit_service import (
    log_admin_action,
    WITHDRAWAL_APPROVE,
    WITHDRAWAL_REJECT,
)

admin_withdrawals_bp = Blueprint("admin_withdrawals", __name__)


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


def _build_withdrawal_with_user(withdrawal):
    """Adds user info to a withdrawal dict for admin view."""
    data = withdrawal.to_dict()
    owner = User.query.get(withdrawal.user_id)
    data["user"] = {
        "id": owner.id,
        "username": owner.username,
        "full_name": owner.get_full_name(),
        "email": owner.email,
    } if owner else None
    data["admin_notes"] = withdrawal.admin_notes
    return data


# ── List all withdrawals ───────────────────────────────────────────────────────

@admin_withdrawals_bp.route("", methods=["GET"])
@jwt_required()
def list_all_withdrawals():
    """
    GET /api/v1/admin/withdrawals

    Lists all withdrawals across all users, newest first.

    Query params:
      page             — default 1
      per_page         — default 20, max 50
      status           — filter: pending, completed, rejected
      withdrawal_type  — filter: bank, crypto
      user_id          — filter by specific user
    """
    admin, err = _get_admin()
    if err:
        return err

    query = Withdrawal.query

    status = request.args.get("status")
    if status and status in ("pending", "completed", "rejected"):
        query = query.filter_by(status=status)

    withdrawal_type = request.args.get("withdrawal_type")
    if withdrawal_type and withdrawal_type in ("bank", "crypto"):
        query = query.filter_by(withdrawal_type=withdrawal_type)

    user_id_filter = request.args.get("user_id")
    if user_id_filter:
        query = query.filter_by(user_id=user_id_filter)

    query = query.order_by(Withdrawal.created_at.desc())

    try:
        page = int(request.args.get("page", 1))
        per_page = min(int(request.args.get("per_page", 20)), 50)
    except ValueError:
        page, per_page = 1, 20

    total = query.count()
    withdrawals = query.offset((page - 1) * per_page).limit(per_page).all()

    result = [_build_withdrawal_with_user(w) for w in withdrawals]

    return success_response(
        "Withdrawals fetched",
        {
            "withdrawals": result,
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": (total + per_page - 1) // per_page,
        }
    )


# ── Get single withdrawal ──────────────────────────────────────────────────────

@admin_withdrawals_bp.route("/<withdrawal_id>", methods=["GET"])
@jwt_required()
def get_withdrawal(withdrawal_id):
    """
    GET /api/v1/admin/withdrawals/<withdrawal_id>

    Full detail of one withdrawal including user info and admin notes.
    """
    admin, err = _get_admin()
    if err:
        return err

    withdrawal = Withdrawal.query.get(withdrawal_id)
    if not withdrawal:
        return error_response("Withdrawal not found", 404)

    return success_response(
        "Withdrawal fetched",
        {"withdrawal": _build_withdrawal_with_user(withdrawal)}
    )


# ── Review a withdrawal ────────────────────────────────────────────────────────

@admin_withdrawals_bp.route("/<withdrawal_id>/review", methods=["PATCH"])
@jwt_required()
def review_withdrawal(withdrawal_id):
    """
    PATCH /api/v1/admin/withdrawals/<withdrawal_id>/review

    Admin approves or rejects a withdrawal.

    Body:
      action            — "approve" or "reject"
      rejection_reason  — required when action is "reject"
      admin_notes       — optional private notes

    Approve:
      - Bank withdrawal: confirms NGN has been sent to user's bank
      - Crypto withdrawal: confirms crypto has been sent to wallet
      - Status changes to "completed"
      - NGN debited from locked balance
      - User notified

    Reject:
      - Rejection reason required
      - Status changes to "rejected"
      - NGN unlocked and returned to available balance
      - User notified with reason
    """
    admin, err = _get_admin()
    if err:
        return err

    data = request.get_json(silent=True)
    if not data or "action" not in data:
        return error_response("action is required", 422)

    action = data.get("action", "").strip().lower()
    if action not in ("approve", "reject"):
        return error_response(
            "action must be 'approve' or 'reject'", 422
        )

    admin_notes = data.get("admin_notes") or None

    try:
        if action == "approve":
            withdrawal, err = approve_withdrawal(
                withdrawal_id,
                admin_notes=admin_notes
            )

        else:  # reject
            rejection_reason = (data.get("rejection_reason") or "").strip()
            if not rejection_reason:
                return error_response(
                    "rejection_reason is required when rejecting a withdrawal",
                    422
                )
            withdrawal, err = reject_withdrawal(
                withdrawal_id,
                rejection_reason,
                admin_notes=admin_notes
            )

        if err:
            return error_response(err, 422)

        log_admin_action(
            admin_id=admin.id,
            action=WITHDRAWAL_APPROVE if action == "approve" else WITHDRAWAL_REJECT,
            target_type="withdrawal",
            target_id=withdrawal_id,
            details={
                "amount": float(withdrawal.amount) if withdrawal.amount else 0,
                "withdrawal_type": withdrawal.withdrawal_type,
                "user_id": str(withdrawal.user_id),
                "new_status": withdrawal.status,
                "rejection_reason": (
                    data.get("rejection_reason") if action == "reject" else None
                ),
                "admin_notes": admin_notes,
            },
        )
        try:
            db.session.commit()
        except Exception as log_err:
            print(f"AUDIT LOG COMMIT ERROR: {log_err}")

        return success_response(
            f"Withdrawal {action}d successfully",
            {"withdrawal": _build_withdrawal_with_user(withdrawal)}
        )

    except Exception as e:
        print(f"REVIEW WITHDRAWAL ERROR: {e}")
        return server_error_response()