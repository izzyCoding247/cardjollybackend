# Phase F6.9 — Admin Users Management

from flask import Blueprint, request
from collections import namedtuple
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from sqlalchemy import func
from app.extensions import db
from app.models import User, Wallet, Ranking, Transaction, Withdrawal, Referral
from app.utils.responses import (
    success_response,
    error_response,
    server_error_response,
)
from app.services.audit_service import (
    log_admin_action,
    USER_BAN,
    USER_UNBAN,
    USER_ROLE_CHANGE,
)

admin_users_bp = Blueprint("admin_users", __name__)


_AdminClaims = namedtuple("_AdminClaims", ["id", "role"])


def _get_admin():
    """Returns (_AdminClaims, error_response). Reads role from JWT claims — no DB query."""
    claims = get_jwt()
    role = claims.get("role")
    user_id = get_jwt_identity()
    if role is None:
        user = User.query.get(user_id)
        if not user:
            return None, error_response("User not found", 404)
        role = user.role
    if role not in ("admin", "sub_admin"):
        return None, error_response("Unauthorized", 403)
    return _AdminClaims(id=user_id, role=role), None


def _build_user_summary(user):
    """
    Builds a user summary dict for the admin users list.
    Includes wallet balance, ranking tier, trade count.
    Lightweight — used in the table view.
    """
    wallet = Wallet.query.filter_by(user_id=user.id).first()
    ranking = Ranking.query.filter_by(user_id=user.id).first()
    trade_count = Transaction.query.filter_by(
        user_id=user.id, status="completed"
    ).count()
    total_referred = Referral.query.filter_by(referrer_id=user.id).count()
    active_referred = Referral.query.filter_by(referrer_id=user.id, has_traded=True).count()

    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.get_full_name(),
        "email": user.email,
        "phone": user.phone,
        "role": user.role,
        "is_email_verified": user.is_email_verified,
        "is_phone_verified": user.is_phone_verified,
        "is_banned": user.is_banned,
        "avatar_url": user.avatar_url,
        "referral_code": user.referral_code,
        "created_at": user.created_at.isoformat(),
        "wallet": {
            "ngn_balance": float(wallet.ngn_balance) if wallet else 0,
            "locked_ngn_balance": float(wallet.locked_ngn_balance) if wallet else 0,
            "total_earned": float(wallet.total_earned) if wallet else 0,
            "total_withdrawn": float(wallet.total_withdrawn) if wallet else 0,
        } if wallet else None,
        "ranking": {
            "tier": ranking.tier if ranking else "Bronze",
            "total_traded_ngn": float(ranking.total_traded_ngn) if ranking else 0,
            "total_trades_count": ranking.total_trades_count if ranking else 0,
        } if ranking else None,
        "completed_trades": trade_count,
        "total_referred": total_referred,
        "active_referred": active_referred,
    }


