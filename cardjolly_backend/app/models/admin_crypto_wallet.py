# UPDATED — Phase 5.4
# AdminCryptoWallet is now fully standalone — no FK to SupportedCryptoPlatform.
# SupportedCryptoPlatform is only for user withdrawal accounts (Phase 4).
# This model is for the admin's own receiving wallets used in the trading flow.
#
# Changes from Phase 5.1:
#   REMOVED: crypto_platform_id FK column
#   REMOVED: platform relationship to SupportedCryptoPlatform
#   REMOVED: unique_admin_wallet constraint (was on crypto_platform_id + address + network)
#   ADDED:   name   — crypto display name e.g. "Bitcoin", "USDT TRC20"
#   ADDED:   symbol — ticker e.g. "BTC", "USDT", "ETH"
#   ADDED:   logo_url — crypto logo shown to user on sell page
#   ADDED:   unique_admin_wallet constraint on (name, network) — one wallet per combo
#   ADDED:   rates relationship to AdminCryptoWalletRate

import uuid
from datetime import datetime
from app.extensions import db


class AdminCryptoWallet(db.Model):
    """
    The admin_crypto_wallets table.

    Each row is one crypto receiving wallet the admin owns.
    Completely standalone — not linked to SupportedCryptoPlatform.
    SupportedCryptoPlatform is only for user withdrawal accounts.

    When a user wants to sell crypto, the frontend reads the
    active wallet for their chosen crypto and shows the
    wallet address, QR code and logo to the user.

    Example rows:
      Bitcoin      | BTC  | BTC   | bc1qxxxxxxxxxx  | active
      USDT TRC20   | USDT | TRC20 | TJxxxxxxxxxx    | active
      Ethereum     | ETH  | ERC20 | 0xxxxxxxxxx     | active
      USDT ERC20   | USDT | ERC20 | 0xxxxxxxxxx     | inactive
    """

    __tablename__ = "admin_crypto_wallets"

    id = db.Column(
        db.String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    # Display name shown to user in the dropdown
    # e.g. "Bitcoin", "USDT TRC20", "Ethereum", "BNB"
    name = db.Column(
        db.String(100),
        nullable=False
    )

    # Ticker symbol for the crypto
    # e.g. "BTC", "USDT", "ETH", "BNB", "SOL"
    symbol = db.Column(
        db.String(20),
        nullable=False
    )

    # The actual wallet address shown to the user
    # e.g. "bc1qxxxxxxxxxxxxxxxxxxxxxxxxxx" (BTC mainnet)
    # e.g. "TJxxxxxxxxxxxxxxxxxxxxxxxxxx"   (TRC20)
    wallet_address = db.Column(
        db.String(200),
        nullable=False
    )

    # Network this address belongs to
    # e.g. "BTC", "TRC20", "ERC20", "BEP20", "SOL"
    # Free text — admin can add any network without code changes
    network = db.Column(
        db.String(30),
        nullable=False
    )

    # Optional human label shown only in admin panel, never to users
    # e.g. "Main USDT wallet", "Cold storage BTC"
    label = db.Column(
        db.String(100),
        nullable=True
    )

    # Crypto logo image stored on Cloudinary
    # Shown to user on the sell-crypto page alongside the wallet address
    # e.g. Bitcoin logo, USDT logo, Ethereum logo
    logo_url = db.Column(
        db.String(500),
        nullable=True
    )

    # QR code image stored on Cloudinary
    # Shown to user so they can scan instead of typing the address
    qr_code_url = db.Column(
        db.String(500),
        nullable=True
    )

    # Only active wallets are shown to users
    # Admin can deactivate without deleting — preserves transaction history
    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    # ── Withdrawal fields ────────────────────────────────────────────────────
    # When withdrawal_enabled is True this wallet appears on the withdraw page.
    # Admin controls this per crypto — they can offer buying without withdrawal.
    withdrawal_enabled = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    # NGN per $1 USD used for the withdrawal conversion.
    # If None, the buying rate from AdminCryptoWalletRate is used instead.
    # This lets admin set a different rate for withdrawals vs buying.
    # Example: buy USDT at ₦1,520/$ but only give ₦1,480/$ on withdrawal.
    withdrawal_rate_ngn_per_usd = db.Column(
        db.Numeric(20, 2),
        nullable=True
    )

    # Gas fee in USD deducted per withdrawal transaction.
    # If None, the platform default from PlatformSettings is used.
    # Each crypto has different network fees — BTC can be $5+, TRC20 is $1.
    withdrawal_gas_fee_usd = db.Column(
        db.Numeric(10, 2),
        nullable=True
    )

    # Minimum USD amount the user must RECEIVE after gas fee deduction.
    # Checked as: (ngn_amount / withdrawal_rate) - gas_fee >= min_withdrawal_usd
    # Stored in USD so it stays consistent even as NGN rates fluctuate.
    # If None, no minimum is enforced.
    min_withdrawal_usd = db.Column(
        db.Numeric(10, 2),
        nullable=True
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

    # One wallet per name+network combo
    # e.g. can't have two "USDT TRC20" wallets — use label to distinguish
    __table_args__ = (
        db.UniqueConstraint(
            "name",
            "network",
            name="unique_admin_wallet"
        ),
    )

    # One wallet → one rate
    # lazy="dynamic" so we can call .first() and .count() on it
    rates = db.relationship(
        "AdminCryptoWalletRate",
        backref="wallet",
        lazy="dynamic",
        cascade="all, delete-orphan"
    )

    def to_dict(self, admin=False):
        data = {
            "id": self.id,
            "name": self.name,
            "symbol": self.symbol,
            "wallet_address": self.wallet_address,
            "network": self.network,
            "logo_url": self.logo_url,
            "qr_code_url": self.qr_code_url,
            "is_active": self.is_active,
            "withdrawal_enabled": self.withdrawal_enabled,
            "withdrawal_gas_fee_usd": (
                float(self.withdrawal_gas_fee_usd)
                if self.withdrawal_gas_fee_usd is not None else None
            ),
            "min_withdrawal_usd": (
                float(self.min_withdrawal_usd)
                if self.min_withdrawal_usd is not None else None
            ),
        }
        # Withdrawal rate only exposed when set — both admin and user need it
        if self.withdrawal_rate_ngn_per_usd is not None:
            data["withdrawal_rate_ngn_per_usd"] = float(
                self.withdrawal_rate_ngn_per_usd
            )
        else:
            data["withdrawal_rate_ngn_per_usd"] = None

        # label and timestamps only exposed to admin
        if admin:
            data["label"] = self.label
            data["created_at"] = (
                self.created_at.isoformat() if self.created_at else None
            )
        return data

    def __repr__(self):
        return (
            f"<AdminCryptoWallet "
            f"name={self.name} "
            f"network={self.network}>"
        )