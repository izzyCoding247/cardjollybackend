# Phase 11.2 — Site Settings Endpoints
#
# GET  /api/v1/admin/site-settings              — view all current site settings
# PATCH /api/v1/admin/site-settings             — update text fields
# PATCH /api/v1/admin/site-settings/logo        — upload logo to Cloudinary
# PATCH /api/v1/admin/site-settings/favicon     — upload favicon to Cloudinary
# PATCH /api/v1/admin/site-settings/og-image    — upload OG image to Cloudinary
# GET   /api/v1/admin/site-settings/hero-bg     — list hero background images
# POST  /api/v1/admin/site-settings/hero-bg     — upload a new hero bg image
# DELETE /api/v1/admin/site-settings/hero-bg/<id> — remove specific hero bg image
# PATCH /api/v1/admin/site-settings/hero-bg/reorder — save new display order
# PATCH /api/v1/admin/site-settings/hiw-image/<step> — upload HIW step image
# DELETE /api/v1/admin/site-settings/hiw-image/<step> — clear HIW step image

import uuid
from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models import PlatformSettings, User
from app.models.hero_bg_image import HeroBgImage
from app.utils.responses import (
    success_response,
    error_response,
    server_error_response,
)

site_settings_bp = Blueprint(
    "admin_site_settings",
    __name__,
    url_prefix="/api/v1/admin/site-settings"
)


def is_admin(user):
    return user.role in ("admin", "sub_admin")


# ── GET ────────────────────────────────────────────────────────────────────────

@site_settings_bp.route("", methods=["GET"])
@jwt_required()
def get_site_settings():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)
        settings = PlatformSettings.get_settings()
        return success_response("Site settings fetched", {
            "settings": _site_settings_dict(settings)
        })
    except Exception as e:
        print(f"GET SITE SETTINGS ERROR: {e}")
        return server_error_response()


# ── PATCH text fields ──────────────────────────────────────────────────────────

@site_settings_bp.route("", methods=["PATCH"])
@jwt_required()
def update_site_settings():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        data = request.get_json() or {}
        if not data:
            return error_response("No fields provided", 400)

        settings = PlatformSettings.query.first()

        # Branding text fields
        _set_str(settings, data, "site_name", 100)
        _set_str(settings, data, "tagline", 200)
        _set_str(settings, data, "primary_color", 20)

        # SEO
        _set_str(settings, data, "meta_title", 200)
        _set_str(settings, data, "meta_description", 500)
        _set_str(settings, data, "meta_keywords", 500)

        # Support
        _set_str(settings, data, "support_email", 200)
        _set_str(settings, data, "support_whatsapp", 50)
        _set_str(settings, data, "support_phone", 50)
        _set_str(settings, data, "support_hours", 200)

        # Social
        _set_str(settings, data, "social_twitter", 300)
        _set_str(settings, data, "social_instagram", 300)
        _set_str(settings, data, "social_facebook", 300)
        _set_str(settings, data, "social_telegram", 300)
        _set_str(settings, data, "social_youtube", 300)

        # Legal content — full text, no length limit
        if "terms_content" in data:
            settings.terms_content = data["terms_content"] or None
        if "privacy_content" in data:
            settings.privacy_content = data["privacy_content"] or None
        if "about_content" in data:
            settings.about_content = data["about_content"] or None

        # Announcement
        _set_str(settings, data, "announcement_text", 500)
        if "announcement_active" in data:
            if not isinstance(data["announcement_active"], bool):
                return error_response("announcement_active must be true or false", 422)
            settings.announcement_active = data["announcement_active"]

        # Maintenance
        if "maintenance_mode" in data:
            if not isinstance(data["maintenance_mode"], bool):
                return error_response("maintenance_mode must be true or false", 422)
            settings.maintenance_mode = data["maintenance_mode"]
        _set_str(settings, data, "maintenance_message", 500)

        # Bonus countdown
        if "bonus_expiry_days" in data:
            try:
                v = int(data["bonus_expiry_days"])
                if v < 0:
                    return error_response("bonus_expiry_days must be 0 or greater", 422)
                settings.bonus_expiry_days = v
            except (TypeError, ValueError):
                return error_response("bonus_expiry_days must be a whole number", 422)
        if "bonus_countdown_visible" in data:
            if not isinstance(data["bonus_countdown_visible"], bool):
                return error_response("bonus_countdown_visible must be true or false", 422)
            settings.bonus_countdown_visible = data["bonus_countdown_visible"]

        db.session.commit()
        PlatformSettings.invalidate_cache()
        from app.utils.revalidate import revalidate_nextjs
        revalidate_nextjs()
        return success_response("Site settings updated", {
            "settings": _site_settings_dict(settings)
        })

    except Exception as e:
        db.session.rollback()
        print(f"UPDATE SITE SETTINGS ERROR: {e}")
        return server_error_response()


# ── Logo upload ────────────────────────────────────────────────────────────────