def _build_users_bulk(users):
    """
    Efficient bulk builder for the admin users list page.
    Loads wallets, rankings, trade counts, and referral counts in
    5 fixed queries regardless of page size — instead of 5 per user.
    """
    if not users:
        return []

    user_ids = [u.id for u in users]

    wallets = {
        w.user_id: w
        for w in Wallet.query.filter(Wallet.user_id.in_(user_ids)).all()
    }
    rankings = {
        r.user_id: r
        for r in Ranking.query.filter(Ranking.user_id.in_(user_ids)).all()
    }
    completed_counts = dict(
        db.session.query(Transaction.user_id, func.count(Transaction.id))
        .filter(Transaction.user_id.in_(user_ids), Transaction.status == "completed")
        .group_by(Transaction.user_id)
        .all()
    )
    total_ref_counts = dict(
        db.session.query(Referral.referrer_id, func.count(Referral.id))
        .filter(Referral.referrer_id.in_(user_ids))
        .group_by(Referral.referrer_id)
        .all()
    )
    active_ref_counts = dict(
        db.session.query(Referral.referrer_id, func.count(Referral.id))
        .filter(Referral.referrer_id.in_(user_ids), Referral.has_traded == True)
        .group_by(Referral.referrer_id)
        .all()
    )

    result = []
    for user in users:
        wallet = wallets.get(user.id)
        ranking = rankings.get(user.id)
        result.append({
            "id": user.id,
            "username": user.username,
            "full_name": user.get_full_name(),
            "email": user.email,
            "phone": user.phone,
            "role": user.role,
            "is_email_verified": user.is_email_verified,
            "is_phone_verified": user.is_phone_verified,
            "is_banned": user.is_banned,
            "avatar_url": user.avatar_url,
            "referral_code": user.referral_code,
            "created_at": user.created_at.isoformat(),
            "wallet": {
                "ngn_balance": float(wallet.ngn_balance),
                "locked_ngn_balance": float(wallet.locked_ngn_balance),
                "total_earned": float(wallet.total_earned),
                "total_withdrawn": float(wallet.total_withdrawn),
            } if wallet else None,
            "ranking": {
                "tier": ranking.tier,
                "total_traded_ngn": float(ranking.total_traded_ngn),
                "total_trades_count": ranking.total_trades_count,
            } if ranking else None,
            "completed_trades": completed_counts.get(user.id, 0),
            "total_referred": total_ref_counts.get(user.id, 0),
            "active_referred": active_ref_counts.get(user.id, 0),
        })
    return result


def _build_user_detail(user):
    """
    Full user detail for the admin user detail page.
    Fetches all data directly — no call to _build_user_summary — to
    avoid the duplicate Ranking query and replace 6 individual count
    queries with 2 GROUP BY queries.
    """
    wallet = Wallet.query.filter_by(user_id=user.id).first()
    ranking = Ranking.query.filter_by(user_id=user.id).first()

    # Trade counts in one GROUP BY instead of 4 individual COUNTs
    _status_rows = (
        db.session.query(Transaction.status, func.count(Transaction.id))
        .filter(Transaction.user_id == user.id)
        .group_by(Transaction.status)
        .all()
    )
    status_counts = {s: c for s, c in _status_rows}

    # Withdrawal counts in one GROUP BY instead of 2 individual COUNTs
    _wd_rows = (
        db.session.query(Withdrawal.status, func.count(Withdrawal.id))
        .filter(Withdrawal.user_id == user.id)
        .group_by(Withdrawal.status)
        .all()
    )
    wd_counts = {s: c for s, c in _wd_rows}

    # Load all referrals made once; compute totals in Python
    referrals_made = Referral.query.filter_by(referrer_id=user.id).all()
    total_referred = len(referrals_made)
    active_referred = sum(1 for r in referrals_made if r.has_traded)

    detail = {
        "id": user.id,
        "username": user.username,
        "full_name": user.get_full_name(),
        "email": user.email,
        "phone": user.phone,
        "role": user.role,
        "is_email_verified": user.is_email_verified,
        "is_phone_verified": user.is_phone_verified,
        "is_banned": user.is_banned,
        "avatar_url": user.avatar_url,
        "referral_code": user.referral_code,
        "created_at": user.created_at.isoformat(),
        "first_name": user.first_name,
        "last_name": user.last_name,
        "wallet": {
            "ngn_balance": float(wallet.ngn_balance),
            "locked_ngn_balance": float(wallet.locked_ngn_balance),
            "total_earned": float(wallet.total_earned),
            "total_withdrawn": float(wallet.total_withdrawn),
        } if wallet else None,
        "ranking": ranking.to_dict() if ranking else None,
        "completed_trades": status_counts.get("completed", 0),
        "total_referred": total_referred,
        "active_referred": active_referred,
        "pending_trades": status_counts.get("pending", 0),
        "approved_trades": status_counts.get("approved", 0),
        "rejected_trades": status_counts.get("rejected", 0),
        "total_trades": sum(status_counts.values()),
        "total_withdrawals": sum(wd_counts.values()),
        "pending_withdrawals": wd_counts.get("pending", 0),
    }

    # Recent 10 trades (lightweight)
    recent_trades = []
    for tx in (
        Transaction.query.filter_by(user_id=user.id)
        .order_by(Transaction.created_at.desc())
        .limit(10)
        .all()
    ):
        label = ""
        if tx.trade_type == "giftcard" and tx.giftcard_rate and tx.giftcard_rate.giftcard_type:
            label = tx.giftcard_rate.giftcard_type.name
        elif tx.trade_type == "bank" and tx.bank_category:
            label = tx.bank_category.name
        elif tx.trade_type == "crypto" and tx.crypto_wallet:
            label = tx.crypto_wallet.symbol
        recent_trades.append({
            "id": tx.id,
            "order_id": tx.order_id,
            "trade_type": tx.trade_type,
            "label": label,
            "status": tx.status,
            "payout_amount": float(tx.payout_amount) if tx.payout_amount else 0,
            "created_at": tx.created_at.isoformat(),
        })
    detail["recent_trades"] = recent_trades

    # Recent 10 withdrawals (lightweight)
    recent_withdrawals = []
    for w in (
        Withdrawal.query.filter_by(user_id=user.id)
        .order_by(Withdrawal.created_at.desc())
        .limit(10)
        .all()
    ):
        if w.withdrawal_type == "crypto" and w.crypto_symbol_at_time:
            label = w.crypto_symbol_at_time
        elif w.withdrawal_type == "crypto":
            label = "Crypto"
        else:
            label = "Bank Transfer"
        recent_withdrawals.append({
            "id": w.id,
            "withdrawal_type": w.withdrawal_type,
            "label": label,
            "status": w.status,
            "amount": float(w.amount) if w.amount else 0,
            "created_at": w.created_at.isoformat(),
        })
    detail["recent_withdrawals"] = recent_withdrawals

    # Referral info
    ref_received = Referral.query.filter_by(referred_id=user.id).first()
    referred_by = None
    if ref_received:
        referrer = User.query.get(ref_received.referrer_id)
        if referrer:
            referred_by = {
                "id": referrer.id,
                "username": referrer.username,
                "full_name": referrer.get_full_name(),
            }

    detail["referral"] = {
        "referred_by": referred_by,
        "referrals_made_count": total_referred,
        "total_referral_earnings": sum(float(r.total_earned) for r in referrals_made),
        "qualifying_referrals": active_referred,
    }

    return detail


