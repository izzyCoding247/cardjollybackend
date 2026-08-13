import uuid
from datetime import datetime
from app.extensions import db


class BonusTransaction(db.Model):
    """
    Records every bonus credit made to a user's wallet.

    Bonus types:
      signup_bonus   — phone verification + trade volume target reached
      referral_bonus — referrer earns a reward when their referee trades

    This table is user-facing: it appears in the transaction history
    so users can see exactly when and why bonuses were credited.

    Only successful credits are recorded here — failed credits are
    logged to stderr and not stored (there is nothing useful to show
    the user for a credit that never reached their wallet).
    """

    __tablename__ = "bonus_transactions"

    id = db.Column(
        db.String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    # "signup_bonus" | "referral_bonus"
    bonus_type = db.Column(db.String(30), nullable=False)

    # NGN amount credited
    amount = db.Column(db.Numeric(20, 2), nullable=False)

    # Human-readable summary shown in the transaction history
    description = db.Column(db.String(255), nullable=False)

    # For referral bonuses: the user whose trade triggered this reward.
    # NULL for signup bonuses.
    related_user_id = db.Column(db.String(36), nullable=True)

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "bonus_type": self.bonus_type,
            "amount": float(self.amount),
            "description": self.description,
            "related_user_id": self.related_user_id,
            "created_at": self.created_at.isoformat(),
        }
