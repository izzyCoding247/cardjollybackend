from datetime import datetime
from app.extensions import db


class Notification(db.Model):
    """
    The notifications table.
    Every message a user receives on the platform.
    Appears in their in-app notification inbox.
    """

    __tablename__ = "notifications"

    id = db.Column(db.String(36), primary_key=True)

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    title = db.Column(db.String(100), nullable=False)
    message = db.Column(db.Text, nullable=False)

    # Type helps frontend show correct icon and color
    # "trade"      → trade status update
    # "withdrawal" → withdrawal status update
    # "referral"   → referral earning credited
    # "ranking"    → tier upgrade or downgrade
    # "bonus"      → phone bonus or monthly bonus paid
    # "cashback"   → cashback credited
    # "system"     → platform-wide announcement from admin
    notification_type = db.Column(
        db.String(20),
        nullable=False,
        default="system"
    )

    is_read = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    # e.g. "/transactions/abc123"
    # Clicking the notification takes user to relevant page
    related_url = db.Column(db.String(200), nullable=True)

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "message": self.message,
            "notification_type": self.notification_type,
            "is_read": self.is_read,
            "related_url": self.related_url,
            "created_at": self.created_at.isoformat(),
        }

    def __repr__(self):
        return (
            f"<Notification user_id={self.user_id} "
            f"read={self.is_read}>"
        )