# ── List all users ─────────────────────────────────────────────────────────────

@admin_users_bp.route("", methods=["GET"])
@jwt_required()
def list_users():
    """
    GET /api/v1/admin/users

    Lists all users, newest first.

    Query params:
      page     — default 1
      per_page — default 20, max 50
      search   — filter by name, username or email (case-insensitive)
      is_banned — filter: "true" or "false"
      role     — filter: "user", "admin", "sub_admin"
    """
    admin, err = _get_admin()
    if err:
        return err

    query = User.query

    # Search by name, username or email
    search = request.args.get("search", "").strip()
    if search:
        like = f"%{search}%"
        query = query.filter(
            db.or_(
                User.email.ilike(like),
                User.username.ilike(like),
                User.first_name.ilike(like),
                User.last_name.ilike(like),
            )
        )

    # Filter by banned status
    is_banned = request.args.get("is_banned")
    if is_banned == "true":
        query = query.filter_by(is_banned=True)
    elif is_banned == "false":
        query = query.filter_by(is_banned=False)

    # Filter by role
    role = request.args.get("role")
    if role and role in ("user", "admin", "sub_admin", "ambassador"):
        query = query.filter_by(role=role)

    query = query.order_by(User.created_at.desc())

    try:
        page = int(request.args.get("page", 1))
        per_page = min(int(request.args.get("per_page", 20)), 50)
    except ValueError:
        page, per_page = 1, 20

    total = query.count()
    users = query.offset((page - 1) * per_page).limit(per_page).all()

    return success_response(
        "Users fetched",
        {
            "users": _build_users_bulk(users),
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": (total + per_page - 1) // per_page,
        }
    )


# ── Get single user ────────────────────────────────────────────────────────────

