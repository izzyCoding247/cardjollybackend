# Admin Reviews Endpoints
#
# GET    /api/v1/admin/reviews             — list all reviews (admin view, inc. inactive)
# POST   /api/v1/admin/reviews             — create a review
# PATCH  /api/v1/admin/reviews/reorder     — update display order
# PATCH  /api/v1/admin/reviews/<id>        — update text fields / active toggle
# PATCH  /api/v1/admin/reviews/<id>/image  — upload or replace avatar image
# DELETE /api/v1/admin/reviews/<id>/image  — remove avatar image
# DELETE /api/v1/admin/reviews/<id>        — delete review entirely

import uuid
from datetime import datetime
from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models import User
from app.models.review import Review
from app.utils.responses import (
    success_response,
    error_response,
    server_error_response,
)

admin_reviews_bp = Blueprint(
    "admin_reviews",
    __name__,
    url_prefix="/api/v1/admin/reviews"
)


def is_admin(user):
    return user.role in ("admin", "sub_admin")


# ── GET all ────────────────────────────────────────────────────────────────────

@admin_reviews_bp.route("", methods=["GET"])
@jwt_required()
def list_reviews():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        reviews = Review.query.order_by(
            Review.display_order.asc(),
            Review.created_at.asc()
        ).all()

        return success_response("Reviews fetched", {
            "reviews": [r.to_dict() for r in reviews],
            "total": len(reviews),
        })
    except Exception as e:
        print(f"LIST REVIEWS ERROR: {e}")
        return server_error_response()


# ── POST create ────────────────────────────────────────────────────────────────

@admin_reviews_bp.route("", methods=["POST"])
@jwt_required()
def create_review():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        data = request.get_json() or {}

        name = (data.get("reviewer_name") or "").strip()
        if not name:
            return error_response("reviewer_name is required", 422)
        if len(name) > 100:
            return error_response("reviewer_name must be 100 characters or less", 422)

        review_text = (data.get("review_text") or "").strip()
        if not review_text:
            return error_response("review_text is required", 422)

        stars = data.get("stars", 5)
        try:
            stars = int(stars)
            if stars < 1 or stars > 5:
                return error_response("stars must be between 1 and 5", 422)
        except (TypeError, ValueError):
            return error_response("stars must be a number", 422)

        max_order = db.session.query(db.func.max(Review.display_order)).scalar() or 0

        review = Review(
            reviewer_name=name,
            reviewer_rank=(data.get("reviewer_rank") or "")[:100],
            review_text=review_text[:500],
            stars=stars,
            is_active=data.get("is_active", True),
            display_order=max_order + 1,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        db.session.add(review)
        db.session.commit()

        return success_response("Review created", {"review": review.to_dict()}, 201)

    except Exception as e:
        db.session.rollback()
        print(f"CREATE REVIEW ERROR: {e}")
        return server_error_response()


# ── PATCH reorder (static route — must come before /<id>) ─────────────────────

@admin_reviews_bp.route("/reorder", methods=["PATCH"])
@jwt_required()
def reorder_reviews():
    """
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

        for idx, review_id in enumerate(order):
            review = Review.query.get(review_id)
            if review:
                review.display_order = idx
                review.updated_at = datetime.utcnow()

        db.session.commit()
        return success_response("Review order updated")

    except Exception as e:
        db.session.rollback()
        print(f"REORDER REVIEWS ERROR: {e}")
        return server_error_response()


# ── PATCH update text fields / is_active ──────────────────────────────────────

@admin_reviews_bp.route("/<review_id>", methods=["PATCH"])
@jwt_required()
def update_review(review_id):
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        review = Review.query.get(review_id)
        if not review:
            return error_response("Review not found", 404)

        data = request.get_json() or {}
        if not data:
            return error_response("No fields provided", 400)

        if "reviewer_name" in data:
            n = (data["reviewer_name"] or "").strip()
            if not n:
                return error_response("reviewer_name cannot be empty", 422)
            review.reviewer_name = n[:100]

        if "reviewer_rank" in data:
            review.reviewer_rank = (data["reviewer_rank"] or "")[:100]

        if "review_text" in data:
            t = (data["review_text"] or "").strip()
            if not t:
                return error_response("review_text cannot be empty", 422)
            review.review_text = t[:500]

        if "stars" in data:
            try:
                s = int(data["stars"])
                if s < 1 or s > 5:
                    return error_response("stars must be between 1 and 5", 422)
                review.stars = s
            except (TypeError, ValueError):
                return error_response("stars must be a number", 422)

        if "is_active" in data:
            if not isinstance(data["is_active"], bool):
                return error_response("is_active must be true or false", 422)
            review.is_active = data["is_active"]

        review.updated_at = datetime.utcnow()
        db.session.commit()

        return success_response("Review updated", {"review": review.to_dict()})

    except Exception as e:
        db.session.rollback()
        print(f"UPDATE REVIEW ERROR: {e}")
        return server_error_response()


# ── PATCH upload avatar image ──────────────────────────────────────────────────

@admin_reviews_bp.route("/<review_id>/image", methods=["PATCH"])
@jwt_required()
def upload_review_image(review_id):
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        review = Review.query.get(review_id)
        if not review:
            return error_response("Review not found", 404)

        file = request.files.get("image")
        if not file:
            return error_response("image file is required", 400)

        from app.services.cloudinary_service import validate_image_file
        is_valid, err = validate_image_file(file)
        if not is_valid:
            return error_response(err, 400)

        import cloudinary.uploader

        # Remove old Cloudinary asset before uploading new one
        if review.image_public_id:
            try:
                cloudinary.uploader.destroy(review.image_public_id)
            except Exception:
                pass

        short_id = str(uuid.uuid4())[:8]
        result = cloudinary.uploader.upload(
            file,
            folder="rocketstrade/reviews",
            public_id=f"review_{short_id}",
            resource_type="image",
        )

        review.image_url = result.get("secure_url")
        review.image_public_id = result.get("public_id")
        review.updated_at = datetime.utcnow()
        db.session.commit()

        return success_response("Image uploaded", {"image_url": review.image_url})

    except Exception as e:
        db.session.rollback()
        print(f"UPLOAD REVIEW IMAGE ERROR: {e}")
        return server_error_response()


# ── DELETE avatar image ────────────────────────────────────────────────────────

@admin_reviews_bp.route("/<review_id>/image", methods=["DELETE"])
@jwt_required()
def delete_review_image(review_id):
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        review = Review.query.get(review_id)
        if not review:
            return error_response("Review not found", 404)

        import cloudinary.uploader
        if review.image_public_id:
            try:
                cloudinary.uploader.destroy(review.image_public_id)
            except Exception:
                pass

        review.image_url = None
        review.image_public_id = None
        review.updated_at = datetime.utcnow()
        db.session.commit()

        return success_response("Image removed", {"image_url": None})

    except Exception as e:
        db.session.rollback()
        print(f"DELETE REVIEW IMAGE ERROR: {e}")
        return server_error_response()


# ── DELETE review entirely ─────────────────────────────────────────────────────

@admin_reviews_bp.route("/<review_id>", methods=["DELETE"])
@jwt_required()
def delete_review(review_id):
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        review = Review.query.get(review_id)
        if not review:
            return error_response("Review not found", 404)

        import cloudinary.uploader
        if review.image_public_id:
            try:
                cloudinary.uploader.destroy(review.image_public_id)
            except Exception:
                pass

        db.session.delete(review)
        db.session.commit()

        return success_response("Review deleted")

    except Exception as e:
        db.session.rollback()
        print(f"DELETE REVIEW ERROR: {e}")
        return server_error_response()
