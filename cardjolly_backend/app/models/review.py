import uuid
from datetime import datetime
from app.extensions import db


class Review(db.Model):
    """
    Customer reviews shown on the public preview/landing page.
    Managed by admin — each review has a name, rank, avatar, star rating and text.
    display_order controls the sequence; is_active hides a review without deleting it.
    """

    __tablename__ = "reviews"

    id = db.Column(
        db.String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    reviewer_name = db.Column(db.String(100), nullable=False)
    reviewer_rank = db.Column(db.String(100), nullable=True, default="")
    image_url = db.Column(db.String(500), nullable=True)
    image_public_id = db.Column(db.String(200), nullable=True)

    # 1–5 inclusive
    stars = db.Column(db.Integer, nullable=False, default=5)

    review_text = db.Column(db.String(500), nullable=False)

    # Lower number = shown first
    display_order = db.Column(db.Integer, nullable=False, default=0)

    is_active = db.Column(db.Boolean, nullable=False, default=True)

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

    def to_dict(self):
        return {
            "id": self.id,
            "reviewer_name": self.reviewer_name,
            "reviewer_rank": self.reviewer_rank or "",
            "image_url": self.image_url,
            "stars": self.stars,
            "review_text": self.review_text,
            "display_order": self.display_order,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat(),
        }

    def __repr__(self):
        return f"<Review id={self.id} name={self.reviewer_name[:20]}>"
