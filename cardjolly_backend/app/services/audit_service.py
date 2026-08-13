import uuid
import json
from app.extensions import db
from app.models import AdminLog

# ── Action constants ────────────────────────────────────────────────────────────
# Import these in every admin route — never use raw strings.
# Consistent vocabulary makes queries, dashboards, and alerts reliable.

TRADE_PROCESS          = "trade_process"
TRADE_APPROVE          = "trade_approve"
TRADE_REJECT           = "trade_reject"
TRADE_COMPLETE         = "trade_complete"
USER_BAN               = "user_ban"
USER_UNBAN             = "user_unban"
USER_ROLE_CHANGE       = "user_role_change"
WITHDRAWAL_APPROVE     = "withdrawal_approve"
WITHDRAWAL_REJECT      = "withdrawal_reject"
RATE_UPDATE            = "rate_update"
SETTING_UPDATE         = "setting_update"
COUPON_CREATE          = "coupon_create"
COUPON_DELETE          = "coupon_delete"
NOTIFICATION_BROADCAST = "notification_broadcast"


def log_admin_action(admin_id, action, target_type, target_id=None, details=None):
    """
    Records one admin action to admin_logs.

    Design rules:
      - Uses flush() not commit() so the log entry joins the caller's
        open transaction. When the caller commits, the log commits with it.
        If the caller rolls back, the log rolls back too. They are atomic.
      - If the caller already committed (e.g. a service function committed
        internally), call db.session.commit() after this function to persist
        the log entry separately. That second commit is still non-fatal.
      - Never raises — audit failure must never crash the calling request.

    Args:
      admin_id    — UUID of the admin who performed the action
      action      — one of the UPPERCASE constants above
      target_type — "transaction", "user", "withdrawal", "rate", etc.
      target_id   — UUID of the specific record affected (optional)
      details     — dict of extra context (old/new values, reasons, etc.)
    """
    try:
        entry = AdminLog(
            id=str(uuid.uuid4()),
            admin_id=str(admin_id),
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id else None,
            details=json.dumps(details) if details else None,
        )
        db.session.add(entry)
        db.session.flush()
    except Exception as e:
        print(f"AUDIT LOG ERROR [{action}]: {e}")
