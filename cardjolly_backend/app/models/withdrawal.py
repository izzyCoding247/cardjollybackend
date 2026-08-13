from datetime import datetime
from app.extensions import db


class Withdrawal(db.Model):
    """
    The withdrawals table.
    Completely separate from trades/transactions.
    Handles cashing out NGN balance — either to bank or as crypto.

    withdrawal_type:
      "bank"   → NGN sent to saved bank account (encouraged)
      "crypto" → NGN converted to crypto and sent (expensive on purpose)

    Crypto withdrawal fee breakdown stored as snapshot:
      - withdrawal_base_rate         (rate before markup)
      - markup_percentage_at_time    (admin-set markup %)
      - crypto_rate_at_time          (final rate after markup)
      - gas_fee_usd_at_time          (gas fee in USD at submission)
      - crypto_amount_to_send        (exact crypto to send, locked in)
    All snapshotted at request time so changing rates later
    does not affect already-submitted withdrawal requests.
    """

    __tablename__ = "withdrawals"

    id = db.Column(db.String(36), primary_key=True)

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    # "bank" or "crypto"
    withdrawal_type = db.Column(
        db.String(10),
        nullable=False,
        default="bank"
    )

    # NGN amount being withdrawn
    amount = db.Column(db.Numeric(20, 2), nullable=False)

    # --------------------------------------------------
    # BANK WITHDRAWAL FIELDS
    # --------------------------------------------------
    bank_account_id = db.Column(
        db.String(36),
        db.ForeignKey("bank_accounts.id"),
        nullable=True
    )

    # --------------------------------------------------
    # CRYPTO WITHDRAWAL FIELDS
    # --------------------------------------------------

    # Which crypto they want to receive
    crypto_rate_id = db.Column(
        db.String(36),
        db.ForeignKey("crypto_rates.id"),
        nullable=True
    )

    # Wallet address user enters at withdrawal time
    destination_wallet_address = db.Column(
        db.String(200),
        nullable=True
    )

    # Snapshotted at request time
    withdrawal_base_rate_at_time = db.Column(
        db.Numeric(20, 2),
        nullable=True
    )

    markup_percentage_at_time = db.Column(
        db.Numeric(5, 2),
        nullable=True
    )

    # Final effective rate after markup applied
    crypto_rate_at_time = db.Column(
        db.Numeric(20, 2),
        nullable=True
    )

    # Gas fee in USD snapshotted at submission
    gas_fee_usd_at_time = db.Column(
        db.Numeric(10, 2),
        nullable=True
    )

    # Exact crypto amount to send — locked at request time
    crypto_amount_to_send = db.Column(
        db.Numeric(20, 8),
        nullable=True
    )

    # Crypto symbol stored separately in case rate is deleted
    crypto_symbol_at_time = db.Column(
        db.String(20),
        nullable=True
    )

    # --------------------------------------------------
    # STATUS
    # --------------------------------------------------
    # pending   → waiting for admin
    # approved  → admin confirmed payment sent
    # rejected  → admin rejected with reason
    # completed → payment confirmed
    status = db.Column(
        db.String(20),
        nullable=False,
        default="pending",
        index=True
    )

    rejection_reason = db.Column(db.Text, nullable=True)
    admin_notes = db.Column(db.Text, nullable=True)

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

    completed_at = db.Column(db.DateTime, nullable=True)

    # Relationships
    bank_account = db.relationship("BankAccount", backref="withdrawals")
    crypto_rate = db.relationship("CryptoRate", backref="withdrawals")

    def is_bank(self):
        return self.withdrawal_type == "bank"

    def is_crypto(self):
        return self.withdrawal_type == "crypto"

    def to_dict(self):
        base = {
            "id": self.id,
            "withdrawal_type": self.withdrawal_type,
            "amount": float(self.amount),
            "status": self.status,
            "rejection_reason": self.rejection_reason,
            "created_at": self.created_at.isoformat(),
            "completed_at": (
                self.completed_at.isoformat()
                if self.completed_at else None
            ),
        }

        if self.is_bank():
            base["bank_account"] = (
                self.bank_account.to_dict()
                if self.bank_account else None
            )

        if self.is_crypto():
            base.update({
                "crypto_symbol": self.crypto_symbol_at_time,
                "destination_wallet": self.destination_wallet_address,
                "breakdown": {
                    "base_rate_ngn_per_usd": (
                        float(self.withdrawal_base_rate_at_time)
                        if self.withdrawal_base_rate_at_time else None
                    ),
                    "markup_percentage": (
                        float(self.markup_percentage_at_time)
                        if self.markup_percentage_at_time else None
                    ),
                    "final_rate_ngn_per_usd": (
                        float(self.crypto_rate_at_time)
                        if self.crypto_rate_at_time else None
                    ),
                    "gas_fee_usd": (
                        float(self.gas_fee_usd_at_time)
                        if self.gas_fee_usd_at_time else None
                    ),
                    "crypto_amount_to_send": (
                        float(self.crypto_amount_to_send)
                        if self.crypto_amount_to_send else None
                    ),
                }
            })

        return base

    def __repr__(self):
        return (
            f"<Withdrawal id={self.id} "
            f"type={self.withdrawal_type} "
            f"amount={self.amount} "
            f"status={self.status}>"
        )