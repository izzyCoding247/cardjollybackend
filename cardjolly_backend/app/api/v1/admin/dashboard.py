from flask import Blueprint, request
from collections import namedtuple
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from datetime import datetime, date, timedelta, time
from sqlalchemy import func, case
from app.extensions import db
from app.models import Transaction, User, Withdrawal, Wallet, BonusTransaction
from app.utils.responses import success_response, error_response, server_error_response

admin_dashboard_bp = Blueprint("admin_dashboard", __name__)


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


@admin_dashboard_bp.route("/stats", methods=["GET"])
@jwt_required()
def get_dashboard_stats():
    """
    GET /api/v1/admin/dashboard/stats

    Returns platform-wide stats for the admin dashboard:
      - User counts (total, new today, new this week)
      - Trade counts (by status, by type)
      - Revenue (today, this month, all-time)
      - Withdrawal counts
      - Platform total wallet balance (liability)
      - 30-day chart data (trades per day + revenue per day)
      - Recent 8 trades for the activity feed
    """
    admin, err = _get_admin()
    if err:
        return err

    try:
        today = date.today()
        today_start = datetime.combine(today, time.min)
        today_end = datetime.combine(today + timedelta(days=1), time.min)
        month_start = datetime.combine(today.replace(day=1), time.min)
        thirty_days_ago = datetime.combine(today - timedelta(days=29), time.min)
        week_ago = datetime.combine(today - timedelta(days=7), time.min)

        # ── User stats — 1 query instead of 3 ────────────────────────────────
        _u = db.session.query(
            func.count(User.id).label("total"),
            func.sum(case(
                (db.and_(User.created_at >= today_start, User.created_at < today_end), 1),
                else_=0
            )).label("new_today"),
            func.sum(case(
                (User.created_at >= week_ago, 1),
                else_=0
            )).label("new_this_week"),
        ).filter(User.role == "user").one()

        total_users = _u.total or 0
        new_today = int(_u.new_today or 0)
        new_this_week = int(_u.new_this_week or 0)

        # ── Trade stats — 2 GROUP BY queries instead of 9 COUNT queries ───────
        _status_rows = (
            db.session.query(Transaction.status, func.count(Transaction.id))
            .group_by(Transaction.status)
            .all()
        )
        _status = {s: c for s, c in _status_rows}
        total_trades = sum(_status.values())
        pending_trades = _status.get("pending", 0)
        approved_trades = _status.get("approved", 0)
        completed_trades = _status.get("completed", 0)
        rejected_trades = _status.get("rejected", 0)

        _type_rows = (
            db.session.query(Transaction.trade_type, func.count(Transaction.id))
            .group_by(Transaction.trade_type)
            .all()
        )
        _types = {t: c for t, c in _type_rows}
        giftcard_trades = _types.get("giftcard", 0)
        bank_trades = _types.get("bank", 0)
        crypto_trades = _types.get("crypto", 0)

        # ── Revenue — 1 query instead of 3 ───────────────────────────────────
        _rev = db.session.query(
            func.coalesce(func.sum(case(
                (db.and_(
                    Transaction.created_at >= today_start,
                    Transaction.created_at < today_end,
                ), Transaction.payout_amount),
                else_=0
            )), 0).label("today"),
            func.coalesce(func.sum(case(
                (Transaction.created_at >= month_start, Transaction.payout_amount),
                else_=0
            )), 0).label("this_month"),
            func.coalesce(func.sum(Transaction.payout_amount), 0).label("total"),
        ).filter(Transaction.status == "completed").one()

        revenue_today = float(_rev.today)
        revenue_this_month = float(_rev.this_month)
        revenue_total = float(_rev.total)

        # ── Withdrawals — 1 query instead of 2 ───────────────────────────────
        _wd = db.session.query(
            func.sum(case(
                (Withdrawal.status == "pending", 1),
                else_=0
            )).label("pending_count"),
            func.coalesce(func.sum(case(
                (db.and_(
                    Withdrawal.status.in_(["approved", "completed"]),
                    Withdrawal.created_at >= today_start,
                    Withdrawal.created_at < today_end,
                ), Withdrawal.amount),
                else_=0
            )), 0).label("volume_today"),
        ).one()

        pending_withdrawals = int(_wd.pending_count or 0)
        withdrawals_today = float(_wd.volume_today)

        # ── Platform balance (total NGN held across all wallets) ──────────────
        total_wallet_balance = float(
            db.session.query(
                func.coalesce(func.sum(Wallet.ngn_balance), 0)
            ).scalar() or 0
        )

        # ── 30-day chart data — single GROUP BY each ──────────────────────────
        daily_counts_raw = (
            db.session.query(
                func.date(Transaction.created_at).label("day"),
                func.count(Transaction.id).label("count"),
            )
            .filter(Transaction.created_at >= thirty_days_ago)
            .group_by(func.date(Transaction.created_at))
            .all()
        )

        daily_revenue_raw = (
            db.session.query(
                func.date(Transaction.created_at).label("day"),
                func.coalesce(func.sum(Transaction.payout_amount), 0).label("revenue"),
            )
            .filter(
                Transaction.status == "completed",
                Transaction.created_at >= thirty_days_ago,
            )
            .group_by(func.date(Transaction.created_at))
            .all()
        )

        counts_by_day = {str(row.day): int(row.count) for row in daily_counts_raw}
        revenue_by_day = {str(row.day): float(row.revenue) for row in daily_revenue_raw}

        chart_data = []
        for i in range(29, -1, -1):
            day = today - timedelta(days=i)
            day_str = str(day)
            chart_data.append({
                "date": day.strftime("%b %d"),
                "trades": counts_by_day.get(day_str, 0),
                "revenue": revenue_by_day.get(day_str, 0.0),
            })

        # ── Recent activity — batch user load instead of N+1 ─────────────────
        recent_txns = (
            Transaction.query
            .order_by(Transaction.created_at.desc())
            .limit(8)
            .all()
        )

        _activity_user_ids = [tx.user_id for tx in recent_txns]
        _activity_users = (
            {u.id: u for u in User.query.filter(User.id.in_(_activity_user_ids)).all()}
            if _activity_user_ids else {}
        )

        recent_activity = []
        for tx in recent_txns:
            owner = _activity_users.get(tx.user_id)
            recent_activity.append({
                "id": tx.id,
                "order_id": tx.order_id,
                "trade_type": tx.trade_type,
                "status": tx.status,
                "amount": float(tx.payout_amount),
                "user": {
                    "username": owner.username,
                    "full_name": owner.get_full_name(),
                } if owner else {"username": "Unknown", "full_name": "Unknown"},
                "created_at": tx.created_at.isoformat(),
            })

        return success_response("Dashboard stats fetched", {
            "users": {
                "total": total_users,
                "new_today": new_today,
                "new_this_week": new_this_week,
            },
            "trades": {
                "total": total_trades,
                "pending": pending_trades,
                "approved": approved_trades,
                "completed": completed_trades,
                "rejected": rejected_trades,
                "by_type": {
                    "giftcard": giftcard_trades,
                    "bank": bank_trades,
                    "crypto": crypto_trades,
                },
            },
            "revenue": {
                "today": revenue_today,
                "this_month": revenue_this_month,
                "total": revenue_total,
            },
            "withdrawals": {
                "pending": pending_withdrawals,
                "volume_today": withdrawals_today,
            },
            "platform": {
                "total_wallet_balance": total_wallet_balance,
            },
            "chart_data": chart_data,
            "recent_activity": recent_activity,
        })

    except Exception as e:
        import traceback
        print(f"DASHBOARD STATS ERROR: {e}")
        traceback.print_exc()
        return server_error_response()