@site_settings_bp.route("/logo", methods=["PATCH"])
@jwt_required()
def upload_logo():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        file = request.files.get("logo")
        if not file:
            return error_response("logo file is required", 400)

        from app.services.cloudinary_service import validate_image_file
        is_valid, err = validate_image_file(file)
        if not is_valid:
            return error_response(err, 400)

        import cloudinary.uploader
        result = cloudinary.uploader.upload(
            file,
            folder="rocketstrade/site/logo",
            public_id="site_logo",
            overwrite=True,
            resource_type="image",
        )

        settings = PlatformSettings.query.first()
        settings.logo_url = result.get("secure_url")
        settings.logo_public_id = result.get("public_id")
        db.session.commit()
        PlatformSettings.invalidate_cache()

        return success_response("Logo uploaded", {
            "logo_url": settings.logo_url
        })

    except Exception as e:
        db.session.rollback()
        print(f"UPLOAD LOGO ERROR: {e}")
        return server_error_response()


# ── Favicon upload ─────────────────────────────────────────────────────────────

@site_settings_bp.route("/favicon", methods=["PATCH"])
@jwt_required()
def upload_favicon():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        file = request.files.get("favicon")
        if not file:
            return error_response("favicon file is required", 400)

        from app.services.cloudinary_service import validate_image_file
        is_valid, err = validate_image_file(file)
        if not is_valid:
            return error_response(err, 400)

        import cloudinary.uploader
        result = cloudinary.uploader.upload(
            file,
            folder="rocketstrade/site",
            public_id="site_favicon",
            overwrite=True,
            resource_type="image",
        )

        settings = PlatformSettings.query.first()
        settings.favicon_url = result.get("secure_url")
        settings.favicon_public_id = result.get("public_id")
        db.session.commit()
        PlatformSettings.invalidate_cache()
        from app.utils.revalidate import revalidate_nextjs
        revalidate_nextjs()

        return success_response("Favicon uploaded", {
            "favicon_url": settings.favicon_url
        })

    except Exception as e:
        db.session.rollback()
        print(f"UPLOAD FAVICON ERROR: {e}")
        return server_error_response()


# ── OG Image upload ────────────────────────────────────────────────────────────

@site_settings_bp.route("/og-image", methods=["PATCH"])
@jwt_required()
def upload_og_image():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        file = request.files.get("og_image")
        if not file:
            return error_response("og_image file is required", 400)

        from app.services.cloudinary_service import validate_image_file
        is_valid, err = validate_image_file(file)
        if not is_valid:
            return error_response(err, 400)

        import cloudinary.uploader
        result = cloudinary.uploader.upload(
            file,
            folder="rocketstrade/site",
            public_id="site_og_image",
            overwrite=True,
            resource_type="image",
        )

        settings = PlatformSettings.query.first()
        settings.og_image_url = result.get("secure_url")
        settings.og_image_public_id = result.get("public_id")
        db.session.commit()
        PlatformSettings.invalidate_cache()
        from app.utils.revalidate import revalidate_nextjs
        revalidate_nextjs()

        return success_response("OG image uploaded", {
            "og_image_url": settings.og_image_url
        })

    except Exception as e:
        db.session.rollback()
        print(f"UPLOAD OG IMAGE ERROR: {e}")
        return server_error_response()


# ── Hero background images — full CRUD ─────────────────────────────────────────

@site_settings_bp.route("/hero-bg", methods=["GET"])
@jwt_required()
def list_hero_bg_images():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        images = HeroBgImage.query.order_by(
            HeroBgImage.display_order.asc(),
            HeroBgImage.created_at.asc()
        ).all()
        return success_response("Images fetched", {
            "images": [img.to_dict() for img in images]
        })
    except Exception as e:
        print(f"LIST HERO BG ERROR: {e}")
        return server_error_response()


@site_settings_bp.route("/hero-bg", methods=["POST"])
@jwt_required()
def upload_hero_bg():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        file = request.files.get("hero_bg")
        if not file:
            return error_response("hero_bg file is required", 400)

        from app.services.cloudinary_service import validate_image_file
        is_valid, err = validate_image_file(file)
        if not is_valid:
            return error_response(err, 400)

        import cloudinary.uploader
        short_id = str(uuid.uuid4())[:8]
        result = cloudinary.uploader.upload(
            file,
            folder="rocketstrade/site/hero",
            public_id=f"hero_bg_{short_id}",
            resource_type="image",
        )

        count = HeroBgImage.query.count()
        new_image = HeroBgImage(
            image_url=result.get("secure_url"),
            public_id=result.get("public_id"),
            display_order=count,
        )
        db.session.add(new_image)
        db.session.commit()

        return success_response("Image uploaded", {
            "image": new_image.to_dict()
        })

    except Exception as e:
        db.session.rollback()
        print(f"UPLOAD HERO BG ERROR: {e}")
        return server_error_response()


@site_settings_bp.route("/hero-bg/reorder", methods=["PATCH"])
@jwt_required()
def reorder_hero_bg_images():
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        data = request.get_json() or {}
        order = data.get("order", [])

        for item in order:
            img = HeroBgImage.query.get(item.get("id"))
            if img:
                img.display_order = int(item.get("display_order", 0))

        db.session.commit()
        return success_response("Order saved", {})

    except Exception as e:
        db.session.rollback()
        print(f"REORDER HERO BG ERROR: {e}")
        return server_error_response()


