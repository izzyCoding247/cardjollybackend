import uuid
from datetime import datetime
from app.extensions import db


class BankCategoryAccount(db.Model):
    """
    The bank_category_accounts table.

    One row = one payment account the admin owns under a specific brand.
    A single BankCategory (e.g. "Chime") can have many accounts,
    each with its own email, tag, account name, and QR code.

    The system picks a random active account from the category
    when a user needs to see payment details.

    Example rows for "Chime":
      label=None  | account_name="CardJolly LLC" | email="a@chime.com" | tag="@handle1"
      label="Backup" | account_name="CardJolly Inc" | email="b@chime.com" | tag="@handle2"
    """

    __tablename__ = "bank_category_accounts"

    id = db.Column(
        db.String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    bank_category_id = db.Column(
        db.String(36),
        db.ForeignKey("bank_categories.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    # Optional label to distinguish accounts in the admin panel
    # e.g. "Main", "Backup", "Primary US"
    label = db.Column(db.String(100), nullable=True)

    # Account holder name shown to users on the payment page
    account_name = db.Column(db.String(200), nullable=False)

    # Email address — null if the parent category doesn't supports_email
    email = db.Column(db.String(200), nullable=True)

    # Tag/handle — null if the parent category doesn't supports_tag
    # Stored with its prefix e.g. "$mytag" or "@mytag"
    tag = db.Column(db.String(100), nullable=True)

    # QR code image for this specific account
    qr_code_url = db.Column(db.String(500), nullable=True)

    is_active = db.Column(db.Boolean, nullable=False, default=True)

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    def to_dict(self, admin=False):
        data = {
            "id": self.id,
            "bank_category_id": self.bank_category_id,
            "label": self.label,
            "account_name": self.account_name,
            "qr_code_url": self.qr_code_url,
            "is_active": self.is_active,
        }
        if admin:
            data["email"] = self.email
            data["tag"] = self.tag
            data["created_at"] = (
                self.created_at.isoformat() if self.created_at else None
            )
        return data

    def __repr__(self):
        return (
            f"<BankCategoryAccount "
            f"category={self.bank_category_id} "
            f"label={self.label}>"
        )
