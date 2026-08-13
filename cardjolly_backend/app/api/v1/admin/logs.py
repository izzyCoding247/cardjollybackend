from flask import Blueprint, request
from collections import namedtuple
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from app.models import AdminLog, User
from app.utils.responses import success_response, error_response

admin_logs_bp = Blueprint("admin_logs", __name__)


_AdminClaims = namedtuple("_AdminClaims", ["id", "role"])


def _get_admin():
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


@admin_logs_bp.route("", methods=["GET"])
@jwt_required()
def list_logs():
    """
    GET /api/v1/admin/logs

    Returns admin action audit logs, newest first.

    Query params:
      admin_id    — filter by which admin performed the action
      action      — filter by action type (e.g. trade_approve, user_ban)
      target_type — filter by record type (transaction, user, withdrawal)
      target_id   — filter by specific record UUID
      page        — default 1
      per_page    — default 30, max 100
    """
    admin, err = _get_admin()
    if err:
        return err

    query = AdminLog.query

    admin_id_filter = request.args.get("admin_id")
    if admin_id_filter:
        query = query.filter_by(admin_id=admin_id_filter)

    action_filter = request.args.get("action")
    if action_filter:
        query = query.filter_by(action=action_filter)

    target_type_filter = request.args.get("target_type")
    if target_type_filter:
        query = query.filter_by(target_type=target_type_filter)

    target_id_filter = request.args.get("target_id")
    if target_id_filter:
        query = query.filter_by(target_id=target_id_filter)

    query = query.order_by(AdminLog.created_at.desc())

    try:
        page = int(request.args.get("page", 1))
        per_page = min(int(request.args.get("per_page", 30)), 100)
    except ValueError:
        page, per_page = 1, 30

    total = query.count()
    logs = query.offset((page - 1) * per_page).limit(per_page).all()

    # Batch-load admin names in one query
    admin_ids = list({log.admin_id for log in logs})
    admins = {
        u.id: {"id": u.id, "username": u.username, "full_name": u.get_full_name()}
        for u in User.query.filter(User.id.in_(admin_ids)).all()
    } if admin_ids else {}

    result = []
    for log in logs:
        entry = log.to_dict()
        entry["admin"] = admins.get(log.admin_id)
        result.append(entry)

    return success_response(
        "Audit logs fetched",
        {
            "logs": result,
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": (total + per_page - 1) // per_page,
        }
    )
