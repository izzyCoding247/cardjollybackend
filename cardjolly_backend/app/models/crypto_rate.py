from datetime import datetime
from app.extensions import db


class CryptoRate(db.Model):
    """
    The crypto_rates table.

    TWO COMPLETELY SEPARATE PURPOSES:

    ─────────────────────────────────────────────────
    PURPOSE 1 — USER SELLS CRYPTO TO YOU (Trade)
    ─────────────────────────────────────────────────
    User sends BTC/USDT to your wallet.
    You confirm receipt, credit their NGN balance.
    Rate = buying_rate_per_unit minus your buying margin.

    Example (BTC):
      buying_rate_per_unit = ₦85,000,000 per BTC
      buying_margin        = 5%
      user receives        = ₦85,000,000 × 0.95
                           = ₦80,750,000 per BTC

    ─────────────────────────────────────────────────
    PURPOSE 2 — USER WITHDRAWS NGN BALANCE AS CRYPTO
    ─────────────────────────────────────────────────
    User wants their NGN balance paid out as BTC.
    Deliberately expensive to push toward bank withdrawal.

    Admin sets THREE things independently:
      withdrawal_base_rate         e.g. ₦1,200 per $1
      withdrawal_markup_percentage e.g. 15%   (typed separately)
      gas_fee_usd                  e.g. $1.50 (shown as $ subtotal)

    System calculates:
      final_rate   = ₦1,200 × (1 + 15/100) = ₦1,380 per $1
      $ before gas = ₦100,000 ÷ ₦1,380     = $72.46
      gas fee      = $1.50 shown separately
      $ received   = $72.46 - $1.50         = $70.96 in BTC

    User sees the full breakdown before confirming.
    ─────────────────────────────────────────────────
    """

    __tablename__ = "crypto_rates"

    id = db.Column(db.String(36), primary_key=True)

    # "BTC", "USDT_TRC20", "USDT_ERC20", "ETH"
    crypto_symbol = db.Column(
        db.String(20),
        unique=True,
        nullable=False
    )

    # "Bitcoin", "Tether (TRC20)", "Tether (ERC20)"
    name = db.Column(db.String(100), nullable=False)

    # Crypto logo on Cloudinary
    image_url = db.Column(db.String(500), nullable=True)

    # Shown to user so they send on correct network
    # "Bitcoin Network", "TRC20 Network", "ERC20 Network"
    network_label = db.Column(db.String(50), nullable=True)

    # --------------------------------------------------
    # PURPOSE 1 — BUYING RATE
    # When user sells crypto to you
    # --------------------------------------------------

    # NGN per 1 unit of this crypto — admin sets manually
    # NEVER shown to users
    buying_rate_per_unit = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # Margin when buying crypto from users
    # None = use PlatformSettings.default_crypto_margin_percentage
    buying_margin_percentage = db.Column(
        db.Numeric(5, 2),
        nullable=True
    )

    # YOUR wallet address shown to user during trade
    receiving_wallet_address = db.Column(
        db.String(200),
        nullable=True
    )

    min_buy_amount = db.Column(
        db.Numeric(20, 8),
        nullable=False,
        default=0.00000001
    )

    max_buy_amount = db.Column(
        db.Numeric(20, 8),
        nullable=True
    )

    # --------------------------------------------------
    # PURPOSE 2 — WITHDRAWAL RATE
    # When user withdraws NGN balance as crypto
    # All three fields set by admin independently
    # --------------------------------------------------

    # Base NGN-to-dollar conversion rate
    # e.g. 1200.00 = ₦1,200 per $1 before markup
    withdrawal_base_rate = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # Extra % added on top of base rate — typed separately by admin
    # final_rate = base_rate × (1 + markup/100)
    # None = use PlatformSettings.crypto_withdrawal_markup_percentage
    withdrawal_markup_percentage = db.Column(
        db.Numeric(5, 2),
        nullable=True
    )

    # Gas fee in USD — shown as separate dollar subtotal to user
    # Subtracted from dollar amount AFTER rate conversion
    # None = use PlatformSettings.crypto_withdrawal_gas_fee_usd
    gas_fee_usd = db.Column(
        db.Numeric(10, 2),
        nullable=True
    )

    # Minimum NGN required to request crypto withdrawal
    min_withdrawal_ngn = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=10000.00
    )

    # --------------------------------------------------
    # FLAGS
    # --------------------------------------------------

    # Can users sell this crypto to you?
    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    # Can users withdraw their NGN balance as this crypto?
    # Off by default — you enable manually per crypto
    withdrawal_enabled = db.Column(
        db.Boolean,
        nullable=False,
        default=False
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

    # --------------------------------------------------
    # BUYING CALCULATIONS
    # --------------------------------------------------

    def get_buying_margin(self, platform_default=5.0):
        if self.buying_margin_percentage is not None:
            return float(self.buying_margin_percentage)
        return platform_default

    def calculate_buying_user_rate(self, platform_default=5.0):
        """
        NGN per unit the user receives when selling crypto.
        BTC: ₦85,000,000 × 0.95 = ₦80,750,000 per BTC
        """
        margin = self.get_buying_margin(platform_default)
        return int(float(self.buying_rate_per_unit) * (1 - margin / 100))

    def calculate_buying_payout(self, crypto_amount, platform_default=5.0):
        """
        Total NGN for a given crypto amount.
        0.01 BTC: 0.01 × ₦80,750,000 = ₦807,500
        """
        return int(float(crypto_amount) * self.calculate_buying_user_rate(
            platform_default
        ))

    # --------------------------------------------------
    # WITHDRAWAL CALCULATIONS
    # --------------------------------------------------

    def get_withdrawal_markup(self, platform_default=15.0):
        if self.withdrawal_markup_percentage is not None:
            return float(self.withdrawal_markup_percentage)
        return platform_default

    def get_gas_fee_usd(self, platform_default=1.50):
        if self.gas_fee_usd is not None:
            return float(self.gas_fee_usd)
        return platform_default

    def calculate_withdrawal_final_rate(self, platform_markup_default=15.0):
        """
        NGN per dollar after markup applied.
        ₦1,200 × (1 + 0.15) = ₦1,380 per $1
        Higher rate = fewer dollars per NGN = worse for user.
        """
        markup = self.get_withdrawal_markup(platform_markup_default)
        return float(self.withdrawal_base_rate) * (1 + markup / 100)

    def calculate_withdrawal_breakdown(
        self,
        ngn_amount,
        platform_markup_default=15.0,
        platform_gas_default=1.50
    ):
        """
        Full fee breakdown shown to user BEFORE they confirm.

        ₦100,000 withdrawal as BTC:
          base_rate      = ₦1,200/$
          markup         = 15%
          final_rate     = ₦1,380/$
          $ before gas   = ₦100,000 ÷ ₦1,380 = $72.46
          gas fee        = $1.50  ← separate $ subtotal
          $ you receive  = $72.46 - $1.50 = $70.96
        """
        final_rate = self.calculate_withdrawal_final_rate(
            platform_markup_default
        )
        gas_fee = self.get_gas_fee_usd(platform_gas_default)

        if final_rate <= 0:
            return None

        usd_before_gas = float(ngn_amount) / final_rate
        usd_after_gas = usd_before_gas - gas_fee

        if usd_after_gas <= 0:
            return None

        return {
            "ngn_amount": float(ngn_amount),
            "base_rate_ngn_per_usd": float(self.withdrawal_base_rate),
            "markup_percentage": self.get_withdrawal_markup(
                platform_markup_default
            ),
            "final_rate_ngn_per_usd": round(final_rate, 2),
            "usd_before_gas": round(usd_before_gas, 8),
            "gas_fee_usd": round(gas_fee, 2),
            "usd_after_gas": round(usd_after_gas, 8),
            "crypto_symbol": self.crypto_symbol,
            "crypto_amount": round(usd_after_gas, 8),
        }

    def to_dict(self, platform_buying_margin=5.0, admin=False):
        user_buy_rate = self.calculate_buying_user_rate(platform_buying_margin)
        data = {
            "id": self.id,
            "crypto_symbol": self.crypto_symbol,
            "name": self.name,
            "image_url": self.image_url,
            "network_label": self.network_label,
            "receiving_wallet_address": self.receiving_wallet_address,
            "buying_user_rate_per_unit": user_buy_rate,
            "min_buy_amount": float(self.min_buy_amount),
            "max_buy_amount": (
                float(self.max_buy_amount) if self.max_buy_amount else None
            ),
            "is_active": self.is_active,
            "withdrawal_enabled": self.withdrawal_enabled,
            "min_withdrawal_ngn": float(self.min_withdrawal_ngn),
        }
        if admin:
            data.update({
                "buying_rate_per_unit": float(self.buying_rate_per_unit),
                "buying_margin_percentage": self.get_buying_margin(
                    platform_buying_margin
                ),
                "withdrawal_base_rate": float(self.withdrawal_base_rate),
                "withdrawal_markup_percentage": self.get_withdrawal_markup(),
                "gas_fee_usd": self.get_gas_fee_usd(),
                "final_withdrawal_rate": round(
                    self.calculate_withdrawal_final_rate(), 2
                ),
            })
        return data

    def __repr__(self):
        return (
            f"<CryptoRate {self.crypto_symbol} "
            f"buy={self.buying_rate_per_unit} "
            f"withdrawal_base={self.withdrawal_base_rate}>"
        )