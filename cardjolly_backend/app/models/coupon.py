from datetime import datetime
from app.extensions import db


class Coupon(db.Model):
    """
    The coupons table.
    Admin creates these to give users bonus payouts on trades.
    """

    __tablename__ = "coupons"

    id = db.Column(db.String(36), primary_key=True)

    # Code users type in e.g. "WELCOME500"
    code = db.Column(
        db.String(50),
        unique=True,
        nullable=False,
        index=True
    )

    description = db.Column(db.String(200), nullable=True)

    # "fixed"      → adds fixed NGN e.g. ₦500 bonus on payout
    # "percentage" → adds % of payout e.g. 5% extra
    discount_type = db.Column(db.String(20), nullable=False)

    # The value — ₦500 or 5.00 depending on discount_type
    discount_value = db.Column(
        db.Numeric(10, 2),
        nullable=False
    )

    # Minimum trade payout for coupon to apply
    min_trade_amount = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    # None = unlimited total uses
    max_uses = db.Column(db.Integer, nullable=True)

    current_uses = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    # Can a single user use this more than once?
    single_use_per_user = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    # None = never expires
    expires_at = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    usages = db.relationship(
        "CouponUsage",
        backref="coupon",
        lazy="dynamic"
    )

    transactions = db.relationship(
        "Transaction",
        backref="coupon",
        lazy="dynamic"
    )

    def is_expired(self):
        if self.expires_at is None:
            return False
        return datetime.utcnow() > self.expires_at

    def is_valid(self):
        if not self.is_active:
            return False
        if self.is_expired():
            return False
        if self.max_uses and self.current_uses >= self.max_uses:
            return False
        return True

    def to_dict(self):
        return {
            "id": self.id,
            "code": self.code,
            "description": self.description,
            "discount_type": self.discount_type,
            "discount_value": float(self.discount_value),
            "min_trade_amount": float(self.min_trade_amount),
            "is_active": self.is_active,
            "is_valid": self.is_valid(),
            "expires_at": (
                self.expires_at.isoformat()
                if self.expires_at else None
            ),
        }

    def __repr__(self):
        return f"<Coupon code={self.code} active={self.is_active}>"