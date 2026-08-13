import uuid
from datetime import datetime
from app.extensions import db


class PopupModal(db.Model):
    """
    Admin-managed popup modals shown to users on the dashboard.
    Each popup can target specific pages, audiences, and display frequencies.
    """

    __tablename__ = "popup_modals"

    id = db.Column(
        db.String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    # Internal admin label — never shown to users
    name = db.Column(db.String(100), nullable=False)

    # Content — all optional so admin can do image-only, text-only, or both
    image_url = db.Column(db.String(500), nullable=True)
    title = db.Column(db.String(200), nullable=True)
    body = db.Column(db.String(1000), nullable=True)
    button_label = db.Column(db.String(100), nullable=True)
    button_url = db.Column(db.String(200), nullable=True)

    # Which page(s) this popup appears on
    # Values: "home", "sell", "wallet", "profile", "transactions", "referrals", "all"
    target_page = db.Column(db.String(50), nullable=False, default="home")

    # Which users see this popup
    # Values:
    #   "all"                            — every logged-in user
    #   "phone_unverified_bonus_unclaimed" — phone not verified AND bonus not paid
    #   "phone_unverified"               — phone not verified
    #   "new_users"                      — registered within 7 days
    audience = db.Column(db.String(50), nullable=False, default="all")

    # How often it shows
    # Values:
    #   "every_visit"      — shows every time the page loads
    #   "once_per_session" — shows once per browser session (sessionStorage)
    #   "once_ever"        — shows once, tracked server-side in user_popup_seen
    frequency = db.Column(db.String(20), nullable=False, default="every_visit")

    is_active = db.Column(db.Boolean, nullable=False, default=True)

    # Lower number = shown first when multiple popups queue up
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

    # Relationship — records of which users have dismissed this popup
    seen_by = db.relationship(
        "UserPopupSeen",
        backref="popup",
        lazy="dynamic",
        cascade="all, delete-orphan"
    )

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "image_url": self.image_url,
            "title": self.title or "",
            "body": self.body or "",
            "button_label": self.button_label or "",
            "button_url": self.button_url or "/",
            "target_page": self.target_page,
            "audience": self.audience,
            "frequency": self.frequency,
            "is_active": self.is_active,
            "display_order": self.display_order,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    def __repr__(self):
        return f"<PopupModal id={self.id} name={self.name[:30]}>"
