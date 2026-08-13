from datetime import datetime
from app.extensions import db


class TokenBlocklist(db.Model):
    """
    Stores JTIs of tokens that have been explicitly logged out.

    Used for single-device logout: when a user logs out from one
    device, their access and refresh token JTIs are added here.
    The JWT blocklist checker rejects any token whose JTI is present.

    Rows can be purged once expires_at is in the past — the token
    would be rejected by expiry anyway, so the blocklist entry is
    redundant after that point.
    """

    __tablename__ = "token_blocklist"

    # JWT ID — unique per token, 36-char UUID format
    jti = db.Column(db.String(36), primary_key=True)

    # When the original token expires — used for cleanup queries
    expires_at = db.Column(db.DateTime, nullable=False)

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    def __repr__(self):
        return f"<TokenBlocklist jti={self.jti}>"
