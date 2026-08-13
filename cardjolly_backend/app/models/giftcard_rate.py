from datetime import datetime
from app.extensions import db


class GiftcardRate(db.Model):
    """
    The giftcard_rates table.
    One row = one specific tradeable combination:
      Brand + Country + Currency + Card Type

    Card type options:
      "ecode"    — digital code, higher rate (lower fraud risk)
      "physical" — plastic card with scratched PIN, lower rate

    Rate logic:
      Admin sets market_rate_per_unit (what YOU receive)
      System calculates user rate automatically:
        user_rate = market_rate × (1 - margin/100)
      User rate is NEVER stored — always calculated fresh

    Margin source (in priority order):
      1. This rate's own margin_percentage if set
      2. PlatformSettings.default_margin_percentage

    Example rows:
      Apple | USD | United States  | ecode    | market=₦1,000 | fx=1.00
      Apple | USD | United States  | physical | market=₦960   | fx=1.00
      Apple | AUD | Australia      | ecode    | market=₦640   | fx=0.65
      Apple | AUD | Australia      | physical | market=₦620   | fx=0.65
    """

    __tablename__ = "giftcard_rates"

    id = db.Column(db.String(36), primary_key=True)

    giftcard_type_id = db.Column(
        db.String(36),
        db.ForeignKey("giftcard_types.id"),
        nullable=False,
        index=True
    )

    # Currency code on the card — "USD", "AUD", "GBP", "EUR"
    currency = db.Column(db.String(10), nullable=False)

    # Human readable country for UI
    country = db.Column(db.String(100), nullable=False)

    # Flag emoji — "🇺🇸", "🇦🇺", "🇬🇧"
    country_flag = db.Column(db.String(10), nullable=True)

    # "ecode" or "physical"
    card_type = db.Column(
        db.String(10),
        nullable=False,
        default="ecode"
    )

    # What YOU actually receive per 1 unit of this currency
    # Admin sets this. NEVER shown to users.
    market_rate_per_unit = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=0.00
    )

    # Snapshot of the rate before the last admin update.
    # Used to calculate change_percent for the live rates display.
    previous_market_rate_per_unit = db.Column(
        db.Numeric(10, 2),
        nullable=True
    )

    # Per-rate margin override
    # None = use PlatformSettings.default_margin_percentage
    margin_percentage = db.Column(
        db.Numeric(5, 2),
        nullable=True
    )

    # ADDED — Phase 5.1
    # Forex rate: how many USD is 1 unit of this currency worth.
    # Used to calculate USD equivalent for bonus threshold checks.
    # Admin updates this periodically (weekly or when rates shift).
    #
    # Examples:
    #   USD → 1.0000  (1 USD = 1 USD, never changes)
    #   AUD → 0.6500  (1 AUD ≈ 0.65 USD)
    #   GBP → 1.2700  (1 GBP ≈ 1.27 USD)
    #   EUR → 1.0800  (1 EUR ≈ 1.08 USD)
    #   CAD → 0.7400  (1 CAD ≈ 0.74 USD)
    #
    # Formula used when a trade is submitted:
    #   usd_equivalent = card_value × fx_rate_to_usd
    #
    # Default is 1.0 so existing USD rows need no migration update.
    fx_rate_to_usd = db.Column(
        db.Numeric(10, 6),
        nullable=False,
        default=1.000000
    )

    # Fixed denominations this card comes in
    # e.g. "25,50,100,200" — None means any amount accepted
    available_denominations = db.Column(
        db.String(100),
        nullable=True
    )

    min_value = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=1.00
    )

    max_value = db.Column(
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

    # Prevent duplicate combinations
    __table_args__ = (
        db.UniqueConstraint(
            "giftcard_type_id",
            "currency",
            "country",
            "card_type",
            name="unique_card_rate"
        ),
    )

    # --------------------------------------------------
    # CALCULATED METHODS
    # --------------------------------------------------

    def get_effective_margin(self, platform_default=10.0):
        if self.margin_percentage is not None:
            return float(self.margin_percentage)
        return platform_default

    def calculate_user_rate(self, platform_default=10.0):
        """
        What the user receives per unit of this card.
        Apple USD ecode:     ₦1,000 × 0.90 = ₦900
        Apple USD physical:  ₦960  × 0.90 = ₦864
        Apple AUD ecode:     ₦640  × 0.90 = ₦576
        """
        margin = self.get_effective_margin(platform_default)
        return int(float(self.market_rate_per_unit) * (1 - margin / 100))

    def calculate_user_payout(self, card_value, platform_default=10.0):
        """
        Total NGN user receives for a given card value.
        Apple AUD ecode $100: 100 × ₦576 = ₦57,600
        """
        return int(float(card_value) * self.calculate_user_rate(platform_default))

    def calculate_your_profit(self, card_value, platform_default=10.0):
        """
        Your profit on a given card value.
        Apple USD ecode $100:
          revenue = 100 × ₦1,000 = ₦100,000
          payout  = 100 × ₦900   = ₦90,000
          profit  =                ₦10,000
        """
        revenue = float(card_value) * float(self.market_rate_per_unit)
        payout = self.calculate_user_payout(card_value, platform_default)
        return revenue - payout

    # ADDED — Phase 5.1
    def calculate_usd_equivalent(self, card_value):
        """
        Converts a card face value to its USD equivalent.
        Used for bonus threshold checks.

        Examples:
          USD $100  → 100 × 1.00   = 100.00 USD
          AUD $100  → 100 × 0.65   = 65.00 USD
          GBP £100  → 100 × 1.27   = 127.00 USD

        If usd_equivalent >= platform_settings.min_qualifying_trade_usd
        → bonuses are triggered on approval.
        """
        return float(card_value) * float(self.fx_rate_to_usd)

    def get_denominations_list(self):
        if not self.available_denominations:
            return None
        return [float(d) for d in self.available_denominations.split(",")]

    def get_change_percent(self):
        """
        Percentage change between the current and previous market rate.
        Returns None when no previous rate exists yet.
        """
        if self.previous_market_rate_per_unit is None:
            return None
        prev = float(self.previous_market_rate_per_unit)
        if prev == 0:
            return None
        curr = float(self.market_rate_per_unit)
        return round(((curr - prev) / prev) * 100, 2)

    def to_dict(self, platform_default=10.0, admin=False):
        data = {
            "id": self.id,
            "giftcard_type_id": self.giftcard_type_id,
            "currency": self.currency,
            "country": self.country,
            "country_flag": self.country_flag,
            "card_type": self.card_type,
            "user_rate_per_unit": self.calculate_user_rate(platform_default),
            "change_percent": self.get_change_percent(),
            # ADDED — Phase 5.1: fx_rate exposed so frontend can
            # show USD equivalent to the user if needed
            "fx_rate_to_usd": float(self.fx_rate_to_usd),
            "available_denominations": self.get_denominations_list(),
            "min_value": float(self.min_value),
            "max_value": float(self.max_value) if self.max_value else None,
            "is_active": self.is_active,
        }
        if admin:
            data.update({
                "market_rate_per_unit": float(self.market_rate_per_unit),
                "margin_percentage": self.get_effective_margin(platform_default),
                "uses_custom_margin": self.margin_percentage is not None,
            })
        return data

    def __repr__(self):
        return (
            f"<GiftcardRate {self.giftcard_type_id} "
            f"{self.currency} {self.card_type} "
            f"market={self.market_rate_per_unit}>"
        )