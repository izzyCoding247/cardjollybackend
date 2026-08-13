from datetime import datetime
from app.extensions import db


class OTP(db.Model):
    """
    The otps table.
    Stores one-time password codes.

    Purposes:
      "email_verification" — new user verifying account after registration
      "password_reset"     — forgot password flow
      "phone_verification" — verifying phone number on profile page
      "email_change"       — verifying new email before updating it

    Each OTP:
      - Is 6 digits
      - Expires after 10 minutes
      - Can only be used once
      - Is email-based only (no SMS)
    """

    __tablename__ = "otps"

    # Composite index covers the exact filter used by every OTP lookup:
    # filter_by(user_id=..., purpose=..., is_used=False)
    __table_args__ = (
        db.Index("ix_otps_user_purpose_used", "user_id", "purpose", "is_used"),
    )

    id = db.Column(db.String(36), primary_key=True)

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id"),
        nullable=False
    )

    # HMAC-SHA256 hash of the 6-digit code — never stored in plaintext
    code = db.Column(db.String(64), nullable=False)

    # What this OTP is for
    purpose = db.Column(db.String(30), nullable=False)

    # Once used it is permanently invalid
    is_used = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    # Set to 10 minutes after creation in otp_service.py
    expires_at = db.Column(db.DateTime, nullable=False)

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    def is_expired(self):
        return datetime.utcnow() > self.expires_at

    def is_valid(self):
        return not self.is_used and not self.is_expired()

    def __repr__(self):
        return (
            f"<OTP user_id={self.user_id} "
            f"purpose={self.purpose} "
            f"used={self.is_used}>"
        )