@admin_dashboard_bp.route("/profit", methods=["GET"])
@jwt_required()
def get_profit_analytics():
    """
    GET /api/v1/admin/dashboard/profit

    Query params (all optional):
      from   — ISO date string, e.g. 2026-01-01
      to     — ISO date string, e.g. 2026-12-31
      type   — giftcard | bank | crypto
      page   — page number (default 1)
      limit  — rows per page (default 25, max 100)

    Returns:
      summary  — aggregate totals for the filtered period
      trades   — paginated list of completed trades with profit breakdown
      chart    — 30-day daily gross profit for the sparkline
    """
    admin, err = _get_admin()
    if err:
        return err

    try:
        # ── Parse filters ─────────────────────────────────────────────────────
        from_str = request.args.get("from")
        to_str   = request.args.get("to")
        trade_type_filter = request.args.get("type")
        page  = max(1, int(request.args.get("page", 1)))
        limit = min(100, max(1, int(request.args.get("limit", 25))))

        today = date.today()
        thirty_days_ago = datetime.combine(today - timedelta(days=29), time.min)

        try:
            date_from = datetime.combine(
                date.fromisoformat(from_str), time.min
            ) if from_str else None
        except ValueError:
            return error_response("Invalid 'from' date format. Use YYYY-MM-DD.", 400)

        try:
            date_to = datetime.combine(
                date.fromisoformat(to_str), time(23, 59, 59)
            ) if to_str else None
        except ValueError:
            return error_response("Invalid 'to' date format. Use YYYY-MM-DD.", 400)

        # ── Base query — completed trades only ────────────────────────────────
        base_q = db.session.query(Transaction).filter(
            Transaction.status == "completed"
        )
        if trade_type_filter in ("giftcard", "bank", "crypto"):
            base_q = base_q.filter(Transaction.trade_type == trade_type_filter)
        if date_from:
            base_q = base_q.filter(Transaction.completed_at >= date_from)
        if date_to:
            base_q = base_q.filter(Transaction.completed_at <= date_to)

        # ── Aggregate summary — 1 query ───────────────────────────────────────
        _agg = db.session.query(
            func.coalesce(func.sum(Transaction.payout_amount), 0).label("total_payout"),
            func.coalesce(func.sum(Transaction.gross_profit_ngn), 0).label("total_gross"),
            func.coalesce(func.sum(Transaction.referral_bonus_ngn), 0).label("total_referral"),
            func.count(Transaction.id).label("trade_count"),
        ).filter(Transaction.status == "completed")

        if trade_type_filter in ("giftcard", "bank", "crypto"):
            _agg = _agg.filter(Transaction.trade_type == trade_type_filter)
        if date_from:
            _agg = _agg.filter(Transaction.completed_at >= date_from)
        if date_to:
            _agg = _agg.filter(Transaction.completed_at <= date_to)

        _agg_row = _agg.one()
        total_payout     = float(_agg_row.total_payout)
        total_gross      = float(_agg_row.total_gross)
        total_referral   = float(_agg_row.total_referral)
        total_net        = round(total_gross - total_referral, 2)
        trade_count      = int(_agg_row.trade_count)

        # Total signup bonuses paid (platform-level cost, not per-trade)
        total_signup_bonuses = float(
            db.session.query(
                func.coalesce(func.sum(BonusTransaction.amount), 0)
            ).filter(BonusTransaction.bonus_type == "signup_bonus").scalar() or 0
        )

        # ── Per-type breakdown ────────────────────────────────────────────────
        _type_agg = db.session.query(
            Transaction.trade_type,
            func.count(Transaction.id).label("count"),
            func.coalesce(func.sum(Transaction.gross_profit_ngn), 0).label("gross"),
            func.coalesce(func.sum(Transaction.referral_bonus_ngn), 0).label("referral"),
        ).filter(Transaction.status == "completed").group_by(Transaction.trade_type).all()

        by_type = {}
        for row in _type_agg:
            g = float(row.gross)
            r = float(row.referral)
            by_type[row.trade_type] = {
                "count":           int(row.count),
                "gross_profit":    g,
                "referral_cost":   r,
                "net_profit":      round(g - r, 2),
            }

        # ── 30-day daily chart ────────────────────────────────────────────────
        daily_raw = db.session.query(
            func.date(Transaction.completed_at).label("day"),
            func.coalesce(func.sum(Transaction.gross_profit_ngn), 0).label("gross"),
            func.coalesce(func.sum(Transaction.referral_bonus_ngn), 0).label("referral"),
        ).filter(
            Transaction.status == "completed",
            Transaction.completed_at >= thirty_days_ago,
        ).group_by(func.date(Transaction.completed_at)).all()

        daily_map = {
            str(row.day): {
                "gross":   float(row.gross),
                "referral": float(row.referral),
                "net":     round(float(row.gross) - float(row.referral), 2),
            }
            for row in daily_raw
        }

        chart = []
        for i in range(29, -1, -1):
            day = today - timedelta(days=i)
            day_str = str(day)
            entry = daily_map.get(day_str, {"gross": 0.0, "referral": 0.0, "net": 0.0})
            chart.append({
                "date":    day.strftime("%b %d"),
                "gross":   entry["gross"],
                "referral": entry["referral"],
                "net":     entry["net"],
            })

        # ── Paginated trade rows ──────────────────────────────────────────────
        total_rows = base_q.count()
        txns = (
            base_q
            .order_by(Transaction.completed_at.desc())
            .offset((page - 1) * limit)
            .limit(limit)
            .all()
        )

        user_ids = list({tx.user_id for tx in txns})
        users_map = (
            {u.id: u for u in User.query.filter(User.id.in_(user_ids)).all()}
            if user_ids else {}
        )

        trades_out = []
        for tx in txns:
            u = users_map.get(tx.user_id)
            gross  = float(tx.gross_profit_ngn or 0)
            refcost = float(tx.referral_bonus_ngn or 0)
            trades_out.append({
                "id":               tx.id,
                "order_id":         tx.order_id,
                "trade_type":       tx.trade_type,
                "payout_amount":    float(tx.payout_amount),
                "gross_profit":     gross,
                "referral_cost":    refcost,
                "net_profit":       round(gross - refcost, 2),
                "completed_at":     tx.completed_at.isoformat() if tx.completed_at else None,
                "user": {
                    "username":  u.username if u else "Unknown",
                    "full_name": u.get_full_name() if u else "Unknown",
                } if u else {"username": "Unknown", "full_name": "Unknown"},
            })

        return success_response("Profit analytics fetched", {
            "summary": {
                "total_payout":          total_payout,
                "total_gross_profit":    total_gross,
                "total_referral_cost":   total_referral,
                "total_net_profit":      total_net,
                "total_signup_bonuses":  total_signup_bonuses,
                "trade_count":           trade_count,
            },
            "by_type":    by_type,
            "chart":      chart,
            "trades":     trades_out,
            "pagination": {
                "page":        page,
                "limit":       limit,
                "total":       total_rows,
                "total_pages": max(1, -(-total_rows // limit)),
            },
        })

    except Exception as e:
        import traceback
        print(f"PROFIT ANALYTICS ERROR: {e}")
        traceback.print_exc()
        return server_error_response()
