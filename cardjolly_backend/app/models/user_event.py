from datetime import datetime
from app.extensions import db


class UserEvent(db.Model):
    """
    Records significant user-initiated security and account events.

    Captures the WHAT and WHERE of sensitive actions.
    Never stores sensitive values (passwords, card codes, etc.) —
    only field names, action types, and IP addresses.

    event_type vocabulary:
      "password_changed"      — via change-password or password reset
      "email_verified"        — email OTP confirmed at registration
      "email_changed"         — new email applied after OTP verification
      "phone_verified"        — phone OTP confirmed
      "profile_updated"       — name or username fields updated
      "tos_accepted"          — re-accepted after a terms version bump
    """

    __tablename__ = "user_events"

    id = db.Column(db.String(36), primary_key=True)

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    event_type = db.Column(db.String(50),  nullable=False)
    ip_address = db.Column(db.String(45),  nullable=True)

    # JSON string: what changed — field names, not values.
    # E.g. '{"changed_fields": ["first_name", "username"]}'
    details    = db.Column(db.Text, nullable=True)

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        index=True
    )

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "event_type": self.event_type,
            "ip_address": self.ip_address,
            "details": self.details,
            "created_at": self.created_at.isoformat(),
        }

    def __repr__(self):
        return f"<UserEvent user={self.user_id} type={self.event_type}>"
