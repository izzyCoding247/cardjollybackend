from datetime import datetime
from app.extensions import db


class Referral(db.Model):
    """
    The referrals table.
    One row per referral relationship.

    Reward structure (amounts set in PlatformSettings):
      First qualifying trade (≥ min_qualifying_trade_amount):
        referrer receives referral_first_trade_bonus (₦500 fixed)
      Every qualifying trade after that — forever:
        referrer receives referral_subsequent_trade_percentage (0.20%)
        of that trade's payout_amount

    qualifying_trades_count tracks how many qualifying trades
    the referred user has made so we know whether to pay
    the fixed ₦500 (first) or the 0.20% (subsequent).
    """

    __tablename__ = "referrals"

    id = db.Column(db.String(36), primary_key=True)

    # The person who shared their referral code
    referrer_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    # The person who used the code to register
    # unique=True — one person can only be referred once
    referred_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id"),
        nullable=False,
        unique=True
    )

    # Total NGN the referrer has earned from this relationship
    total_earned = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # Has the referred user made at least one qualifying trade?
    has_traded = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    # How many qualifying trades has the referred user completed?
    # 0 = none yet
    # 1 = first trade done (₦500 was paid, subsequent % applies next)
    # 2+ = subsequent trades (0.20% applies)
    qualifying_trades_count = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    def is_first_qualifying_trade(self):
        """
        Returns True if the referred user's NEXT qualifying trade
        will be their first one (triggers ₦500 fixed bonus).
        Returns False if subsequent (triggers 0.20% bonus).
        """
        return self.qualifying_trades_count == 0

    def to_dict(self):
        return {
            "id": self.id,
            "referred_id": self.referred_id,
            "total_earned": float(self.total_earned),
            "has_traded": self.has_traded,
            "qualifying_trades_count": self.qualifying_trades_count,
            "created_at": self.created_at.isoformat(),
        }

    def __repr__(self):
        return (
            f"<Referral referrer={self.referrer_id} "
            f"referred={self.referred_id} "
            f"trades={self.qualifying_trades_count}>"
        )