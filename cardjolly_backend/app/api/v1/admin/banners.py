# Admin Banner Endpoints
#
# GET    /api/v1/admin/banners          — list all banners
# POST   /api/v1/admin/banners          — create a banner
# PATCH  /api/v1/admin/banners/<id>     — update a banner
# DELETE /api/v1/admin/banners/<id>     — delete a banner
# PATCH  /api/v1/admin/banners/reorder  — update display order

import uuid
from datetime import datetime
from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models import User
from app.models.banner import Banner
from app.utils.responses import (
    success_response,
    error_response,
    server_error_response,
)

admin_banners_bp = Blueprint(
    "admin_banners",
    __name__,
    url_prefix="/api/v1/admin/banners"
)


def is_admin(user):
    return user.role in ("admin", "sub_admin")


@admin_banners_bp.route("", methods=["GET"])
@jwt_required()
def list_banners():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        banners = Banner.query.order_by(
            Banner.display_order.asc(),
            Banner.created_at.asc()
        ).all()

        return success_response("Banners fetched", {
            "banners": [b.to_dict() for b in banners],
            "total": len(banners)
        })
    except Exception as e:
        print(f"LIST BANNERS ERROR: {e}")
        return server_error_response()


@admin_banners_bp.route("", methods=["POST"])
@jwt_required()
def create_banner():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        data = request.get_json() or {}
        title = (data.get("title") or "").strip()
        if not title:
            return error_response("title is required", 422)
        if len(title) > 100:
            return error_response("title must be 100 characters or less", 422)

        # Auto-assign display order as last
        max_order = db.session.query(
            db.func.max(Banner.display_order)
        ).scalar() or 0

        banner = Banner(
            id=str(uuid.uuid4()),
            title=title,
            description=(data.get("description") or "")[:300],
            action_url=(data.get("action_url") or "/")[:200],
            gradient=(data.get("gradient") or "linear-gradient(135deg, #6366f1 0%, #8b5cf6 100%)")[:200],
            image_url=(data.get("image_url") or None),
            is_active=data.get("is_active", True),
            display_order=max_order + 1,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        db.session.add(banner)
        db.session.commit()

        return success_response("Banner created", {"banner": banner.to_dict()}, 201)

    except Exception as e:
        db.session.rollback()
        print(f"CREATE BANNER ERROR: {e}")
        return server_error_response()


@admin_banners_bp.route("/reorder", methods=["PATCH"])
@jwt_required()
def reorder_banners():
    """
    PATCH /api/v1/admin/banners/reorder
    Body: { "order": ["id1", "id2", "id3"] }
    Sets display_order based on position in the array.
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        data = request.get_json() or {}
        order = data.get("order", [])

        if not isinstance(order, list):
            return error_response("order must be an array of IDs", 422)

        for idx, banner_id in enumerate(order):
            banner = Banner.query.get(banner_id)
            if banner:
                banner.display_order = idx
                banner.updated_at = datetime.utcnow()

        db.session.commit()
        return success_response("Banner order updated")

    except Exception as e:
        db.session.rollback()
        print(f"REORDER BANNERS ERROR: {e}")
        return server_error_response()


@admin_banners_bp.route("/<banner_id>", methods=["PATCH"])
@jwt_required()
def update_banner(banner_id):
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        banner = Banner.query.get(banner_id)
        if not banner:
            return error_response("Banner not found", 404)

        data = request.get_json() or {}
        if not data:
            return error_response("No fields provided", 400)

        if "title" in data:
            t = (data["title"] or "").strip()
            if not t:
                return error_response("title cannot be empty", 422)
            banner.title = t[:100]

        if "description" in data:
            banner.description = (data["description"] or "")[:300]

        if "action_url" in data:
            banner.action_url = (data["action_url"] or "/")[:200]

        if "gradient" in data:
            banner.gradient = (data["gradient"] or "")[:200]

        if "image_url" in data:
            banner.image_url = data["image_url"] or None

        if "is_active" in data:
            if not isinstance(data["is_active"], bool):
                return error_response("is_active must be true or false", 422)
            banner.is_active = data["is_active"]

        if "display_order" in data:
            try:
                banner.display_order = int(data["display_order"])
            except (TypeError, ValueError):
                return error_response("display_order must be a number", 422)

        banner.updated_at = datetime.utcnow()
        db.session.commit()

        return success_response("Banner updated", {"banner": banner.to_dict()})

    except Exception as e:
        db.session.rollback()
        print(f"UPDATE BANNER ERROR: {e}")
        return server_error_response()


@admin_banners_bp.route("/<banner_id>", methods=["DELETE"])
@jwt_required()
def delete_banner(banner_id):
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        banner = Banner.query.get(banner_id)
        if not banner:
            return error_response("Banner not found", 404)

        db.session.delete(banner)
        db.session.commit()

        return success_response("Banner deleted")

    except Exception as e:
        db.session.rollback()
        print(f"DELETE BANNER ERROR: {e}")
        return server_error_response()
