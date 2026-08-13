# Phase 11.2 — Public Endpoints (no auth required)
#
# GET /api/v1/public/settings  — site name, contacts, social links, legal content
# GET /api/v1/public/faq       — active FAQ items in display order

from flask import Blueprint
from app.models import PlatformSettings
from app.models.faq_item import FAQItem
from app.models.banner import Banner
from app.models.hero_bg_image import HeroBgImage
from app.models.review import Review
from app.utils.responses import success_response, server_error_response

public_bp = Blueprint("public", __name__)


@public_bp.route("/settings", methods=["GET"])
def get_public_settings():
    """
    Returns all public-facing site settings.
    No authentication required — used by public pages and AppProvider.
    """
    try:
        s = PlatformSettings.get_settings()
        return success_response("Settings fetched", {
            "settings": {
                "site_name": s.site_name or "CardJolly",
                "tagline": s.tagline or "",
                "logo_url": s.logo_url,
                "favicon_url": s.favicon_url,
                "primary_color": s.primary_color or "#6366f1",
                "meta_title": s.meta_title or "",
                "meta_description": s.meta_description or "",
                "og_image_url": s.og_image_url,
                "support_email": s.support_email or "",
                "support_whatsapp": s.support_whatsapp or "",
                "support_phone": s.support_phone or "",
                "support_hours": s.support_hours or "",
                "social_twitter": s.social_twitter or "",
                "social_instagram": s.social_instagram or "",
                "social_facebook": s.social_facebook or "",
                "social_telegram": s.social_telegram or "",
                "social_youtube": s.social_youtube or "",
                "terms_content": s.terms_content or "",
                "privacy_content": s.privacy_content or "",
                "about_content": s.about_content or "",
                "announcement_text": s.announcement_text or "",
                "announcement_active": s.announcement_active,
                "maintenance_mode": s.maintenance_mode,
                "maintenance_message": s.maintenance_message or "",
                "registration_enabled": s.registration_enabled,
                "bank_transfer_expiry_minutes": s.bank_transfer_expiry_minutes,
                "phone_bonus_amount": float(s.phone_bonus_amount or 0),
                "referral_first_trade_bonus": float(s.referral_first_trade_bonus or 0),
                "bonus_expiry_days": int(s.bonus_expiry_days or 0),
                "bonus_countdown_visible": s.bonus_countdown_visible,
                # Preview page visuals
                "hero_bg_images": [
                    img.image_url for img in HeroBgImage.query.order_by(
                        HeroBgImage.display_order.asc(),
                        HeroBgImage.created_at.asc()
                    ).all()
                ],
                "hiw_step1_image_url": s.hiw_step1_image_url,
                "hiw_step2_image_url": s.hiw_step2_image_url,
                "hiw_step3_image_url": s.hiw_step3_image_url,
                "banners": [
                    b.to_dict() for b in Banner.query.filter_by(is_active=True).order_by(
                        Banner.display_order.asc(), Banner.created_at.asc()
                    ).all()
                ],
            }
        })
    except Exception as e:
        print(f"GET PUBLIC SETTINGS ERROR: {e}")
        return server_error_response()


@public_bp.route("/reviews", methods=["GET"])
def get_public_reviews():
    """
    Returns all active reviews in display order.
    No authentication required — used by the preview/landing page.
    """
    try:
        reviews = Review.query.filter_by(is_active=True).order_by(
            Review.display_order.asc(),
            Review.created_at.asc()
        ).all()

        return success_response("Reviews fetched", {
            "reviews": [r.to_dict() for r in reviews],
            "total": len(reviews),
        })
    except Exception as e:
        print(f"GET PUBLIC REVIEWS ERROR: {e}")
        return server_error_response()


@public_bp.route("/faq", methods=["GET"])
def get_public_faq():
    """
    Returns all active FAQ items in display order.
    No authentication required — used by public /faq page.
    """
    try:
        items = FAQItem.query.filter_by(is_active=True).order_by(
            FAQItem.display_order.asc(),
            FAQItem.created_at.asc()
        ).all()

        return success_response("FAQ fetched", {
            "items": [i.to_dict() for i in items],
            "total": len(items)
        })
    except Exception as e:
        print(f"GET PUBLIC FAQ ERROR: {e}")
        return server_error_response()