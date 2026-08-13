import uuid
from datetime import datetime
from app.extensions import db


class Banner(db.Model):
    """
    Dashboard banner slides managed by admin.
    Any number of banners can be created.
    Only active banners are shown to users.
    display_order controls the carousel sequence (lower = first).
    """

    __tablename__ = "banners"

    id = db.Column(
        db.String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(300), nullable=True, default="")
    action_url = db.Column(db.String(200), nullable=True, default="/")
    gradient = db.Column(
        db.String(200),
        nullable=True,
        default="linear-gradient(135deg, #6366f1 0%, #8b5cf6 100%)"
    )
    image_url = db.Column(db.String(500), nullable=True)

    is_active = db.Column(db.Boolean, nullable=False, default=True)

    # Lower number = shown first in carousel
    display_order = db.Column(db.Integer, nullable=False, default=0)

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
            "title": self.title,
            "description": self.description or "",
            "action_url": self.action_url or "/",
            "gradient": self.gradient or "linear-gradient(135deg, #6366f1 0%, #8b5cf6 100%)",
            "image_url": self.image_url,
            "is_active": self.is_active,
            "display_order": self.display_order,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    def __repr__(self):
        return f"<Banner id={self.id} title={self.title[:30]}>"
