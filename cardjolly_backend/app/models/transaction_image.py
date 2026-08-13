from datetime import datetime
from app.extensions import db


class TransactionImage(db.Model):
    """
    The transaction_images table.
    Card images or crypto payment screenshots attached to a trade.
    Stored as Cloudinary URLs.
    Multiple images allowed per trade.
    """

    __tablename__ = "transaction_images"

    id = db.Column(db.String(36), primary_key=True)

    transaction_id = db.Column(
        db.String(36),
        db.ForeignKey("transactions.id"),
        nullable=False,
        index=True
    )

    # Full Cloudinary CDN URL
    image_url = db.Column(db.String(500), nullable=False)

    # Cloudinary public_id — needed to delete image later
    cloudinary_public_id = db.Column(db.String(200), nullable=True)

    uploaded_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    def to_dict(self):
        return {
            "id": self.id,
            "image_url": self.image_url,
            "uploaded_at": self.uploaded_at.isoformat(),
        }

    def __repr__(self):
        return (
            f"<TransactionImage "
            f"transaction_id={self.transaction_id}>"
        )