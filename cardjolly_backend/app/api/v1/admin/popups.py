# Admin Popup Modal Endpoints
#
# GET    /api/v1/admin/popups           — list all popup modals
# POST   /api/v1/admin/popups           — create a popup modal
# PATCH  /api/v1/admin/popups/reorder   — update display order
# PATCH  /api/v1/admin/popups/<id>      — update a popup modal
# DELETE /api/v1/admin/popups/<id>      — delete a popup modal

import uuid
from datetime import datetime
from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models import User
from app.models.popup_modal import PopupModal
from app.utils.responses import (
    success_response,
    error_response,
    server_error_response,
)

admin_popups_bp = Blueprint(
    "admin_popups",
    __name__,
    url_prefix="/api/v1/admin/popups"
)

VALID_PAGES = {"home", "sell", "wallet", "profile", "transactions", "referrals", "all"}
VALID_AUDIENCES = {"all", "phone_unverified_bonus_unclaimed", "phone_unverified", "new_users"}
VALID_FREQUENCIES = {"every_visit", "once_per_session", "once_ever"}


def is_admin(user):
    return user.role in ("admin", "sub_admin")


@admin_popups_bp.route("", methods=["GET"])
@jwt_required()
def list_popups():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        popups = PopupModal.query.order_by(
            PopupModal.display_order.asc(),
            PopupModal.created_at.asc()
        ).all()

        return success_response("Popups fetched", {
            "popups": [p.to_dict() for p in popups],
            "total": len(popups)
        })
    except Exception as e:
        print(f"LIST POPUPS ERROR: {e}")
        return server_error_response()


@admin_popups_bp.route("", methods=["POST"])
@jwt_required()
def create_popup():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        data = request.get_json() or {}
        name = (data.get("name") or "").strip()
        if not name:
            return error_response("name is required", 422)
        if len(name) > 100:
            return error_response("name must be 100 characters or less", 422)

        target_page = data.get("target_page", "home")
        if target_page not in VALID_PAGES:
            return error_response(f"target_page must be one of: {', '.join(VALID_PAGES)}", 422)

        audience = data.get("audience", "all")
        if audience not in VALID_AUDIENCES:
            return error_response(f"audience must be one of: {', '.join(VALID_AUDIENCES)}", 422)

        frequency = data.get("frequency", "every_visit")
        if frequency not in VALID_FREQUENCIES:
            return error_response(f"frequency must be one of: {', '.join(VALID_FREQUENCIES)}", 422)

        max_order = db.session.query(
            db.func.max(PopupModal.display_order)
        ).scalar() or 0

        popup = PopupModal(
            id=str(uuid.uuid4()),
            name=name,
            image_url=(data.get("image_url") or None),
            title=(data.get("title") or None),
            body=(data.get("body") or None),
            button_label=(data.get("button_label") or None),
            button_url=(data.get("button_url") or None),
            target_page=target_page,
            audience=audience,
            frequency=frequency,
            is_active=data.get("is_active", True),
            display_order=max_order + 1,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        db.session.add(popup)
        db.session.commit()

        return success_response("Popup created", {"popup": popup.to_dict()}, 201)

    except Exception as e:
        db.session.rollback()
        print(f"CREATE POPUP ERROR: {e}")
        return server_error_response()


@admin_popups_bp.route("/reorder", methods=["PATCH"])
@jwt_required()
def reorder_popups():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        data = request.get_json() or {}
        order = data.get("order", [])

        if not isinstance(order, list):
            return error_response("order must be an array of IDs", 422)

        for idx, popup_id in enumerate(order):
            popup = PopupModal.query.get(popup_id)
            if popup:
                popup.display_order = idx
                popup.updated_at = datetime.utcnow()

        db.session.commit()
        return success_response("Popup order updated")

    except Exception as e:
        db.session.rollback()
        print(f"REORDER POPUPS ERROR: {e}")
        return server_error_response()


@admin_popups_bp.route("/<popup_id>", methods=["PATCH"])
@jwt_required()
def update_popup(popup_id):
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        popup = PopupModal.query.get(popup_id)
        if not popup:
            return error_response("Popup not found", 404)

        data = request.get_json() or {}
        if not data:
            return error_response("No fields provided", 400)

        if "name" in data:
            n = (data["name"] or "").strip()
            if not n:
                return error_response("name cannot be empty", 422)
            popup.name = n[:100]

        if "image_url" in data:
            popup.image_url = data["image_url"] or None

        if "title" in data:
            popup.title = (data["title"] or None)

        if "body" in data:
            popup.body = (data["body"] or None)

        if "button_label" in data:
            popup.button_label = (data["button_label"] or None)

        if "button_url" in data:
            popup.button_url = (data["button_url"] or None)

        if "target_page" in data:
            if data["target_page"] not in VALID_PAGES:
                return error_response(f"target_page must be one of: {', '.join(VALID_PAGES)}", 422)
            popup.target_page = data["target_page"]

        if "audience" in data:
            if data["audience"] not in VALID_AUDIENCES:
                return error_response(f"audience must be one of: {', '.join(VALID_AUDIENCES)}", 422)
            popup.audience = data["audience"]

        if "frequency" in data:
            if data["frequency"] not in VALID_FREQUENCIES:
                return error_response(f"frequency must be one of: {', '.join(VALID_FREQUENCIES)}", 422)
            popup.frequency = data["frequency"]

        if "is_active" in data:
            if not isinstance(data["is_active"], bool):
                return error_response("is_active must be true or false", 422)
            popup.is_active = data["is_active"]

        if "display_order" in data:
            try:
                popup.display_order = int(data["display_order"])
            except (TypeError, ValueError):
                return error_response("display_order must be a number", 422)

        popup.updated_at = datetime.utcnow()
        db.session.commit()

        return success_response("Popup updated", {"popup": popup.to_dict()})

    except Exception as e:
        db.session.rollback()
        print(f"UPDATE POPUP ERROR: {e}")
        return server_error_response()


@admin_popups_bp.route("/<popup_id>", methods=["DELETE"])
@jwt_required()
def delete_popup(popup_id):
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        popup = PopupModal.query.get(popup_id)
        if not popup:
            return error_response("Popup not found", 404)

        db.session.delete(popup)
        db.session.commit()

        return success_response("Popup deleted")

    except Exception as e:
        db.session.rollback()
        print(f"DELETE POPUP ERROR: {e}")
        return server_error_response()