@admin_users_bp.route("/<user_id>", methods=["GET"])
@jwt_required()
def get_user(user_id):
    """
    GET /api/v1/admin/users/<user_id>

    Full user detail including wallet, ranking, trade and
    withdrawal counts. Used in the admin user detail panel.
    """
    admin, err = _get_admin()
    if err:
        return err

    user = User.query.get(user_id)
    if not user:
        return error_response("User not found", 404)

    try:
        return success_response(
            "User fetched",
            {"user": _build_user_detail(user)}
        )
    except Exception as e:
        print(f"GET USER DETAIL ERROR: {e}")
        return server_error_response()


# ── Toggle ban ─────────────────────────────────────────────────────────────────

@admin_users_bp.route("/<user_id>/toggle-ban", methods=["PATCH"])
@jwt_required()
def toggle_ban(user_id):
    """
    PATCH /api/v1/admin/users/<user_id>/toggle-ban

    Blocks or unblocks a user.

    Banned users cannot:
      - Log in
      - Submit trades
      - Request withdrawals

    Cannot ban another admin or sub_admin.
    Cannot ban yourself.
    """
    admin, err = _get_admin()
    if err:
        return err

    user = User.query.get(user_id)
    if not user:
        return error_response("User not found", 404)

    # Cannot ban yourself
    if user.id == admin.id:
        return error_response("You cannot ban your own account", 403)

    # Cannot ban other admins unless you are a full admin
    if user.role in ("admin", "sub_admin") and admin.role != "admin":
        return error_response(
            "Only a full admin can ban another admin account", 403
        )

    try:
        new_banned = not user.is_banned
        user.is_banned = new_banned

        log_admin_action(
            admin_id=admin.id,
            action=USER_BAN if new_banned else USER_UNBAN,
            target_type="user",
            target_id=user_id,
            details={
                "username": user.username,
                "email": user.email,
                "new_status": "banned" if new_banned else "active",
            },
        )

        db.session.commit()

        action = "banned" if user.is_banned else "unbanned"
        return success_response(
            f"User {action} successfully",
            {"user": _build_user_summary(user)}
        )
    except Exception as e:
        db.session.rollback()
        print(f"TOGGLE BAN ERROR: {e}")
        return server_error_response()


# ── Update role ────────────────────────────────────────────────────────────────

@admin_users_bp.route("/<user_id>/update-role", methods=["PATCH"])
@jwt_required()
def update_role(user_id):
    """
    PATCH /api/v1/admin/users/<user_id>/update-role

    Promotes a regular user to ambassador or demotes an ambassador back
    to user.  Only a full admin can call this.

    Body: { "role": "ambassador" | "user" }

    Cannot change your own role.
    Cannot change the role of an admin or sub_admin account.
    """
    admin, err = _get_admin()
    if err:
        return err

    if admin.role != "admin":
        return error_response("Only a full admin can change user roles", 403)

    user = User.query.get(user_id)
    if not user:
        return error_response("User not found", 404)

    if user.id == admin.id:
        return error_response("You cannot change your own role", 403)

    if user.role in ("admin", "sub_admin"):
        return error_response("Cannot change the role of an admin account", 403)

    data = request.get_json() or {}
    new_role = data.get("role")

    if new_role not in ("user", "ambassador"):
        return error_response("Role must be 'user' or 'ambassador'", 422)

    if user.role == new_role:
        return error_response(f"User already has the role '{new_role}'", 422)

    try:
        old_role = user.role
        user.role = new_role

        log_admin_action(
            admin_id=admin.id,
            action=USER_ROLE_CHANGE,
            target_type="user",
            target_id=user_id,
            details={
                "username": user.username,
                "email": user.email,
                "old_role": old_role,
                "new_role": new_role,
            },
        )

        db.session.commit()
        return success_response(
            f"User role updated to '{new_role}'",
            {"user": _build_user_summary(user)}
        )
    except Exception as e:
        db.session.rollback()
        print(f"UPDATE ROLE ERROR: {e}")
        return server_error_response()