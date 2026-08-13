from datetime import datetime
from app.extensions import db


class LoginEvent(db.Model):
    """
    Records every login attempt — successful and failed.

    user_id is nullable because:
      - A failed attempt on a non-existent email still deserves a record
        (useful for detecting email enumeration or credential stuffing).
      - We never want logging to fail silently just because we couldn't
        resolve a user_id.

    failure_reason mirrors the error codes returned by login_user():
      "invalid_credentials" — wrong email or password
      "email_unverified"    — account exists but email not verified
      "account_inactive"    — account soft-disabled
      "account_banned"      — account suspended by admin
    """

    __tablename__ = "login_events"

    id = db.Column(db.String(36), primary_key=True)

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    ip_address     = db.Column(db.String(45),  nullable=True)
    user_agent     = db.Column(db.String(255), nullable=True)
    success        = db.Column(db.Boolean,     nullable=False)
    failure_reason = db.Column(db.String(50),  nullable=True)

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        index=True
    )

    def to_dict(self):
        return {
            "id": self.id,
            "ip_address": self.ip_address,
            "user_agent": self.user_agent,
            "success": self.success,
            "failure_reason": self.failure_reason,
            "created_at": self.created_at.isoformat(),
        }

    def __repr__(self):
        return (
            f"<LoginEvent user={self.user_id} "
            f"success={self.success}>"
        )
