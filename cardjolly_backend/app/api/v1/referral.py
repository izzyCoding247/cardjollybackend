# Phase 9.2 — Referral Endpoint

from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.models import Referral, User, PlatformSettings
from app.utils.responses import (
    success_response,
    error_response,
    server_error_response,
)

referral_bp = Blueprint("referral", __name__)


@referral_bp.route("", methods=["GET"])
@jwt_required()
def get_referrals():
    """
    GET /api/v1/referrals

    Returns the authenticated user's referral data.

    Response includes:
      referral_code     — their unique code to share
      referral_link     — full signup URL with code pre-filled
      total_referrals   — how many people signed up using their code
      total_earnings    — lifetime NGN earned from referrals
      active_referrals  — referred users who have traded at least once
      pending_referrals — referred users who have not traded yet
      referrals         — full list with per-referral details
    """
    user_id = get_jwt_identity()

    user = User.query.get(user_id)
    if not user:
        return error_response("User not found", 404)

    try:
        from flask import current_app
        frontend_url = current_app.config.get(
            "FRONTEND_URL", "https://cardjolly.com"
        )

        referral_link = (
            f"{frontend_url}/register?ref={user.referral_code}"
            if user.referral_code else None
        )

        # All referrals where this user is the referrer
        referrals = Referral.query.filter_by(
            referrer_id=user_id
        ).order_by(Referral.created_at.desc()).all()

        total_earnings = sum(float(r.total_earned) for r in referrals)
        active_count = sum(1 for r in referrals if r.has_traded)
        pending_count = sum(1 for r in referrals if not r.has_traded)

        # Bulk-load all referred users in one query to avoid N+1
        referred_ids = [r.referred_id for r in referrals]
        users_by_id = {}
        if referred_ids:
            referred_users = User.query.filter(
                User.id.in_(referred_ids)
            ).all()
            users_by_id = {u.id: u for u in referred_users}

        referral_list = []
        for r in referrals:
            referred_user = users_by_id.get(r.referred_id)
            referral_list.append({
                "id": r.id,
                "username": referred_user.username if referred_user else "Unknown",
                "full_name": referred_user.get_full_name() if referred_user else None,
                "avatar_url": referred_user.avatar_url if referred_user else None,
                "joined_at": r.created_at.isoformat(),
                "has_traded": r.has_traded,
                "qualifying_trades_count": r.qualifying_trades_count,
                "total_earned_from_user": float(r.total_earned),
            })

        # Include reward amounts from PlatformSettings so the frontend
        # always shows the current values without hardcoding them.
        settings = PlatformSettings.get_settings()

        return success_response(
            "Referrals fetched",
            {
                "referral_code": user.referral_code,
                "referral_link": referral_link,
                "total_referrals": len(referrals),
                "total_earnings": total_earnings,
                "active_referrals": active_count,
                "pending_referrals": pending_count,
                "referrals": referral_list,
                "reward_settings": {
                    "first_trade_bonus": float(settings.referral_first_trade_bonus),
                    "subsequent_trade_percentage": float(
                        settings.referral_subsequent_trade_percentage
                    ),
                },
            }
        )
    except Exception as e:
        print(f"GET REFERRALS ERROR: {e}")
        return server_error_response()