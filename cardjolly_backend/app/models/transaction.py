import uuid
from datetime import datetime
from app.extensions import db


def generate_order_id():
    """
    Generates a human-readable order ID like BC-A1B2C3D4.
    Shown to the user and admin to reference a specific trade.
    """
    return "BC-" + str(uuid.uuid4()).replace("-", "")[:8].upper()


class Transaction(db.Model):
    """
    Every trade submitted on the platform.

    Supports three trade types:
      - giftcard  → user sells a gift card
      - bank      → user sends money via Chime, CashApp etc.
      - crypto    → user sends BTC, USDT etc.

    Only the fields relevant to each trade type are populated.
    Fields for other trade types are left null.

    Giftcard trades:  giftcard_rate_id, card_value, card_code
    Bank trades:      bank_category_id, transfer_type, sender_name, amount_usd
    Crypto trades:    admin_crypto_wallet_id, amount_usd
    All trades:       order_id, trade_type, rate_at_time, payout_amount,
                      status, images, timestamps
    """

    __tablename__ = "transactions"

    id = db.Column(
        db.String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    # Human-readable reference e.g. BC-A1B2C3D4
    # Shown in the UI and admin panel for easy lookup
    order_id = db.Column(
        db.String(20),
        unique=True,
        nullable=False,
        default=generate_order_id
    )

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    # "giftcard", "bank", "crypto"
    trade_type = db.Column(
        db.String(10),
        nullable=False,
        index=True
    )

    # ── Gift card fields ────────────────────────────────────────────────────
    # FK to giftcard_rates — nullable because bank/crypto trades don't use it
    giftcard_rate_id = db.Column(
        db.String(36),
        db.ForeignKey("giftcard_rates.id"),
        nullable=True
    )

    # Face value of the card e.g. 100.00 (meaning $100 or £100)
    # Only set for giftcard trades
    card_value = db.Column(db.Numeric(10, 2), nullable=True)

    # Optional card PIN/code the user types in
    card_code = db.Column(db.String(500), nullable=True)

    # ── Bank transfer fields ────────────────────────────────────────────────
    # FK to bank_categories — nullable, only set for bank trades
    bank_category_id = db.Column(
        db.String(36),
        db.ForeignKey("bank_categories.id"),
        nullable=True
    )

    # FK to the specific account (email/tag/QR) assigned at trade submission.
    # Picked randomly from active accounts at the moment the user submits.
    # Locked for the lifetime of this transaction so the user always
    # sees the same payment details.
    bank_category_account_id = db.Column(
        db.String(36),
        db.ForeignKey("bank_category_accounts.id"),
        nullable=True
    )

    # "email" or "tag" — which transfer method the user chose
    transfer_type = db.Column(db.String(10), nullable=True)

    # The name on the account the user sent from
    # e.g. "John Doe" — used to verify the payment
    sender_name = db.Column(db.String(100), nullable=True)

    # ── Crypto fields ───────────────────────────────────────────────────────
    # FK to admin_crypto_wallets — nullable, only set for crypto trades
    admin_crypto_wallet_id = db.Column(
        db.String(36),
        db.ForeignKey("admin_crypto_wallets.id"),
        nullable=True
    )

    # ── Shared amount fields ────────────────────────────────────────────────
    # USD amount entered by user (bank and crypto trades)
    # For giftcard trades this is null — card_value is used instead
    amount_usd = db.Column(db.Numeric(10, 2), nullable=True)

    # Snapshot of the NGN rate at time of trade.
    # Stored permanently because rates change —
    # we always want to know what rate was applied.
    # For giftcard: NGN per card currency unit
    # For bank/crypto: NGN per USD
    rate_at_time = db.Column(db.Numeric(10, 2), nullable=False)

    # How much NGN the user receives when completed
    # Calculated at submission time and stored as a snapshot
    payout_amount = db.Column(db.Numeric(20, 2), nullable=False)

    # Any notes from the user about this trade
    user_notes = db.Column(db.Text, nullable=True)

    # ── Status ──────────────────────────────────────────────────────────────
    # "pending"   → submitted, awaiting admin review
    # "approved"  → admin confirmed trade is valid
    # "rejected"  → invalid, wrong amount, or already used
    # "completed" → processed, NGN credited to user wallet
    status = db.Column(
        db.String(20),
        nullable=False,
        default="pending",
        index=True
    )

    rejection_reason = db.Column(db.Text, nullable=True)

    # Optional screenshot admin attaches when rejecting a trade
    # Shown to the user in their transaction history so they can see
    # exactly what was wrong with their submission
    rejection_image_url = db.Column(db.String(500), nullable=True)
    rejection_image_public_id = db.Column(db.String(200), nullable=True)

    # Admin private notes — never shown to user
    admin_notes = db.Column(db.Text, nullable=True)

    # ── Coupon ──────────────────────────────────────────────────────────────
    coupon_id = db.Column(
        db.String(36),
        db.ForeignKey("coupons.id"),
        nullable=True
    )

    coupon_bonus = db.Column(
        db.Numeric(20, 2),
        nullable=True,
        default=0.00
    )

    # ── Profit tracking ──────────────────────────────────────────────────────
    # Snapshotted at submission time from (market_rate - user_rate) × quantity.
    # Stored permanently so profit figures survive future rate changes.
    # 0.00 for bank/crypto trades where no margin is set (admin rate = user rate).
    gross_profit_ngn = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # Set on trade completion when process_referral_reward() pays a referrer.
    # Stores the exact NGN paid out for this specific transaction.
    referral_bonus_ngn = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # ── Timestamps ──────────────────────────────────────────────────────────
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

    reviewed_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)

    # ── Relationships ───────────────────────────────────────────────────────
    giftcard_rate = db.relationship(
        "GiftcardRate",
        backref="transactions",
        lazy="joined"
    )

    bank_category = db.relationship(
        "BankCategory",
        backref="transactions",
        lazy="joined"
    )

    bank_account = db.relationship(
        "BankCategoryAccount",
        backref="transactions",
        lazy="joined",
        foreign_keys=[bank_category_account_id]
    )

    crypto_wallet = db.relationship(
        "AdminCryptoWallet",
        backref="transactions",
        lazy="joined"
    )

    images = db.relationship(
        "TransactionImage",
        backref="transaction",
        cascade="all, delete-orphan",
        lazy="joined"
    )

    @property
    def net_profit_ngn(self):
        return float(self.gross_profit_ngn or 0) - float(self.referral_bonus_ngn or 0)

    # ── Serialisation ───────────────────────────────────────────────────────
    def to_dict(self, admin=False):
        data = {
            "id": self.id,
            "order_id": self.order_id,
            "trade_type": self.trade_type,
            "rate_at_time": float(self.rate_at_time),
            "payout_amount": float(self.payout_amount),
            "status": self.status,
            "rejection_reason": self.rejection_reason,
            "rejection_image_url": self.rejection_image_url,
            "coupon_bonus": float(self.coupon_bonus) if self.coupon_bonus else 0,
            "images": [img.to_dict() for img in self.images],
            "created_at": self.created_at.isoformat(),
            "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }

        # Gift card specific fields
        if self.trade_type == "giftcard":
            if self.giftcard_rate:
                rate_dict = self.giftcard_rate.to_dict()
                giftcard_type = self.giftcard_rate.giftcard_type
                rate_dict["giftcard_type"] = {
                    "name": giftcard_type.name,
                    "image_url": giftcard_type.image_url,
                } if giftcard_type else None
                data["giftcard_rate"] = rate_dict
            else:
                data["giftcard_rate"] = None
            data["card_value"] = float(self.card_value) if self.card_value else None
            data["card_code"] = self.card_code if admin else None

        # Bank transfer specific fields
        if self.trade_type == "bank":
            data["bank_category"] = {
                "id": self.bank_category.id,
                "name": self.bank_category.name,
                "country": self.bank_category.country,
                "logo_url": self.bank_category.logo_url,
            } if self.bank_category else None
            # The specific account locked to this trade at submission time.
            # Contains the email/tag/QR the user must send payment to.
            data["bank_account"] = {
                "id": self.bank_account.id,
                "account_name": self.bank_account.account_name,
                "email": self.bank_account.email,
                "tag": self.bank_account.tag,
                "qr_code_url": self.bank_account.qr_code_url,
            } if self.bank_account else None
            data["transfer_type"] = self.transfer_type
            data["sender_name"] = self.sender_name
            data["amount_usd"] = float(self.amount_usd) if self.amount_usd else None

        # Crypto specific fields
        if self.trade_type == "crypto":
            data["crypto_wallet"] = {
                "id": self.crypto_wallet.id,
                "name": self.crypto_wallet.name,
                "symbol": self.crypto_wallet.symbol,
                "network": self.crypto_wallet.network,
                "logo_url": self.crypto_wallet.logo_url,
            } if self.crypto_wallet else None
            data["amount_usd"] = float(self.amount_usd) if self.amount_usd else None

        # Admin-only fields
        if admin:
            data["admin_notes"] = self.admin_notes
            data["user_id"] = self.user_id
            data["gross_profit_ngn"] = float(self.gross_profit_ngn or 0)
            data["referral_bonus_ngn"] = float(self.referral_bonus_ngn or 0)
            data["net_profit_ngn"] = self.net_profit_ngn

        return data

    def __repr__(self):
        return (
            f"<Transaction id={self.id} "
            f"type={self.trade_type} "
            f"status={self.status}>"
        )