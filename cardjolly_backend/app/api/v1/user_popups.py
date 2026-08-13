# User-facing Popup Modal Endpoints
#
# GET  /api/v1/popups              — returns active popups the current user is eligible to see
# POST /api/v1/popups/<id>/dismiss — marks popup as permanently seen (once_ever)

import uuid
from datetime import datetime, timedelta
from flask import Blueprint
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models import User
from app.models.popup_modal import PopupModal
from app.models.phone_bonus import PhoneBonus
from app.models.user_popup_seen import UserPopupSeen
from app.utils.responses import success_response, error_response, server_error_response

user_popups_bp = Blueprint("user_popups", __name__)


def _user_matches_audience(user, phone_bonus, audience):
    """Returns True if the user falls within the popup's target audience."""
    if audience == "all":
        return True

    if audience == "phone_unverified":
        return not user.is_phone_verified

    if audience == "phone_unverified_bonus_unclaimed":
        bonus_paid = phone_bonus.bonus_paid if phone_bonus else False
        return (not user.is_phone_verified) and (not bonus_paid)

    if audience == "new_users":
        cutoff = datetime.utcnow() - timedelta(days=7)
        return user.created_at >= cutoff

    return False


@user_popups_bp.route("/popups", methods=["GET"])
@jwt_required()
def get_user_popups():
    """
    Returns all active popup modals the current user is eligible to see.
    Each popup includes a `user_seen` boolean for once_ever frequency tracking.
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user:
            return error_response("User not found", 404)

        phone_bonus = PhoneBonus.query.filter_by(user_id=user.id).first()

        # Fetch all active popups ordered by display_order
        popups = PopupModal.query.filter_by(is_active=True).order_by(
            PopupModal.display_order.asc(),
            PopupModal.created_at.asc()
        ).all()

        # Get the set of popup IDs this user has already permanently dismissed
        seen_ids = set(
            row.popup_id for row in
            UserPopupSeen.query.filter_by(user_id=user.id).all()
        )

        result = []
        for popup in popups:
            if not _user_matches_audience(user, phone_bonus, popup.audience):
                continue

            popup_dict = popup.to_dict()
            popup_dict["user_seen"] = popup.id in seen_ids
            result.append(popup_dict)

        return success_response("Popups fetched", {
            "popups": result,
            "total": len(result)
        })

    except Exception as e:
        print(f"GET USER POPUPS ERROR: {e}")
        return server_error_response()


@user_popups_bp.route("/popups/<popup_id>/dismiss", methods=["POST"])
@jwt_required()
def dismiss_popup(popup_id):
    """
    Permanently marks a popup as seen for this user.
    Idempotent — calling multiple times is safe.
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user:
            return error_response("User not found", 404)

        popup = PopupModal.query.get(popup_id)
        if not popup:
            return error_response("Popup not found", 404)

        # Upsert — insert only if record doesn't already exist
        existing = UserPopupSeen.query.filter_by(
            user_id=user.id,
            popup_id=popup_id
        ).first()

        if not existing:
            seen = UserPopupSeen(
                id=str(uuid.uuid4()),
                user_id=user.id,
                popup_id=popup_id,
                seen_at=datetime.utcnow()
            )
            db.session.add(seen)
            db.session.commit()

        return success_response("Popup dismissed")

    except Exception as e:
        db.session.rollback()
        print(f"DISMISS POPUP ERROR: {e}")
        return server_error_response()
