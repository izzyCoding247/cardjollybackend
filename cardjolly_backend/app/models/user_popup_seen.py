import uuid
from datetime import datetime
from app.extensions import db


class UserPopupSeen(db.Model):
    """
    Tracks which users have permanently dismissed a popup modal.
    Used only for frequency="once_ever" — prevents the popup
    from ever appearing again for that specific user.
    """

    __tablename__ = "user_popup_seen"

    id = db.Column(
        db.String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    user_id = db.Column(
        db.String(36),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False
    )

    popup_id = db.Column(
        db.String(36),
        db.ForeignKey("popup_modals.id", ondelete="CASCADE"),
        nullable=False
    )

    seen_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    __table_args__ = (
        db.UniqueConstraint("user_id", "popup_id", name="uq_user_popup_seen"),
    )

    def __repr__(self):
        return f"<UserPopupSeen user={self.user_id} popup={self.popup_id}>"
