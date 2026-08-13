# NEW FILE — Phase 5.4
# Stores NGN rates per unit for each admin crypto receiving wallet.
# Each AdminCryptoWallet has exactly one rate row (enforced by unique constraint).
#
# Rate logic — Option A (same fix applied to BankCategoryRate):
#   Admin sets market_rate_per_unit — this IS exactly what the user receives.
#   margin_percentage = None  → 0% deduction → user gets market_rate exactly.
#   margin_percentage = 5.0   → 5% deducted → user gets market_rate × 0.95.
#   Platform default margin is intentionally NOT applied automatically.
#
# Example rows:
#   BTC wallet  | market=₦95,000,000 | margin=null → user gets ₦95,000,000/BTC
#   USDT wallet | market=₦1,550      | margin=5.0  → user gets ₦1,472.50/USDT

import uuid
from datetime import datetime
from app.extensions import db


class AdminCryptoWalletRate(db.Model):
    """
    The admin_crypto_wallet_rates table.

    One row per AdminCryptoWallet.
    The unique constraint on admin_crypto_wallet_id enforces this.
    """

    __tablename__ = "admin_crypto_wallet_rates"

    id = db.Column(
        db.String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    # FK → admin_crypto_wallets.id
    # Deleting a wallet cascades and removes its rate automatically
    admin_crypto_wallet_id = db.Column(
        db.String(36),
        db.ForeignKey("admin_crypto_wallets.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    # NGN per 1 unit of this crypto
    # e.g. ₦95,000,000 per 1 BTC  |  ₦1,550 per 1 USDT  |  ₦5,200,000 per 1 ETH
    # Admin sets this deliberately — it IS the user rate when no margin is set.
    # Numeric(20,2) — large precision needed for high-value cryptos like BTC
    market_rate_per_unit = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # Snapshot of the rate before the last admin update.
    previous_market_rate_per_unit = db.Column(
        db.Numeric(20, 2),
        nullable=True
    )

    # Per-rate margin override — optional.
    # None  → 0% margin, no deduction, user gets market_rate exactly (Option A).
    # 5.0   → 5% deducted, user gets market_rate × 0.95.
    # Platform default margin is NOT applied automatically.
    margin_percentage = db.Column(
        db.Numeric(5, 2),
        nullable=True
    )

    # Minimum USD equivalent the user must send
    # Stored as USD so it works for any crypto regardless of unit price
    min_amount_usd = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=1.00
    )

    # Maximum USD equivalent per single transaction
    # None = no upper limit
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

    # One rate per wallet — enforced at DB level
    __table_args__ = (
        db.UniqueConstraint(
            "admin_crypto_wallet_id",
            name="unique_crypto_wallet_rate"
        ),
    )

    # --------------------------------------------------
    # CALCULATED METHODS — Option A fix
    # None margin = 0.0, NOT platform default
    # --------------------------------------------------

    def get_effective_margin(self, platform_default=10.0):
        """
        Returns the margin percentage to apply for this rate.

        platform_default parameter is intentionally ignored.
        If admin set an explicit margin_percentage, that is used.
        If margin_percentage is None, returns 0.0 — no deduction.
        The rate admin typed IS exactly what the user receives.
        """
        if self.margin_percentage is not None:
            return float(self.margin_percentage)
        return 0.0

    def calculate_user_rate(self, platform_default=10.0):
        """
        NGN the user receives per 1 unit of this crypto.

        No margin (None):
          BTC ₦95,000,000 → user gets ₦95,000,000 per BTC

        Explicit 5% margin:
          USDT ₦1,550 → user gets ₦1,550 × 0.95 = ₦1,472.50
        """
        margin = self.get_effective_margin(platform_default)
        return int(float(self.market_rate_per_unit) * (1 - margin / 100))

    def calculate_user_payout(self, amount_units, platform_default=10.0):
        """
        Total NGN the user receives for a given crypto amount.
        0.01 BTC @ ₦95,000,000/BTC → 0.01 × ₦95,000,000 = ₦950,000
        """
        return int(float(amount_units) * self.calculate_user_rate(platform_default))

    def get_change_percent(self):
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
            "admin_crypto_wallet_id": self.admin_crypto_wallet_id,
            "user_rate_per_unit": self.calculate_user_rate(platform_default),
            "change_percent": self.get_change_percent(),
            "min_amount_usd": float(self.min_amount_usd),
            "max_amount_usd": (
                float(self.max_amount_usd) if self.max_amount_usd else None
            ),
            "is_active": self.is_active,
        }
        # Market rate and margin details only exposed to admin
        if admin:
            data.update({
                "market_rate_per_unit": float(self.market_rate_per_unit),
                "margin_percentage": self.get_effective_margin(platform_default),
                "uses_custom_margin": self.margin_percentage is not None,
                "created_at": (
                    self.created_at.isoformat() if self.created_at else None
                ),
            })
        return data

    def __repr__(self):
        return (
            f"<AdminCryptoWalletRate "
            f"wallet={self.admin_crypto_wallet_id} "
            f"rate={self.market_rate_per_unit}>"
        )