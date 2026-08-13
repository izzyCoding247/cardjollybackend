import uuid
from datetime import datetime
from app.extensions import db


class FAQItem(db.Model):
    """
    Frequently asked questions shown on the public /faq page.
    Admin manages these from /admin/faq.
    Display order controls the sort on the public page.
    """

    __tablename__ = "faq_items"

    id = db.Column(
        db.String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    question = db.Column(db.String(500), nullable=False)
    answer = db.Column(db.Text, nullable=False)

    # Lower number = shown first on the page
    display_order = db.Column(db.Integer, nullable=False, default=0)

    # Inactive items are hidden from the public page but kept in DB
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

    def to_dict(self, admin=False):
        data = {
            "id": self.id,
            "question": self.question,
            "answer": self.answer,
            "display_order": self.display_order,
            "is_active": self.is_active,
        }
        if admin:
            data["created_at"] = self.created_at.isoformat()
            data["updated_at"] = self.updated_at.isoformat()
        return data

    def __repr__(self):
        return f"<FAQItem id={self.id} question={self.question[:40]}>"