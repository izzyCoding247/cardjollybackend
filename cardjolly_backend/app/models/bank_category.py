import uuid
from datetime import datetime
from app.extensions import db


class BankCategory(db.Model):
    """
    The bank_categories table.

    One row = one payment brand the admin supports (Chime, PayPal, CashApp…).
    Each brand can have multiple accounts (see BankCategoryAccount).
    The logo and transfer-type flags live here; actual account credentials
    (email, tag, account_name, QR code) live in bank_category_accounts.

    Example rows:
      Chime   | US | supports_tag=True  supports_email=True
      PayPal  | US | supports_tag=False supports_email=True
      CashApp | US | supports_tag=True  supports_email=False
    """

    __tablename__ = "bank_categories"

    id = db.Column(
        db.String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    # Display name shown to user in the dropdown
    name = db.Column(db.String(100), nullable=False, unique=True)

    # Country this destination is valid for — free text
    country = db.Column(db.String(100), nullable=False)

    # Whether this brand supports email transfers
    supports_email = db.Column(db.Boolean, nullable=False, default=False)

    # Whether this brand supports tag/handle transfers
    supports_tag = db.Column(db.Boolean, nullable=False, default=False)

    # Optional brand logo shown in the dropdown
    logo_url = db.Column(db.String(500), nullable=True)

    # Inactive categories are hidden from users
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

    # One brand → many accounts
    accounts = db.relationship(
        "BankCategoryAccount",
        backref="bank_category",
        lazy="dynamic",
        cascade="all, delete-orphan"
    )

    # One brand → many rates (email rate ≠ tag rate)
    rates = db.relationship(
        "BankCategoryRate",
        backref="bank_category",
        lazy="dynamic",
        cascade="all, delete-orphan"
    )

    def get_active_accounts(self):
        return self.accounts.filter_by(is_active=True).all()

    def get_active_rates(self):
        return self.rates.filter_by(is_active=True).all()

    def pick_account(self, transfer_type=None):
        """
        Returns a random active account for this category.
        Optionally filtered by whether the account has the
        relevant credential for the given transfer_type
        ("email" or "tag").
        """
        import random
        accounts = self.get_active_accounts()
        if transfer_type == "email":
            accounts = [a for a in accounts if a.email]
        elif transfer_type == "tag":
            accounts = [a for a in accounts if a.tag]
        if not accounts:
            return None
        return random.choice(accounts)

    def to_dict(self, include_rates=False, include_accounts=False, admin=False):
        data = {
            "id": self.id,
            "name": self.name,
            "country": self.country,
            "supports_email": self.supports_email,
            "supports_tag": self.supports_tag,
            "logo_url": self.logo_url,
            "is_active": self.is_active,
        }

        if admin:
            data["created_at"] = (
                self.created_at.isoformat() if self.created_at else None
            )

        if include_accounts:
            data["accounts"] = [
                acct.to_dict(admin=admin)
                for acct in self.accounts.order_by("created_at").all()
            ]

        if include_rates:
            data["rates"] = [
                rate.to_dict(admin=admin)
                for rate in self.get_active_rates()
            ]

        return data

    def __repr__(self):
        return f"<BankCategory {self.name} ({self.country})>"
