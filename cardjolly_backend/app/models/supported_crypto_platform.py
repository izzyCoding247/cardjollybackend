import uuid
from app.extensions import db


class SupportedCryptoPlatform(db.Model):
    __tablename__ = "supported_crypto_platforms"

    id          = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name        = db.Column(db.String(100), nullable=False, unique=True)
    has_pay_id  = db.Column(db.Boolean, nullable=False, default=False, server_default="0")
    is_active   = db.Column(db.Boolean, nullable=False, default=True, server_default="1")
    created_at  = db.Column(db.DateTime, nullable=False, default=db.func.now())

    # Relationship — all bank accounts using this platform
    bank_accounts = db.relationship(
        "BankAccount",
        backref=db.backref("crypto_platform", lazy="joined"),
        lazy="dynamic"
    )
    

    def to_dict(self):
        return {
            "id":         self.id,
            "name":       self.name,
            "has_pay_id": self.has_pay_id,
            "is_active":  self.is_active,
        }

    def __repr__(self):
        return f"<SupportedCryptoPlatform {self.name}>"