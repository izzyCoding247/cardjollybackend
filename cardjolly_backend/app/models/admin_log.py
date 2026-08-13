from datetime import datetime
from app.extensions import db


class AdminLog(db.Model):
    """
    The admin_logs table.
    Every admin action permanently recorded.
    Full audit trail — who did what to which record and when.
    """

    __tablename__ = "admin_logs"

    id = db.Column(db.String(36), primary_key=True)

    # Which admin performed this action
    admin_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    # What action was taken
    # e.g. "approve_trade", "reject_trade", "ban_user",
    #      "set_rate", "complete_withdrawal", "broadcast_notification"
    action = db.Column(db.String(50), nullable=False)

    # What type of record was affected
    # e.g. "transaction", "user", "withdrawal", "giftcard_rate"
    target_type = db.Column(db.String(30), nullable=False, index=True)

    # The specific record ID that was affected
    target_id = db.Column(db.String(36), nullable=True, index=True)

    # Extra context stored as JSON string
    # e.g. '{"old_status": "pending", "new_status": "approved",
    #         "rejection_reason": "Card already used"}'
    details = db.Column(db.Text, nullable=True)

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        index=True
    )

    def to_dict(self):
        return {
            "id": self.id,
            "admin_id": self.admin_id,
            "action": self.action,
            "target_type": self.target_type,
            "target_id": self.target_id,
            "details": self.details,
            "created_at": self.created_at.isoformat(),
        }

    def __repr__(self):
        return (
            f"<AdminLog admin={self.admin_id} "
            f"action={self.action}>"
        )