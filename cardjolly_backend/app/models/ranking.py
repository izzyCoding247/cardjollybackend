from datetime import datetime
from app.extensions import db


class Ranking(db.Model):
    """
    Tracks each user's tier and trading progress.

    TIER STRUCTURE (thresholds set in PlatformSettings):
    ─────────────────────────────────────────────────────
    Bronze   → Starting tier, no requirement
    Silver   → ₦1,000,000 lifetime traded (default)
    Gold     → ₦10,000,000 lifetime traded (default)
    Diamond  → ₦100,000,000 lifetime traded (default)
    Platinum → ₦1,000,000,000 lifetime traded (default)

    MONTHLY MAINTENANCE:
    ─────────────────────────────────────────────────────
    Each tier above Bronze has a monthly minimum.
    Only qualifying trades (payout ≥ min_qualifying_trade_amount)
    count toward the monthly maintenance total.
    Miss it → lose one tier. Miss twice → lose another tier.

    MONTHLY BONUS:
    ─────────────────────────────────────────────────────
    Exceeding the bonus threshold (higher than maintenance)
    earns a fixed NGN bonus paid at end of month.
    Just hitting maintenance = keep rank, no bonus.

    CASHBACK:
    ─────────────────────────────────────────────────────
    Paid instantly on every completed trade
    where payout ≥ min_qualifying_trade_amount.
    Bronze has no cashback.
    All percentages are set in PlatformSettings.
    """

    __tablename__ = "rankings"

    id = db.Column(db.String(36), primary_key=True)

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id"),
        unique=True,
        nullable=False
    )

    # Current tier — one of: Bronze, Silver, Gold, Diamond, Platinum
    tier = db.Column(
        db.String(20),
        nullable=False,
        default="Bronze"
    )

    # -------------------------------------------------------
    # LIFETIME TOTALS
    # These only ever increase — never decrease.
    # Used to check tier upgrade eligibility.
    # Every completed trade counts regardless of size.
    # -------------------------------------------------------

    # Total NGN payout of all completed trades ever
    total_traded_ngn = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # Total number of completed trades ever
    total_trades_count = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    # Total NGN received from cashback across all trades
    total_cashback_earned = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # Total NGN received from end-of-month bonuses
    total_monthly_bonuses_earned = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # -------------------------------------------------------
    # CURRENT MONTH TRACKING
    # These reset at the start of every month by the Celery job.
    # Only qualifying trades count here —
    # trades with payout ≥ min_qualifying_trade_amount.
    # -------------------------------------------------------

    # Total NGN from qualifying trades this month only
    current_month_traded = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # Stored as "YYYY-MM" e.g. "2025-03"
    # When this does not match the current month,
    # the Celery job knows it is time to process and reset.
    current_month_period = db.Column(
        db.String(7),
        nullable=True
    )

    # -------------------------------------------------------
    # MAINTENANCE STREAK
    # Tracks how many months in a row they missed maintenance.
    # 0 = currently compliant
    # 1 = missed last month (warning sent, no drop yet)
    # 2 = missed two months in a row → drop one tier
    # -------------------------------------------------------
    consecutive_months_missed = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    # -------------------------------------------------------
    # TIER HISTORY
    # -------------------------------------------------------

    # When did they reach their current tier?
    # Shown on the ranking page as "Gold since March 2025"
    tier_upgraded_at = db.Column(
        db.DateTime,
        nullable=True
    )

    # What tier were they before the current one?
    # Used to show "You just upgraded from Silver to Gold!"
    previous_tier = db.Column(
        db.String(20),
        nullable=True
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    # -------------------------------------------------------
    # HELPER METHODS
    # -------------------------------------------------------

    TIER_ORDER = ["Bronze", "Silver", "Gold", "Diamond", "Platinum"]

    def get_next_tier(self):
        """
        Returns the name of the next tier above current.
        Returns None if already at Platinum (highest tier).

        Examples:
            Bronze  → "Silver"
            Gold    → "Diamond"
            Platinum → None
        """
        try:
            index = self.TIER_ORDER.index(self.tier)
            if index < len(self.TIER_ORDER) - 1:
                return self.TIER_ORDER[index + 1]
            return None
        except ValueError:
            return None

    def get_previous_tier(self):
        """
        Returns the tier directly below current.
        Returns None if already at Bronze (lowest tier).

        Used by the downgrade logic in ranking_service.py.
        """
        try:
            index = self.TIER_ORDER.index(self.tier)
            if index > 0:
                return self.TIER_ORDER[index - 1]
            return None
        except ValueError:
            return None

    def progress_to_next_tier(self, current_threshold, next_threshold):
        """
        Returns percentage progress toward the next tier.
        Used to draw the progress bar on the ranking page.

        Arguments:
            current_threshold — the NGN threshold for the current tier
            next_threshold    — the NGN threshold for the next tier

        Example:
            User has ₦4,500,000 total traded
            Current tier: Silver (₦1,000,000 threshold)
            Next tier:    Gold   (₦10,000,000 threshold)

            Progress = (4,500,000 - 1,000,000)
                     / (10,000,000 - 1,000,000)
                     = 3,500,000 / 9,000,000
                     = 38.9%
        """
        if next_threshold <= 0:
            return 100.0

        total = float(self.total_traded_ngn)

        if total >= next_threshold:
            return 100.0

        range_size = next_threshold - current_threshold
        progress = total - current_threshold

        if range_size <= 0:
            return 100.0

        return round((progress / range_size) * 100, 1)

    def to_dict(self):
        return {
            "tier": self.tier,
            "previous_tier": self.previous_tier,
            "next_tier": self.get_next_tier(),
            "tier_upgraded_at": (
                self.tier_upgraded_at.isoformat()
                if self.tier_upgraded_at else None
            ),

            # Lifetime stats
            "total_traded_ngn": float(self.total_traded_ngn),
            "total_trades_count": self.total_trades_count,
            "total_cashback_earned": float(self.total_cashback_earned),
            "total_monthly_bonuses_earned": float(
                self.total_monthly_bonuses_earned
            ),

            # This month
            "current_month_traded": float(self.current_month_traded),
            "current_month_period": self.current_month_period,

            # Maintenance
            "consecutive_months_missed": self.consecutive_months_missed,
        }

    def __repr__(self):
        return f"<Ranking user_id={self.user_id} tier={self.tier}>"