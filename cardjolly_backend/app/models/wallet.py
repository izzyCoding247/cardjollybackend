from datetime import datetime
from app.extensions import db


class Wallet(db.Model):
    """
    The wallets table.
    Every user has exactly one wallet — created automatically
    when their account is created.
    Stores their NGN and BTC balances.
    """

    __tablename__ = "wallets"

    id = db.Column(db.String(36), primary_key=True)

    # Foreign key linking this wallet to its owner.
    # db.ForeignKey("users.id") means this column must match
    # an existing id in the users table.
    # unique=True enforces the one-to-one relationship —
    # no two wallets can belong to the same user.
    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id"),
        unique=True,
        nullable=False
    )

    # --------------------------------------------------
    # BALANCES
    # --------------------------------------------------
    # db.Numeric(precision, scale) is used for money —
    # never use Float for money because floating point
    # arithmetic has rounding errors.
    # precision=20 means up to 20 total digits
    # scale=2 means 2 decimal places for NGN (kobo level)
    ngn_balance = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # BTC needs more decimal places — 8 is the standard
    # (1 satoshi = 0.00000001 BTC)
    btc_balance = db.Column(
        db.Numeric(20, 8),
        nullable=False,
        default=0.00000000
    )

    # Locked balance — NGN that is reserved for a pending
    # withdrawal. The user can see it but cannot spend it.
    # When a withdrawal is approved, this gets deducted.
    # When a withdrawal is rejected, this goes back to ngn_balance.
    locked_ngn_balance = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # Bonus balance — NGN credited from a claimed signup bonus that
    # cannot be withdrawn until the bonus criteria are met (phone
    # verified + trade volume target reached).  Once the criteria are
    # met this is zeroed out and the full ngn_balance becomes withdrawable.
    bonus_ngn_balance = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # Total amount ever earned (for stats display)
    total_earned = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # Total amount ever withdrawn (for stats display)
    total_withdrawn = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    def to_dict(self):
        return {
            "ngn_balance": float(self.ngn_balance),
            "btc_balance": float(self.btc_balance),
            "locked_ngn_balance": float(self.locked_ngn_balance),
            "bonus_ngn_balance": float(self.bonus_ngn_balance),
            "total_earned": float(self.total_earned),
            "total_withdrawn": float(self.total_withdrawn),
            "updated_at": self.updated_at.isoformat(),
        }

    def __repr__(self):
        return f"<Wallet user_id={self.user_id} NGN={self.ngn_balance}>"