# Phase 7.1 — User Notification Endpoints

from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db, limiter
from app.models import Notification, User
from app.utils.responses import (
    success_response,
    error_response,
    server_error_response,
)

notification_bp = Blueprint("notification", __name__)


# ── List notifications ─────────────────────────────────────────────────────────

@notification_bp.route("", methods=["GET"])
@jwt_required()
def list_notifications():
    """
    GET /api/v1/notifications

    Returns the authenticated user's notifications, newest first.

    Query params:
      page      — default 1
      per_page  — default 20, max 50
      unread    — "true" to return only unread notifications
    """
    user_id = get_jwt_identity()

    query = Notification.query.filter_by(user_id=user_id)

    unread_only = request.args.get("unread", "").lower() == "true"
    if unread_only:
        query = query.filter_by(is_read=False)

    query = query.order_by(Notification.created_at.desc())

    try:
        page = int(request.args.get("page", 1))
        per_page = min(int(request.args.get("per_page", 20)), 50)
    except ValueError:
        page, per_page = 1, 20

    total = query.count()
    notifications = query.offset((page - 1) * per_page).limit(per_page).all()

    return success_response(
        "Notifications fetched",
        {
            "notifications": [n.to_dict() for n in notifications],
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": (total + per_page - 1) // per_page,
        }
    )


# ── Unread count ───────────────────────────────────────────────────────────────

@notification_bp.route("/unread-count", methods=["GET"])
@limiter.exempt
@jwt_required()
def get_unread_count():
    """
    GET /api/v1/notifications/unread-count

    Returns just the unread notification count.
    Polled by the navbar bell every 20 seconds.
    Lightweight — no pagination, no content.
    """
    user_id = get_jwt_identity()

    try:
        count = Notification.query.filter_by(
            user_id=user_id,
            is_read=False
        ).count()

        return success_response("Unread count fetched", {"count": count})
    except Exception as e:
        print(f"UNREAD COUNT ERROR: {e}")
        return server_error_response()


# ── Mark one as read ───────────────────────────────────────────────────────────

@notification_bp.route("/<notification_id>/read", methods=["PATCH"])
@jwt_required()
def mark_as_read(notification_id):
    """
    PATCH /api/v1/notifications/<notification_id>/read

    Marks a single notification as read.
    Returns 404 if it belongs to someone else.
    """
    user_id = get_jwt_identity()

    notification = Notification.query.filter_by(
        id=notification_id,
        user_id=user_id
    ).first()

    if not notification:
        return error_response("Notification not found", 404)

    if notification.is_read:
        return success_response(
            "Already read",
            {"notification": notification.to_dict()}
        )

    try:
        notification.is_read = True
        db.session.commit()
        return success_response(
            "Notification marked as read",
            {"notification": notification.to_dict()}
        )
    except Exception as e:
        db.session.rollback()
        print(f"MARK READ ERROR: {e}")
        return server_error_response()


# ── Mark all as read ───────────────────────────────────────────────────────────

@notification_bp.route("/read-all", methods=["POST"])
@jwt_required()
def mark_all_as_read():
    """
    POST /api/v1/notifications/read-all

    Marks every unread notification for this user as read.
    """
    user_id = get_jwt_identity()

    try:
        updated = Notification.query.filter_by(
            user_id=user_id,
            is_read=False
        ).update({"is_read": True})

        db.session.commit()

        return success_response(
            f"{updated} notification(s) marked as read",
            {"updated": updated}
        )
    except Exception as e:
        db.session.rollback()
        print(f"MARK ALL READ ERROR: {e}")
        return server_error_response()


# ── Delete one ─────────────────────────────────────────────────────────────────

@notification_bp.route("/<notification_id>", methods=["DELETE"])
@jwt_required()
def delete_notification(notification_id):
    """
    DELETE /api/v1/notifications/<notification_id>

    Permanently deletes a notification.
    Returns 404 if it belongs to someone else.
    """
    user_id = get_jwt_identity()

    notification = Notification.query.filter_by(
        id=notification_id,
        user_id=user_id
    ).first()

    if not notification:
        return error_response("Notification not found", 404)

    try:
        db.session.delete(notification)
        db.session.commit()
        return success_response("Notification deleted", {})
    except Exception as e:
        db.session.rollback()
        print(f"DELETE NOTIFICATION ERROR: {e}")
        return server_error_response()