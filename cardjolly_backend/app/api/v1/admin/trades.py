# Phase 5.6 — Admin trade review endpoints

from flask import Blueprint, request
from collections import namedtuple
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from sqlalchemy import func
from app.extensions import db
from app.models import Transaction, User
from app.utils.responses import (
    success_response,
    error_response,
    server_error_response,
)
from app.services.trade_service import (
    process_trade,
    approve_trade,
    reject_trade,
    complete_trade,
)
from app.services.audit_service import (
    log_admin_action,
    TRADE_PROCESS,
    TRADE_APPROVE,
    TRADE_REJECT,
    TRADE_COMPLETE,
)

admin_trades_bp = Blueprint("admin_trades", __name__)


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


@admin_trades_bp.route("", methods=["GET"])
@jwt_required()
def list_all_trades():
    """
    GET /api/v1/admin/trades

    Lists all trades across all users, newest first.

    Query params:
      page       — default 1
      per_page   — default 20, max 50
      status     — filter: pending, approved, rejected, completed
      trade_type — filter: giftcard, bank, crypto
      user_id    — filter by specific user
      search     — filter by order_id, email, or username (case-insensitive)
    """
    admin, err = _get_admin()
    if err:
        return err

    query = Transaction.query

    status = request.args.get("status")
    if status and status in ("pending", "processing", "approved", "rejected", "completed"):
        query = query.filter_by(status=status)

    trade_type = request.args.get("trade_type")
    if trade_type and trade_type in ("giftcard", "bank", "crypto"):
        query = query.filter_by(trade_type=trade_type)

    user_id_filter = request.args.get("user_id")
    if user_id_filter:
        query = query.filter_by(user_id=user_id_filter)

    search_q = request.args.get("search", "").strip()
    if search_q:
        query = query.join(User, Transaction.user_id == User.id).filter(
            db.or_(
                Transaction.order_id.ilike(f"%{search_q}%"),
                User.email.ilike(f"%{search_q}%"),
                User.username.ilike(f"%{search_q}%"),
            )
        )

    query = query.order_by(Transaction.created_at.desc())

    try:
        page = int(request.args.get("page", 1))
        per_page = min(int(request.args.get("per_page", 20)), 50)
    except ValueError:
        page, per_page = 1, 20

    total = query.count()
    transactions = query.offset((page - 1) * per_page).limit(per_page).all()

    # Batch-load all owners in one query instead of one per trade
    user_ids = [tx.user_id for tx in transactions]
    users = (
        {u.id: u for u in User.query.filter(User.id.in_(user_ids)).all()}
        if user_ids else {}
    )

    result = []
    for tx in transactions:
        data = tx.to_dict(admin=True)
        owner = users.get(tx.user_id)
        data["user"] = {
            "id": owner.id,
            "username": owner.username,
            "full_name": owner.get_full_name(),
            "email": owner.email,
        } if owner else None
        result.append(data)

    return success_response(
        "Trades fetched",
        {
            "transactions": result,
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": (total + per_page - 1) // per_page,
        }
    )


@admin_trades_bp.route("/counts", methods=["GET"])
@jwt_required()
def get_trade_counts():
    """
    GET /api/v1/admin/trades/counts
    Returns trade counts grouped by status in a single query.
    """
    admin, err = _get_admin()
    if err:
        return err

    rows = (
        db.session.query(Transaction.status, func.count(Transaction.id))
        .group_by(Transaction.status)
        .all()
    )
    counts = {"pending": 0, "processing": 0, "approved": 0, "completed": 0, "rejected": 0}
    for status, count in rows:
        if status in counts:
            counts[status] = count

    return success_response("Counts fetched", {"counts": counts})


@admin_trades_bp.route("/<transaction_id>", methods=["GET"])
@jwt_required()
def get_trade(transaction_id):
    """
    GET /api/v1/admin/trades/<transaction_id>

    Full detail of one trade including user info and admin fields.
    """
    admin, err = _get_admin()
    if err:
        return err

    tx = Transaction.query.get(transaction_id)
    if not tx:
        return error_response("Transaction not found", 404)

    data = tx.to_dict(admin=True)
    owner = User.query.get(tx.user_id)
    data["user"] = {
        "id": owner.id,
        "username": owner.username,
        "full_name": owner.get_full_name(),
        "email": owner.email,
    } if owner else None

    return success_response("Transaction fetched", {"transaction": data})


@admin_trades_bp.route("/<transaction_id>/review", methods=["PATCH"])
@jwt_required()
def review_trade(transaction_id):
    """
    PATCH /api/v1/admin/trades/<transaction_id>/review

    Admin reviews a trade.

    Accepts multipart/form-data OR application/json.
    multipart is required when rejecting with an image attachment.
    JSON is fine for approve and complete (no file involved).

    Fields:
      action            — "approve", "reject", or "complete"
      rejection_reason  — required when action is "reject"
      admin_notes       — optional private notes for any action
      rejection_image   — optional file, only used when action is "reject"
    """
    admin, err = _get_admin()
    if err:
        return err

    # Support both multipart/form-data and application/json
    content_type = request.content_type or ""
    if "multipart/form-data" in content_type:
        data = request.form.to_dict()
        files = request.files
    else:
        data = request.get_json() or {}
        files = {}

    if not data or "action" not in data:
        return error_response("action is required", 422)

    action = data.get("action", "").strip().lower()
    if action not in ("process", "approve", "reject", "complete"):
        return error_response(
            "action must be 'process', 'approve', 'reject', or 'complete'", 422
        )

    admin_notes = data.get("admin_notes") or None

    try:
        if action == "process":
            tx, err = process_trade(transaction_id, admin_notes=admin_notes)

        elif action == "approve":
            tx, err = approve_trade(transaction_id, admin_notes=admin_notes)

        elif action == "reject":
            rejection_reason = data.get("rejection_reason", "").strip()
            if not rejection_reason:
                return error_response(
                    "rejection_reason is required when rejecting a trade", 422
                )
            rejection_image_file = files.get("rejection_image") if files else None
            tx, err = reject_trade(
                transaction_id,
                rejection_reason,
                admin_notes=admin_notes,
                rejection_image_file=rejection_image_file
            )

        else:  # complete
            tx, err = complete_trade(transaction_id, admin_notes=admin_notes)

        if err:
            return error_response(err, 422)

        # Map action string to audit constant
        audit_action_map = {
            "process":  TRADE_PROCESS,
            "approve":  TRADE_APPROVE,
            "reject":   TRADE_REJECT,
            "complete": TRADE_COMPLETE,
        }
        log_admin_action(
            admin_id=admin.id,
            action=audit_action_map[action],
            target_type="transaction",
            target_id=transaction_id,
            details={
                "order_id": tx.order_id,
                "new_status": tx.status,
                "trade_type": tx.trade_type,
                "user_id": str(tx.user_id),
                "payout_amount": float(tx.payout_amount) if tx.payout_amount else 0,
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

        tx_data = tx.to_dict(admin=True)
        owner = User.query.get(tx.user_id)
        tx_data["user"] = {
            "id": owner.id,
            "username": owner.username,
            "full_name": owner.get_full_name(),
            "email": owner.email,
        } if owner else None

        action_labels = {
            "process": "marked as processing",
            "approve": "approved",
            "reject": "rejected",
            "complete": "completed",
        }
        return success_response(
            f"Trade {action_labels.get(action, action)} successfully",
            {"transaction": tx_data}
        )

    except Exception as e:
        print(f"REVIEW TRADE ERROR: {e}")
        return server_error_response()