from datetime import datetime, timezone
from app.extensions import db


class PhoneBonus(db.Model):
    """
    The phone_bonuses table.
    Auto-created when a user registers.

    Two conditions must BOTH be met to receive the bonus:
    1. User verifies their phone number
    2. User's cumulative trade payouts reach or exceed trade_volume_target

    Both bonus_amount and trade_volume_target (stored as min_qualifying_payout)
    are snapshotted from PlatformSettings at registration time so admin
    changes after registration do not affect users already in progress.

    total_traded_ngn tracks the running sum of ALL completed trade payouts
    for this user, regardless of trade size. Every single completed trade
    adds to this total. When it reaches min_qualifying_payout (the target),
    and phone_verified is True, the bonus is credited.
    """

    __tablename__ = "phone_bonuses"

    id = db.Column(db.String(36), primary_key=True)

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id"),
        unique=True,
        nullable=False
    )

    # Condition 1 — has user verified their phone?
    phone_verified = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    # Legacy field — kept for existing rows, no longer written by new logic
    first_trade_completed = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    # Legacy field — kept for existing rows, no longer written by new logic
    qualifying_transaction_id = db.Column(
        db.String(36),
        db.ForeignKey("transactions.id"),
        nullable=True
    )

    # Cumulative NGN trade volume target — snapshotted from
    # PlatformSettings.phone_bonus_min_trade_amount at registration.
    # The user must accumulate this much in total trade payouts to qualify.
    min_qualifying_payout = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=150000.00
    )

    # Running total of ALL completed trade payouts for this user.
    # Incremented on every trade completion regardless of trade size.
    # Progress bar percentage = total_traded_ngn / min_qualifying_payout * 100
    total_traded_ngn = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # Has the bonus been credited to wallet?
    bonus_paid = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    paid_at = db.Column(db.DateTime, nullable=True)

    # Snapshotted from PlatformSettings at row creation time
    bonus_amount = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=3000.00
    )

    # UTC deadline by which the user must claim the bonus.
    # NULL means the bonus never expires.
    # Snapshotted from PlatformSettings.bonus_expiry_days at registration.
    expires_at = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    def is_expired(self):
        """Returns True if the bonus window has closed (expires_at is set and in the past)."""
        if not self.expires_at:
            return False
        return datetime.utcnow() > self.expires_at

    def is_eligible(self):
        """
        Returns True when both conditions are met, bonus not yet paid, and not expired:
          1. Phone is verified
          2. Cumulative trade volume has reached the target
          3. Bonus window has not closed (expires_at not set OR still in future)
        """
        return (
            self.phone_verified and
            float(self.total_traded_ngn) >= float(self.min_qualifying_payout) and
            not self.bonus_paid and
            not self.is_expired()
        )

    def progress_percentage(self):
        """
        Returns the progress toward the bonus as a percentage (0–100).
        Capped at 100 once the target is reached.
        """
        target = float(self.min_qualifying_payout)
        if target <= 0:
            return 100
        pct = (float(self.total_traded_ngn) / target) * 100
        return min(round(pct, 2), 100)

    def to_dict(self):
        return {
            "phone_verified": self.phone_verified,
            "bonus_paid": self.bonus_paid,
            "bonus_amount": float(self.bonus_amount),
            "trade_volume_target": float(self.min_qualifying_payout),
            "total_traded_ngn": float(self.total_traded_ngn),
            "progress_percentage": self.progress_percentage(),
            "is_eligible": self.is_eligible(),
            "is_expired": self.is_expired(),
            "paid_at": self.paid_at.isoformat() if self.paid_at else None,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self):
        return (
            f"<PhoneBonus user_id={self.user_id} "
            f"progress={self.progress_percentage()}% paid={self.bonus_paid}>"
        )
