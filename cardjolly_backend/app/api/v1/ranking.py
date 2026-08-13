# Phase 8.2 — Ranking Endpoint

from flask import Blueprint
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.models import Ranking, User, PlatformSettings
from app.utils.responses import success_response, error_response, server_error_response

ranking_bp = Blueprint("ranking", __name__)


@ranking_bp.route("", methods=["GET"])
@jwt_required()
def get_ranking():
    """
    GET /api/v1/ranking

    Returns the authenticated user's full ranking data including
    progress to next tier, cashback percentage, leaderboard position,
    and all tier thresholds for the ranking page UI.
    """
    user_id = get_jwt_identity()

    user = User.query.get(user_id)
    if not user:
        return error_response("User not found", 404)

    ranking = Ranking.query.filter_by(user_id=user_id).first()
    if not ranking:
        return error_response("Ranking not found", 404)

    try:
        settings = PlatformSettings.get_settings()

        tier_thresholds = {
            "Bronze": 0,
            "Silver": float(settings.silver_upgrade_threshold),
            "Gold": float(settings.gold_upgrade_threshold),
            "Diamond": float(settings.diamond_upgrade_threshold),
            "Platinum": float(settings.platinum_upgrade_threshold),
        }

        current_threshold = tier_thresholds.get(ranking.tier, 0)
        next_tier = ranking.get_next_tier()
        next_threshold = tier_thresholds.get(next_tier, 0) if next_tier else None

        if next_tier and next_threshold:
            progress_pct = ranking.progress_to_next_tier(
                current_threshold, next_threshold
            )
            amount_to_next = max(
                0, next_threshold - float(ranking.total_traded_ngn)
            )
        else:
            progress_pct = 100.0
            amount_to_next = 0

        # Leaderboard position
        higher_count = Ranking.query.filter(
            Ranking.total_traded_ngn > ranking.total_traded_ngn
        ).count()
        leaderboard_position = higher_count + 1

        cashback_percentages = {
            "Bronze": 0,
            "Silver": float(settings.silver_cashback_percentage),
            "Gold": float(settings.gold_cashback_percentage),
            "Diamond": float(settings.diamond_cashback_percentage),
            "Platinum": float(settings.platinum_cashback_percentage),
        }

        return success_response(
            "Ranking fetched",
            {
                "ranking": {
                    **ranking.to_dict(),
                    "progress_percentage": progress_pct,
                    "amount_to_next_tier": round(amount_to_next, 2),
                    "current_threshold": current_threshold,
                    "next_threshold": next_threshold,
                    "cashback_percentage": settings.get_cashback_percentage(
                        ranking.tier
                    ),
                    "leaderboard_position": leaderboard_position,
                    "tier_thresholds": tier_thresholds,
                    "cashback_percentages": cashback_percentages,
                }
            }
        )
    except Exception as e:
        print(f"GET RANKING ERROR: {e}")
        return server_error_response()