@site_settings_bp.route("/hero-bg/<image_id>", methods=["DELETE"])
@jwt_required()
def delete_hero_bg_image(image_id):
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        image = HeroBgImage.query.get(image_id)
        if not image:
            return error_response("Image not found", 404)

        db.session.delete(image)
        db.session.commit()
        return success_response("Image removed", {"id": image_id})

    except Exception as e:
        db.session.rollback()
        print(f"DELETE HERO BG IMAGE ERROR: {e}")
        return server_error_response()


# ── How It Works step image upload ─────────────────────────────────────────────

@site_settings_bp.route("/hiw-image/<int:step>", methods=["PATCH"])
@jwt_required()
def upload_hiw_image(step):
    try:
        if step not in (1, 2, 3):
            return error_response("step must be 1, 2, or 3", 400)

        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        file = request.files.get("hiw_image")
        if not file:
            return error_response("hiw_image file is required", 400)

        from app.services.cloudinary_service import validate_image_file
        is_valid, err = validate_image_file(file)
        if not is_valid:
            return error_response(err, 400)

        import cloudinary.uploader
        result = cloudinary.uploader.upload(
            file,
            folder="rocketstrade/site",
            public_id=f"hiw_step{step}_image",
            overwrite=True,
            resource_type="image",
        )

        settings = PlatformSettings.query.first()
        url_key = f"hiw_step{step}_image_url"
        pid_key = f"hiw_step{step}_image_public_id"
        setattr(settings, url_key, result.get("secure_url"))
        setattr(settings, pid_key, result.get("public_id"))
        db.session.commit()
        PlatformSettings.invalidate_cache()

        return success_response(f"Step {step} image uploaded", {
            url_key: getattr(settings, url_key)
        })

    except Exception as e:
        db.session.rollback()
        print(f"UPLOAD HIW IMAGE ERROR: {e}")
        return server_error_response()


@site_settings_bp.route("/hiw-image/<int:step>", methods=["DELETE"])
@jwt_required()
def delete_hiw_image(step):
    try:
        if step not in (1, 2, 3):
            return error_response("step must be 1, 2, or 3", 400)

        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        settings = PlatformSettings.query.first()
        url_key = f"hiw_step{step}_image_url"
        pid_key = f"hiw_step{step}_image_public_id"
        setattr(settings, url_key, None)
        setattr(settings, pid_key, None)
        db.session.commit()
        PlatformSettings.invalidate_cache()

        return success_response(f"Step {step} image removed", {
            url_key: None
        })

    except Exception as e:
        db.session.rollback()
        print(f"DELETE HIW IMAGE ERROR: {e}")
        return server_error_response()


# ── Helpers ────────────────────────────────────────────────────────────────────

def _set_str(settings, data, key, max_len):
    if key in data:
        val = (data[key] or "").strip()
        setattr(settings, key, val[:max_len] if val else None)


def _site_settings_dict(settings):
    return {
        "site_name": settings.site_name or "CardJolly",
        "tagline": settings.tagline or "",
        "logo_url": settings.logo_url,
        "favicon_url": settings.favicon_url,
        "primary_color": settings.primary_color or "#6366f1",
        "meta_title": settings.meta_title or "",
        "meta_description": settings.meta_description or "",
        "meta_keywords": settings.meta_keywords or "",
        "og_image_url": settings.og_image_url,
        "support_email": settings.support_email or "",
        "support_whatsapp": settings.support_whatsapp or "",
        "support_phone": settings.support_phone or "",
        "support_hours": settings.support_hours or "",
        "social_twitter": settings.social_twitter or "",
        "social_instagram": settings.social_instagram or "",
        "social_facebook": settings.social_facebook or "",
        "social_telegram": settings.social_telegram or "",
        "social_youtube": settings.social_youtube or "",
        "terms_content": settings.terms_content or "",
        "privacy_content": settings.privacy_content or "",
        "about_content": settings.about_content or "",
        "announcement_text": settings.announcement_text or "",
        "announcement_active": settings.announcement_active,
        "maintenance_mode": settings.maintenance_mode,
        "maintenance_message": settings.maintenance_message or "",
        # Preview page visuals — hero bg images (separate table)
        "hero_bg_images": [
            img.to_dict() for img in HeroBgImage.query.order_by(
                HeroBgImage.display_order.asc(),
                HeroBgImage.created_at.asc()
            ).all()
        ],
        # Preview page visuals — how it works step images
        "hiw_step1_image_url": settings.hiw_step1_image_url,
        "hiw_step2_image_url": settings.hiw_step2_image_url,
        "hiw_step3_image_url": settings.hiw_step3_image_url,
        # Bonus countdown
        "bonus_expiry_days": int(settings.bonus_expiry_days),
        "bonus_countdown_visible": settings.bonus_countdown_visible,
    }