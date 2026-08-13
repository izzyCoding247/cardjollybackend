import uuid
from app.extensions import db


class BankAccount(db.Model):
    __tablename__ = "bank_accounts"

    id           = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id      = db.Column(db.String(36), db.ForeignKey("users.id"), nullable=False)
    account_type = db.Column(db.String(10), nullable=False)  # "bank" or "crypto"

    # --- Bank account fields (filled when account_type = "bank") ---
    bank_id        = db.Column(db.String(36), db.ForeignKey("supported_banks.id"), nullable=True)
    account_number = db.Column(db.String(10),  nullable=True)
    account_name   = db.Column(db.String(100), nullable=True)

    # --- Crypto fields (filled when account_type = "crypto") ---
    crypto_platform_id = db.Column(db.String(36), db.ForeignKey("supported_crypto_platforms.id"), nullable=True)
    payment_id         = db.Column(db.String(100), nullable=True)  # Binance Pay ID, Bybit UID etc
    wallet_address     = db.Column(db.String(200), nullable=True)  # full wallet address for non-Pay-ID platforms
    network            = db.Column(db.String(20),  nullable=True)  # BTC, TRC20, ERC20 — only for wallet address

    # --- Shared fields ---
    label        = db.Column(db.String(100), nullable=True)
    is_default   = db.Column(db.Boolean, nullable=False, default=False, server_default="0")

    # --- Name verification ---
    # name_verified: True if account_name loosely matches user's profile name
    # is_approved:   True once admin has reviewed and approved a flagged account
    # If name_verified is True, is_approved is automatically True
    # If name_verified is False, account sits pending until admin approves it
    name_verified = db.Column(db.Boolean, nullable=False, default=False, server_default="0")
    is_approved   = db.Column(db.Boolean, nullable=False, default=False, server_default="0")

    created_at = db.Column(db.DateTime, nullable=False, default=db.func.now())

    def to_dict(self):
        data = {
            "id":           self.id,
            "account_type": self.account_type,
            "label":        self.label,
            "is_default":   self.is_default,
            "name_verified": self.name_verified,
            "is_approved":  self.is_approved,
            "created_at":   self.created_at.isoformat(),
        }

        if self.account_type == "bank":
            data.update({
                "bank":           self.supported_bank.to_dict() if self.supported_bank else None,
                "account_number": self.account_number,
                "account_name":   self.account_name,
            })

        if self.account_type == "crypto":
            data.update({
                "platform":      self.crypto_platform.to_dict() if self.crypto_platform else None,
                "payment_id":    self.payment_id,
                "wallet_address": self.wallet_address,
                "network":       self.network,
            })

        return data

    def __repr__(self):
        return f"<BankAccount {self.account_type} user={self.user_id}>"