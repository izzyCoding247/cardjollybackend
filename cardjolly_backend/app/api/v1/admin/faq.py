# Phase 11.2 — FAQ Management Endpoints (Admin)
#
# GET    /api/v1/admin/faq          — list all FAQ items
# POST   /api/v1/admin/faq          — create FAQ item
# PATCH  /api/v1/admin/faq/<id>     — update FAQ item
# DELETE /api/v1/admin/faq/<id>     — delete FAQ item
# PATCH  /api/v1/admin/faq/reorder  — update display order

import uuid
from datetime import datetime
from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models import User
from app.models.faq_item import FAQItem
from app.utils.responses import (
    success_response,
    error_response,
    server_error_response,
)

admin_faq_bp = Blueprint("admin_faq", __name__)


def is_admin(user):
    return user.role in ("admin", "sub_admin")


@admin_faq_bp.route("", methods=["GET"])
@jwt_required()
def list_faq():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        items = FAQItem.query.order_by(
            FAQItem.display_order.asc(),
            FAQItem.created_at.asc()
        ).all()

        return success_response("FAQ items fetched", {
            "items": [i.to_dict(admin=True) for i in items],
            "total": len(items)
        })
    except Exception as e:
        print(f"LIST FAQ ERROR: {e}")
        return server_error_response()


@admin_faq_bp.route("", methods=["POST"])
@jwt_required()
def create_faq():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        data = request.get_json() or {}
        question = (data.get("question") or "").strip()
        answer = (data.get("answer") or "").strip()

        if not question:
            return error_response("question is required", 422)
        if not answer:
            return error_response("answer is required", 422)
        if len(question) > 500:
            return error_response("question must be 500 characters or less", 422)

        # Auto-assign display order as last
        max_order = db.session.query(
            db.func.max(FAQItem.display_order)
        ).scalar() or 0

        item = FAQItem(
            id=str(uuid.uuid4()),
            question=question,
            answer=answer,
            display_order=max_order + 1,
            is_active=data.get("is_active", True),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        db.session.add(item)
        db.session.commit()

        return success_response(
            "FAQ item created",
            {"item": item.to_dict(admin=True)},
            201
        )
    except Exception as e:
        db.session.rollback()
        print(f"CREATE FAQ ERROR: {e}")
        return server_error_response()


@admin_faq_bp.route("/<item_id>", methods=["PATCH"])
@jwt_required()
def update_faq(item_id):
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        item = FAQItem.query.get(item_id)
        if not item:
            return error_response("FAQ item not found", 404)

        data = request.get_json() or {}
        if not data:
            return error_response("No fields provided", 400)

        if "question" in data:
            q = (data["question"] or "").strip()
            if not q:
                return error_response("question cannot be empty", 422)
            item.question = q[:500]

        if "answer" in data:
            a = (data["answer"] or "").strip()
            if not a:
                return error_response("answer cannot be empty", 422)
            item.answer = a

        if "is_active" in data:
            if not isinstance(data["is_active"], bool):
                return error_response("is_active must be true or false", 422)
            item.is_active = data["is_active"]

        if "display_order" in data:
            try:
                item.display_order = int(data["display_order"])
            except (TypeError, ValueError):
                return error_response("display_order must be a number", 422)

        item.updated_at = datetime.utcnow()
        db.session.commit()

        return success_response("FAQ item updated", {"item": item.to_dict(admin=True)})

    except Exception as e:
        db.session.rollback()
        print(f"UPDATE FAQ ERROR: {e}")
        return server_error_response()


@admin_faq_bp.route("/<item_id>", methods=["DELETE"])
@jwt_required()
def delete_faq(item_id):
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        item = FAQItem.query.get(item_id)
        if not item:
            return error_response("FAQ item not found", 404)

        db.session.delete(item)
        db.session.commit()

        return success_response("FAQ item deleted")

    except Exception as e:
        db.session.rollback()
        print(f"DELETE FAQ ERROR: {e}")
        return server_error_response()


@admin_faq_bp.route("/reorder", methods=["PATCH"])
@jwt_required()
def reorder_faq():
    """
    PATCH /api/v1/admin/faq/reorder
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

        for idx, item_id in enumerate(order):
            item = FAQItem.query.get(item_id)
            if item:
                item.display_order = idx
                item.updated_at = datetime.utcnow()

        db.session.commit()
        return success_response("FAQ order updated")

    except Exception as e:
        db.session.rollback()
        print(f"REORDER FAQ ERROR: {e}")
        return server_error_response()