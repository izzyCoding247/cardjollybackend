from datetime import datetime
from app.extensions import db


class GiftcardType(db.Model):
    """
    The giftcard_types table.
    Stores card BRANDS only — Apple, Amazon, Steam etc.
    Rates are in GiftcardRate because each brand has
    different rates per country, currency and card type.

    No category grouping — frontend shows a flat list.
    """

    __tablename__ = "giftcard_types"

    id = db.Column(db.String(36), primary_key=True)

    # The brand name shown to users in the sell form dropdown
    # e.g. "Apple", "Amazon", "Steam", "Google Play"
    name = db.Column(
        db.String(100),
        unique=True,
        nullable=False
    )

    # Brand logo stored on Cloudinary
    # Shown next to the brand name in the dropdown
    image_url = db.Column(db.String(500), nullable=True)

    # Hiding a brand hides ALL its rates from users automatically
    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    # Per-brand trading conditions shown to the user before they submit a trade
    trade_terms = db.Column(db.Text, nullable=True)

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

    # One brand → many rates
    rates = db.relationship(
        "GiftcardRate",
        backref="giftcard_type",
        lazy="dynamic",
        cascade="all, delete-orphan"
    )

    def get_active_rates(self):
        return self.rates.filter_by(is_active=True).all()

    def to_dict(self, include_rates=True):
        data = {
            "id": self.id,
            "name": self.name,
            "image_url": self.image_url,
            "is_active": self.is_active,
            "trade_terms": self.trade_terms or "",
            "created_at": (
                self.created_at.isoformat() if self.created_at else None
            ),
        }
        if include_rates:
            data["rates"] = [
                rate.to_dict() for rate in self.get_active_rates()
            ]
        return data

    def __repr__(self):
        return f"<GiftcardType {self.name}>"