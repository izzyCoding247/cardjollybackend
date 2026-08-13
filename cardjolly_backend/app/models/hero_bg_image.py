import uuid
from datetime import datetime
from app.extensions import db


class HeroBgImage(db.Model):
    """
    Hero background images shown on the public preview/landing page.
    Any number of images can be added; the preview page cycles through
    them automatically. display_order controls the cycle sequence.
    """

    __tablename__ = "hero_bg_images"

    id = db.Column(
        db.String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    image_url = db.Column(db.String(500), nullable=False)
    public_id = db.Column(db.String(200), nullable=True)

    # Lower number = shown first in the cycle
    display_order = db.Column(db.Integer, nullable=False, default=0)

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    def to_dict(self):
        return {
            "id": self.id,
            "image_url": self.image_url,
            "display_order": self.display_order,
        }

    def __repr__(self):
        return f"<HeroBgImage id={self.id}>"
