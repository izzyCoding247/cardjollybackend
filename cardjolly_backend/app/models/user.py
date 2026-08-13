import uuid
from datetime import datetime
from app.extensions import db


def generate_uuid():
    """
    Generates a random unique string ID.
    We use UUIDs instead of simple 1,2,3 integers because:
    - They are unpredictable so nobody can guess other users IDs
    - They work safely across multiple servers
    - Safe to expose in URLs
    Example output: "a3f8c2d1-4e5b-6789-abcd-ef0123456789"
    """
    return str(uuid.uuid4())


def generate_referral_code():
    """
    Generates a short 8 character uppercase referral code.
    Example output: "A3F8C2D1"
    """
    return str(uuid.uuid4()).replace("-", "")[:8].upper()


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(
        db.String(36),
        primary_key=True,
        default=generate_uuid
    )

    # -------------------------------------------------------
    # REGISTRATION FIELDS
    # These are the only fields collected at signup.
    # Everything else is filled in from the profile page.
    # -------------------------------------------------------

    username = db.Column(
        db.String(50),
        unique=True,
        nullable=False,  # Required at registration
        index=True
    )

    email = db.Column(
        db.String(120),
        unique=True,
        nullable=False,
        index=True
    )

    # Holds the new address during an email-change OTP flow.
    # Cleared to None once the new email is verified and applied.
    pending_email = db.Column(db.String(120), nullable=True)

    # We never store the real password, only the bcrypt hash
    password_hash = db.Column(db.String(255), nullable=False)

    # -------------------------------------------------------
    # PROFILE PAGE FIELDS
    # These are all nullable because they are filled in
    # after registration from the profile edit page.
    # -------------------------------------------------------

    # Added from profile page
    first_name = db.Column(db.String(50), nullable=True)
    last_name = db.Column(db.String(50), nullable=True)

    # Added from profile page — triggers phone bonus eligibility
    # when verified
    phone = db.Column(db.String(20), unique=True, nullable=True)

    # Set from profile page via Cloudinary upload
    avatar_url = db.Column(db.String(500), nullable=True)

    # -------------------------------------------------------
    # ROLE
    # -------------------------------------------------------
    # "user"      — regular trader, default for all signups
    # "admin"     — full platform access, set manually in DB
    # "sub_admin" — limited admin, can approve trades but
    #               cannot change rates or platform settings
    role = db.Column(
        db.String(20),
        nullable=False,
        default="user"
    )

    # -------------------------------------------------------
    # STATUS FLAGS
    # -------------------------------------------------------

    # Must verify email via OTP before they can log in
    is_email_verified = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    # Set to True after phone OTP verification
    # Required for the phone bonus to be eligible
    is_phone_verified = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    # Banned users cannot log in or submit trades
    is_banned = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    # Soft disable — keeps the account but blocks all activity
    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    # -------------------------------------------------------
    # REFERRAL
    # -------------------------------------------------------
    # Auto generated on signup — user shares this to invite friends
    # Links look like: yourplatform.com/register?ref=A3F8C2D1
    referral_code = db.Column(
        db.String(20),
        unique=True,
        nullable=False,
        default=generate_referral_code
    )

    # Tracks whether user has used their one-time referral code change.
    # False = they can still customize it.
    # True  = they already changed it once, locked forever.
    referral_code_customized = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default="0"
    )
    
    # ----------------------------------------------------------------
    # ADDED: token_version for session invalidation
    # Every active JWT token carries a copy of this number inside it.
    # When we increment this column, ALL existing tokens across ALL
    # devices become invalid instantly because they carry the old number.
    # This is how we kill all sessions on password change/reset.
    # ----------------------------------------------------------------
    token_version = db.Column(
        db.Integer,
        nullable=False,
        default=0,
        server_default='0'
    )

    # -------------------------------------------------------
    # TOS CONSENT AUDIT TRAIL
    # Recorded once at registration. Updated if the user
    # re-accepts after a terms version bump.
    # tos_ip_address supports both IPv4 (15 chars) and IPv6 (45 chars).
    # -------------------------------------------------------
    tos_accepted_at = db.Column(db.DateTime,    nullable=True)
    tos_version     = db.Column(db.String(20),  nullable=True)
    tos_ip_address  = db.Column(db.String(45),  nullable=True)

    # -------------------------------------------------------
    # TIMESTAMPS
    # -------------------------------------------------------
    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow
    )

    # onupdate means this automatically refreshes
    # every time anything on this row changes
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    # -------------------------------------------------------
    # RELATIONSHIPS
    # -------------------------------------------------------
    # These do not create extra columns.
    # They let you do things like user.wallet or
    # user.transactions to navigate between tables.

    # uselist=False means one-to-one relationship
    # cascade means deleting the user deletes their wallet too
    wallet = db.relationship(
        "Wallet",
        backref="user",
        uselist=False,
        cascade="all, delete-orphan"
    )

    ranking = db.relationship(
        "Ranking",
        backref="user",
        uselist=False,
        cascade="all, delete-orphan"
    )

    phone_bonus = db.relationship(
        "PhoneBonus",
        backref="user",
        uselist=False,
        cascade="all, delete-orphan"
    )

    # lazy="dynamic" means the list is not loaded from DB
    # until you actually access it — good for long lists
    bank_accounts = db.relationship(
        "BankAccount",
        backref="user",
        lazy="dynamic",
        cascade="all, delete-orphan"
    )

    transactions = db.relationship(
        "Transaction",
        backref="user",
        lazy="dynamic",
        cascade="all, delete-orphan"
    )

    withdrawals = db.relationship(
        "Withdrawal",
        backref="user",
        lazy="dynamic",
        cascade="all, delete-orphan"
    )

    notifications = db.relationship(
        "Notification",
        backref="user",
        lazy="dynamic",
        cascade="all, delete-orphan"
    )

    # People this user has invited
    referrals_made = db.relationship(
        "Referral",
        foreign_keys="Referral.referrer_id",
        backref="referrer",
        lazy="dynamic"
    )

    # The referral that brought this user in
    referral_received = db.relationship(
        "Referral",
        foreign_keys="Referral.referred_id",
        backref="referred",
        uselist=False
    )

    coupon_usages = db.relationship(
        "CouponUsage",
        backref="user",
        lazy="dynamic"
    )

    admin_logs = db.relationship(
        "AdminLog",
        backref="admin",
        lazy="dynamic"
    )

    # -------------------------------------------------------
    # HELPER METHODS
    # -------------------------------------------------------

    def get_full_name(self):
        """
        Returns full name if both parts are set.
        Falls back to username if name not filled in yet.
        """
        if self.first_name and self.last_name:
            return f"{self.first_name} {self.last_name}"
        return self.username

    def is_admin(self):
        """Returns True if user has any admin privileges."""
        return self.role in ["admin", "sub_admin"]

    def to_dict(self):
        """
        Safe user data for API responses.
        password_hash is intentionally excluded — never send it.
        """
        return {
            "id": self.id,
            "username": self.username,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "full_name": self.get_full_name(),
            "email": self.email,
            "phone": self.phone,
            "avatar_url": self.avatar_url,
            "role": self.role,
            "is_email_verified": self.is_email_verified,
            "is_phone_verified": self.is_phone_verified,
            "is_active": self.is_active,
            "is_banned": self.is_banned,
            "referral_code": self.referral_code,
            "pending_email": self.pending_email,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

    def __repr__(self):
        return f"<User {self.username} | {self.email}>"