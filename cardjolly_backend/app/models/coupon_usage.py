from datetime import datetime
from app.extensions import db


class CouponUsage(db.Model):
    """
    The coupon_usages table.
    One row every time a user uses a coupon.
    Used to enforce single-use-per-user rules.
    """

    __tablename__ = "coupon_usages"

    id = db.Column(db.String(36), primary_key=True)

    coupon_id = db.Column(
        db.String(36),
        db.ForeignKey("coupons.id"),
        nullable=False
    )

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id"),
        nullable=False
    )

    transaction_id = db.Column(
        db.String(36),
        db.ForeignKey("transactions.id"),
        nullable=False
    )

    # How much NGN bonus this usage added to the payout
    discount_applied = db.Column(
        db.Numeric(20, 2),
        nullable=False
    )

    used_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    def __repr__(self):
        return (
            f"<CouponUsage coupon={self.coupon_id} "
            f"user={self.user_id}>"
        )