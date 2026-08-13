import uuid
from app.extensions import db


class SupportedBank(db.Model):
    __tablename__ = "supported_banks"

    id         = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name       = db.Column(db.String(100), nullable=False, unique=True)
    code       = db.Column(db.String(10), nullable=True)
    is_active  = db.Column(db.Boolean, nullable=False, default=True, server_default="1")
    created_at = db.Column(db.DateTime, nullable=False, default=db.func.now())

    # Relationship — all bank accounts using this bank
    # lazy="dynamic" on bank_accounts so .count() works in admin delete endpoint.
    # lazy="joined" on the backref so when a BankAccount is loaded from the DB,
    # its supported_bank is loaded in the same query — required for to_dict().
    bank_accounts = db.relationship(
        "BankAccount",
        backref=db.backref("supported_bank", lazy="joined"),
        lazy="dynamic"
    )

    def to_dict(self):
        return {
            "id":        self.id,
            "name":      self.name,
            "code":      self.code,
            "is_active": self.is_active,
        }

    def __repr__(self):
        return f"<SupportedBank {self.name}>"