# NEW FILE — Phase 5.1
# Stores NGN rates per USD for each bank category.
# Email transfers and tag transfers have different rates
# because platforms charge differently for each method.
# Rate logic mirrors GiftcardRate — admin sets market rate,
# system calculates user rate using margin.

import uuid
from datetime import datetime
from app.extensions import db


class BankCategoryRate(db.Model):
    """
    The bank_category_rates table.

    One row = one transfer type for one bank category.
    A single BankCategory can have two rows:
      - one for "email" transfers
      - one for "tag" transfers

    Rate logic (UPDATED):
      Admin sets market_rate_per_usd (the exact NGN per $1 the user receives).
      If margin_percentage is explicitly set on this rate, the system deducts
      that margin to calculate user_rate. If no margin is set (None), the
      admin rate IS the user rate — zero deduction applied.

      user_rate = market_rate × (1 - margin/100)
      When margin is None → margin treated as 0 → user_rate = market_rate

    User rate is NEVER stored — calculated fresh every time.

    Margin source (in priority order):
      1. This rate's own margin_percentage if explicitly set
      2. 0.0 (no deduction) — platform default is NOT applied automatically

    Example rows:
      Chime | email | market=₦1,550 | margin=null  → user gets ₦1,550/USD
      Chime | tag   | market=₦1,520 | margin=8.00  → user gets ₦1,398.40/USD
    """

    __tablename__ = "bank_category_rates"

    id = db.Column(
        db.String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    # FK → bank_categories.id
    bank_category_id = db.Column(
        db.String(36),
        db.ForeignKey("bank_categories.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    # "email" or "tag"
    # Matches the supports_email / supports_tag flags on BankCategory
    transfer_type = db.Column(
        db.String(10),
        nullable=False
    )

    # The exact NGN per $1 the user receives when no margin is set.
    # If margin_percentage is set, user receives less (market - margin).
    # Admin sets this deliberately — it IS the user rate by default.
    market_rate_per_usd = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=0.00
    )

    # Snapshot of the rate before the last admin update.
    previous_market_rate_per_usd = db.Column(
        db.Numeric(10, 2),
        nullable=True
    )

    # Per-rate margin override — optional.
    # None  → 0% margin, no deduction, user gets market_rate exactly.
    # 10.0  → 10% deducted, user gets market_rate × 0.90.
    # The platform default margin is NOT applied automatically here.
    margin_percentage = db.Column(
        db.Numeric(5, 2),
        nullable=True
    )

    # Minimum USD amount the user can send via this route
    min_amount_usd = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=1.00
    )

    # Maximum USD amount per single transaction
    # None = no limit
    max_amount_usd = db.Column(
        db.Numeric(10, 2),
        nullable=True
    )

    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    # Prevent duplicate transfer_type for the same bank category
    __table_args__ = (
        db.UniqueConstraint(
            "bank_category_id",
            "transfer_type",
            name="unique_bank_category_rate"
        ),
    )

    # --------------------------------------------------
    # CALCULATED METHODS
    # --------------------------------------------------

    def get_effective_margin(self, platform_default=10.0):
        """
        Returns the margin to use for this rate.

        IMPORTANT: platform_default is intentionally ignored here.
        If the admin set an explicit margin_percentage on this rate,
        that value is used. Otherwise, 0.0 is returned — meaning the
        rate the admin typed IS exactly what the user receives.

        The platform_default parameter is kept in the signature for
        compatibility with call sites that pass it, but it is not used.
        """
        if self.margin_percentage is not None:
            return float(self.margin_percentage)
        return 0.0  # no margin set → no deduction → admin rate = user rate

    def calculate_user_rate(self, platform_default=10.0):
        """
        NGN the user receives per $1 they send.

        With no margin set:
          Chime email ₦1,550 → user gets ₦1,550 per USD

        With explicit margin:
          Chime tag ₦1,520 @ 8% → user gets ₦1,520 × 0.92 = ₦1,398.40
        """
        margin = self.get_effective_margin(platform_default)
        return int(float(self.market_rate_per_usd) * (1 - margin / 100))

    def calculate_user_payout(self, amount_usd, platform_default=10.0):
        """
        Total NGN the user receives for a given USD amount.
        $100 via Chime email @ ₦1,550: 100 × ₦1,550 = ₦155,000
        """
        return int(float(amount_usd) * self.calculate_user_rate(platform_default))

    def calculate_your_profit(self, amount_usd, platform_default=10.0):
        """
        Your NGN profit on a given USD amount.

        With no margin set, your profit comes entirely from the spread
        you built into the market_rate itself (difference between what
        you receive from the platform and what you pay the user).

        With explicit margin set:
          revenue = amount × market_rate
          payout  = amount × user_rate
          profit  = revenue - payout
        """
        revenue = float(amount_usd) * float(self.market_rate_per_usd)
        payout = self.calculate_user_payout(amount_usd, platform_default)
        return revenue - payout

    def get_change_percent(self):
        if self.previous_market_rate_per_usd is None:
            return None
        prev = float(self.previous_market_rate_per_usd)
        if prev == 0:
            return None
        curr = float(self.market_rate_per_usd)
        return round(((curr - prev) / prev) * 100, 2)

    def to_dict(self, platform_default=10.0, admin=False):
        data = {
            "id": self.id,
            "bank_category_id": self.bank_category_id,
            "transfer_type": self.transfer_type,
            "user_rate_per_usd": self.calculate_user_rate(platform_default),
            "change_percent": self.get_change_percent(),
            "min_amount_usd": float(self.min_amount_usd),
            "max_amount_usd": (
                float(self.max_amount_usd) if self.max_amount_usd else None
            ),
            "is_active": self.is_active,
        }
        # Market rate and margin only exposed to admin
        if admin:
            data.update({
                "market_rate_per_usd": float(self.market_rate_per_usd),
                "margin_percentage": self.get_effective_margin(platform_default),
                "uses_custom_margin": self.margin_percentage is not None,
            })
        return data

    def __repr__(self):
        return (
            f"<BankCategoryRate "
            f"category={self.bank_category_id} "
            f"type={self.transfer_type} "
            f"market={self.market_rate_per_usd}>"
        )