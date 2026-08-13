import os
import time as _time
from datetime import datetime
from app.extensions import db

_REDIS_VALIDITY_KEY = b"cardjolly:ps_valid:v1"
_SETTINGS_CACHE_TTL = 60  # seconds

# Per-worker in-process cache — used when Redis is available (fast path)
# and as sole cache when Redis is unavailable (fallback path).
_settings_cache = None
_settings_cached_at = 0.0

# Lazily-initialised Redis client — one per worker process, never recreated.
_redis_client = None


def _get_redis():
    """Returns a Redis client (lazy singleton per worker), or None if unavailable."""
    global _redis_client
    if _redis_client is not None:
        return _redis_client
    try:
        import redis as _redis_lib
        url = os.getenv("REDIS_URL")
        if not url:
            return None
        _redis_client = _redis_lib.from_url(
            url, socket_connect_timeout=1, socket_timeout=1
        )
        return _redis_client
    except Exception:
        return None


class PlatformSettings(db.Model):
    """
    The platform_settings table.
    Always exactly one row.
    Admin controls every reward, rate, threshold and
    percentage on the platform from here.
    Nothing is hardcoded anywhere else.

    To read settings anywhere in the app:
        settings = PlatformSettings.get_settings()
        margin = float(settings.default_margin_percentage)
    """

    __tablename__ = "platform_settings"

    # Always id=1 — only one row ever exists
    id = db.Column(db.Integer, primary_key=True)

    # --------------------------------------------------
    # GIFT CARD MARGIN
    # user_rate = market_rate × (1 - margin/100)
    # --------------------------------------------------
    default_margin_percentage = db.Column(
        db.Numeric(5, 2),
        nullable=False,
        default=10.00
    )

    # ADDED — Phase 5.1
    # Option 2 rate calculation support.
    # Target NGN profit the platform wants per $1 USD equivalent.
    # Used when admin wants consistent profit across currencies.
    #
    # How it works (AUD example):
    #   vendor_rate   = ₦640/AUD
    #   fx_rate       = 0.65 (1 AUD = 0.65 USD)
    #   usd_eq_rate   = 640 ÷ 0.65 = ₦984 per USD equiv
    #   user_usd_rate = 984 - 150   = ₦834 per USD equiv
    #   user_aud_rate = 834 × 0.65  = ₦542/AUD
    #
    # Set to 0 to disable this feature and fall back to
    # pure percentage margin (default_margin_percentage).
    # Admin can change this at any time from settings panel.
    target_profit_per_usd = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=0.00        # 0 = disabled, use margin% instead
    )

    # --------------------------------------------------
    # CRYPTO BUYING MARGIN
    # Applied when user sells crypto to you
    # Separate from gift card margin
    # --------------------------------------------------
    default_crypto_margin_percentage = db.Column(
        db.Numeric(5, 2),
        nullable=False,
        default=5.00
    )

    # --------------------------------------------------
    # CRYPTO WITHDRAWAL SETTINGS
    # Applied when user withdraws NGN balance as crypto
    # Makes crypto withdrawal deliberately expensive
    # --------------------------------------------------

    # Default extra percentage on top of withdrawal base rate
    # admin can override per crypto in CryptoRate model
    # final_rate = base_rate × (1 + markup/100)
    crypto_withdrawal_markup_percentage = db.Column(
        db.Numeric(5, 2),
        nullable=False,
        default=15.00
    )

    # Default gas fee in USD shown as separate subtotal
    # Subtracted from dollar amount AFTER rate conversion
    # Admin can override per crypto in CryptoRate model
    crypto_withdrawal_gas_fee_usd = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=1.50
    )

    # --------------------------------------------------
    # BANK TRANSFER SETTINGS
    # ADDED — Phase 5.1
    # --------------------------------------------------

    # Minutes before a pending bank transfer transaction expires.
    # Celery beat task checks every minute and marks expired ones.
    # Admin can increase this if users complain about timing out.
    # Default: 30 minutes (shown as countdown timer on frontend).
    bank_transfer_expiry_minutes = db.Column(
        db.Integer,
        nullable=False,
        default=30
    )

    # --------------------------------------------------
    # TIER UPGRADE THRESHOLDS
    # Lifetime total_traded_ngn required to reach each tier
    # --------------------------------------------------
    silver_upgrade_threshold = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=1000000.00          # ₦1,000,000
    )

    gold_upgrade_threshold = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=10000000.00         # ₦10,000,000
    )

    diamond_upgrade_threshold = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=100000000.00        # ₦100,000,000
    )

    platinum_upgrade_threshold = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=1000000000.00       # ₦1,000,000,000
    )

    # --------------------------------------------------
    # MONTHLY MAINTENANCE THRESHOLDS
    # Minimum qualifying NGN traded per month to keep tier
    # Miss once = warning
    # Miss twice in a row = drop one tier
    # Only trades ≥ min_qualifying_trade_amount count
    # --------------------------------------------------
    silver_maintenance_threshold = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=200000.00           # ₦200,000/month
    )

    gold_maintenance_threshold = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=1000000.00          # ₦1,000,000/month
    )

    diamond_maintenance_threshold = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=5000000.00          # ₦5,000,000/month
    )

    platinum_maintenance_threshold = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=20000000.00         # ₦20,000,000/month
    )

    # --------------------------------------------------
    # MONTHLY BONUS THRESHOLDS
    # Must exceed this (not just meet maintenance) to earn bonus
    # Hitting maintenance = keep rank (no bonus)
    # Exceeding bonus threshold = keep rank + earn bonus
    # --------------------------------------------------
    silver_bonus_threshold = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=400000.00           # ₦400,000/month
    )

    gold_bonus_threshold = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=2000000.00          # ₦2,000,000/month
    )

    diamond_bonus_threshold = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=10000000.00         # ₦10,000,000/month
    )

    platinum_bonus_threshold = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=50000000.00         # ₦50,000,000/month
    )

    # --------------------------------------------------
    # MONTHLY BONUS AMOUNTS
    # NGN credited if they exceed their bonus threshold
    # --------------------------------------------------
    silver_monthly_bonus_amount = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=1500.00             # ₦1,500
    )

    gold_monthly_bonus_amount = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=5000.00             # ₦5,000
    )

    diamond_monthly_bonus_amount = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=25000.00            # ₦25,000
    )

    platinum_monthly_bonus_amount = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=80000.00            # ₦80,000
    )

    # --------------------------------------------------
    # CASHBACK PERCENTAGES
    # Applied on every completed trade ≥ min_qualifying_trade_amount
    # Bronze = no cashback
    # Stored as actual percentage e.g. 0.30 means 0.30%
    # --------------------------------------------------
    silver_cashback_percentage = db.Column(
        db.Numeric(5, 2),
        nullable=False,
        default=0.30                # 0.30%
    )

    gold_cashback_percentage = db.Column(
        db.Numeric(5, 2),
        nullable=False,
        default=0.70                # 0.70%
    )

    diamond_cashback_percentage = db.Column(
        db.Numeric(5, 2),
        nullable=False,
        default=1.20                # 1.20%
    )

    platinum_cashback_percentage = db.Column(
        db.Numeric(5, 2),
        nullable=False,
        default=2.00                # 2.00%
    )

    # --------------------------------------------------
    # QUALIFYING TRADE AMOUNT
    # A trade payout must be >= this (in NGN) to qualify for:
    #   - Cashback
    #   - Referral rewards
    #   - Monthly maintenance counting
    #   - Phone bonus
    # All trades still count toward lifetime total_traded_ngn.
    #
    # IMPORTANT: This is the NGN settlement amount threshold.
    # Admin sets this to whatever value protects their margin.
    # Example: ₦50,000 means only trades that pay out ₦50,000+
    # will trigger any bonuses.
    # --------------------------------------------------
    min_qualifying_trade_amount = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=50000.00            # ₦50,000 — admin configurable
    )

    # ADDED — Phase 5.1
    # USD equivalent threshold for bonus qualification.
    # Used alongside fx_rate_to_usd on GiftcardRate to check
    # if a trade qualifies regardless of currency.
    #
    # How it works:
    #   AUD $100 card × fx_rate 0.65 = $65 USD equivalent
    #   If min_qualifying_trade_usd = 50, this trade qualifies.
    #   If min_qualifying_trade_usd = 100, it does NOT qualify.
    #
    # Set to 0 to disable USD equivalent check and rely solely
    # on min_qualifying_trade_amount (NGN) for all trade types.
    # Admin can configure either or both thresholds.
    min_qualifying_trade_usd = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=0.00                # 0 = disabled, use NGN threshold only
    )

    # --------------------------------------------------
    # REFERRAL REWARDS
    # Same for all tiers — tier does not affect referral reward
    # --------------------------------------------------

    # Fixed NGN paid when referred user completes
    # their FIRST qualifying trade (≥ min_qualifying_trade_amount)
    referral_first_trade_bonus = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=500.00              # ₦500 fixed
    )

    # Percentage of payout paid for every qualifying trade
    # AFTER the first one — forever
    # Stored as actual percentage e.g. 0.20 means 0.20%
    referral_subsequent_trade_percentage = db.Column(
        db.Numeric(5, 2),
        nullable=False,
        default=0.20                # 0.20%
    )

    # --------------------------------------------------
    # WITHDRAWAL LIMITS
    # --------------------------------------------------
    min_withdrawal_amount = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=1000.00             # Bronze default ₦1,000
    )

    silver_min_withdrawal_amount = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=500.00              # ₦500
    )

    gold_min_withdrawal_amount = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=200.00              # ₦200
    )

    # Diamond and Platinum — no minimum
    diamond_min_withdrawal_amount = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=0.00
    )

    max_withdrawal_amount = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=500000.00           # ₦500,000 max per request
    )

    # --------------------------------------------------
    # PHONE BONUS
    # --------------------------------------------------
    phone_bonus_amount = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=3000.00             # ₦3,000
    )

    # Minimum trade payout to qualify for phone bonus
    phone_bonus_min_trade_amount = db.Column(
        db.Numeric(20, 2),
        nullable=False,
        default=27000.00            # ₦27,000
    )

    # How many days from signup the user has to claim the bonus.
    # Snapshotted as expires_at on PhoneBonus at registration.
    # 0 = bonus never expires.
    bonus_expiry_days = db.Column(
        db.Integer,
        nullable=False,
        default=30
    )

    # --------------------------------------------------
    # SITE SETTINGS — branding, SEO, support, social, legal
    # --------------------------------------------------
    site_name = db.Column(db.String(100), nullable=True, default="CardJolly")
    tagline = db.Column(db.String(200), nullable=True, default="Nigeria's fastest gift card trading platform")
    logo_url = db.Column(db.String(500), nullable=True)
    logo_public_id = db.Column(db.String(200), nullable=True)
    favicon_url = db.Column(db.String(500), nullable=True)
    favicon_public_id = db.Column(db.String(200), nullable=True)
    primary_color = db.Column(db.String(20), nullable=True, default="#6366f1")

    # SEO
    meta_title = db.Column(db.String(200), nullable=True)
    meta_description = db.Column(db.String(500), nullable=True)
    meta_keywords = db.Column(db.String(500), nullable=True)
    og_image_url = db.Column(db.String(500), nullable=True)
    og_image_public_id = db.Column(db.String(200), nullable=True)

    # Support & Contact
    support_email = db.Column(db.String(200), nullable=True)
    support_whatsapp = db.Column(db.String(50), nullable=True)
    support_phone = db.Column(db.String(50), nullable=True)
    support_hours = db.Column(db.String(200), nullable=True)

    # Social media links
    social_twitter = db.Column(db.String(300), nullable=True)
    social_instagram = db.Column(db.String(300), nullable=True)
    social_facebook = db.Column(db.String(300), nullable=True)
    social_telegram = db.Column(db.String(300), nullable=True)
    social_youtube = db.Column(db.String(300), nullable=True)

    # Legal content — stored as text, rendered as HTML on public pages
    terms_content = db.Column(db.Text, nullable=True)
    privacy_content = db.Column(db.Text, nullable=True)
    about_content = db.Column(db.Text, nullable=True)

    # Announcement banner — shown on dashboard when set, dismissed per user
    announcement_text = db.Column(db.String(500), nullable=True)
    announcement_active = db.Column(db.Boolean, nullable=False, default=False)

    # Maintenance mode — blocks all users except admins
    maintenance_mode = db.Column(db.Boolean, nullable=False, default=False)
    maintenance_message = db.Column(db.String(500), nullable=True)

    # --------------------------------------------------
    # BONUS BANNER SLIDES
    # Three configurable slides shown on the user dashboard.
    # Each slide has: title, description, action URL,
    # gradient color (hex), and optional background image URL.
    # --------------------------------------------------

    # Slide 1 — defaults to phone bonus promo
    banner1_active = db.Column(db.Boolean, nullable=False, default=True)
    banner1_title = db.Column(db.String(100), nullable=True, default="Earn ₦3,000 bonus!")
    banner1_description = db.Column(db.String(300), nullable=True, default="Verify your phone number and complete your first trade to claim your welcome bonus.")
    banner1_action_url = db.Column(db.String(200), nullable=True, default="/profile")
    banner1_gradient = db.Column(db.String(100), nullable=True, default="linear-gradient(135deg, #059669 0%, #0d9488 100%)")
    banner1_image_url = db.Column(db.String(500), nullable=True)

    # Slide 2 — defaults to sell gift cards promo
    banner2_active = db.Column(db.Boolean, nullable=False, default=True)
    banner2_title = db.Column(db.String(100), nullable=True, default="Sell gift cards instantly")
    banner2_description = db.Column(db.String(300), nullable=True, default="Best rates guaranteed. Amazon, iTunes, Steam, Google Play and more.")
    banner2_action_url = db.Column(db.String(200), nullable=True, default="/sell")
    banner2_gradient = db.Column(db.String(100), nullable=True, default="linear-gradient(135deg, #4f46e5 0%, #7c3aed 100%)")
    banner2_image_url = db.Column(db.String(500), nullable=True)

    # Slide 3 — defaults to referral promo
    banner3_active = db.Column(db.Boolean, nullable=False, default=True)
    banner3_title = db.Column(db.String(100), nullable=True, default="Invite friends, earn more")
    banner3_description = db.Column(db.String(300), nullable=True, default="Share your referral code and earn a bonus every time a friend completes their first trade.")
    banner3_action_url = db.Column(db.String(200), nullable=True, default="/referrals")
    banner3_gradient = db.Column(db.String(100), nullable=True, default="linear-gradient(135deg, #0891b2 0%, #0e7490 100%)")
    banner3_image_url = db.Column(db.String(500), nullable=True)

    # --------------------------------------------------
    # PREVIEW PAGE IMAGES
    # How It Works step icons (hero bg images are in hero_bg_images table)
    # --------------------------------------------------
    hiw_step1_image_url = db.Column(db.String(500), nullable=True)
    hiw_step1_image_public_id = db.Column(db.String(200), nullable=True)
    hiw_step2_image_url = db.Column(db.String(500), nullable=True)
    hiw_step2_image_public_id = db.Column(db.String(200), nullable=True)
    hiw_step3_image_url = db.Column(db.String(500), nullable=True)
    hiw_step3_image_public_id = db.Column(db.String(200), nullable=True)

    # --------------------------------------------------
    # BONUS COUNTDOWN DISPLAY
    # Controls whether a per-user countdown timer is shown after signup.
    # The duration is driven by bonus_expiry_days above.
    # --------------------------------------------------
    bonus_countdown_visible = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    # --------------------------------------------------
    # PLATFORM KILL SWITCHES
    # --------------------------------------------------
    trading_enabled = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    registration_enabled = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    admin_email_notifications = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    # --------------------------------------------------
    # HELPER METHODS
    # --------------------------------------------------

    @classmethod
    def get_settings(cls):
        """
        Returns the single settings row using a two-level cache strategy:

        When Redis is reachable:
          - A Redis key acts as a shared validity flag across all Gunicorn workers.
          - Each worker also holds the settings object in its own memory.
          - On a read: if the Redis key is present AND the worker has a local copy,
            return the local copy instantly (zero DB queries, zero Redis payload).
          - When any worker calls invalidate_cache(), it deletes the Redis key.
            Every other worker detects the missing key on its next read and
            re-fetches from the DB, then re-sets the Redis key and its local copy.

        When Redis is unreachable (dev, Redis down):
          - Falls back to a per-worker time-based cache with a 60-second TTL.
          - Behaviour is identical to the original implementation.
        """
        global _settings_cache, _settings_cached_at

        r = _get_redis()
        redis_ok = False

        if r is not None:
            try:
                valid = r.get(_REDIS_VALIDITY_KEY)
                redis_ok = True
                if valid and _settings_cache is not None:
                    return _settings_cache
                # Key was deleted (invalidated by another worker) or
                # this worker has no local copy yet — fall through to DB.
            except Exception:
                pass  # Redis error — fall back to time-based memory cache.

        if not redis_ok:
            now = _time.monotonic()
            if _settings_cache is not None and (now - _settings_cached_at) <= _SETTINGS_CACHE_TTL:
                return _settings_cache

        settings = cls.query.first()
        if settings is None:
            settings = cls()
            db.session.add(settings)
            db.session.commit()
        db.session.expunge(settings)

        _settings_cache = settings
        _settings_cached_at = _time.monotonic()

        if redis_ok:
            try:
                r.setex(_REDIS_VALIDITY_KEY, _SETTINGS_CACHE_TTL, b"1")
            except Exception:
                pass

        return settings

    @classmethod
    def invalidate_cache(cls):
        """
        Clears this worker's local copy and removes the shared Redis validity key
        so every other worker also refetches on its next request.
        """
        global _settings_cache, _settings_cached_at
        _settings_cache = None
        _settings_cached_at = 0.0

        r = _get_redis()
        if r is not None:
            try:
                r.delete(_REDIS_VALIDITY_KEY)
            except Exception:
                pass

    # ADDED — Phase 5.1
    def trade_qualifies_for_bonus(self, settlement_ngn, usd_equivalent=None):
        """
        Returns True if a trade triggers bonuses (phone, referral, cashback).

        Two independent checks — a trade passes if it clears
        EITHER threshold that is enabled (non-zero):

        1. NGN settlement check:
           settlement_ngn >= min_qualifying_trade_amount (if > 0)

        2. USD equivalent check:
           usd_equivalent >= min_qualifying_trade_usd (if > 0)

        If both thresholds are set, BOTH must pass.
        If only one is set (non-zero), only that one is checked.
        If neither is set, all trades qualify.

        Usage in trade approval:
            settings = PlatformSettings.get_settings()
            qualifies = settings.trade_qualifies_for_bonus(
                settlement_ngn=57600,
                usd_equivalent=65.0   # None for bank/crypto trades
            )
        """
        ngn_threshold = float(self.min_qualifying_trade_amount)
        usd_threshold = float(self.min_qualifying_trade_usd)

        # Check NGN threshold if it is set
        if ngn_threshold > 0:
            if float(settlement_ngn) < ngn_threshold:
                return False

        # Check USD equivalent threshold if it is set
        # and a usd_equivalent was provided
        if usd_threshold > 0 and usd_equivalent is not None:
            if float(usd_equivalent) < usd_threshold:
                return False

        return True

    def get_cashback_percentage(self, tier):
        """
        Returns the cashback % for a given tier.
        Bronze always returns 0.
        """
        mapping = {
            "Bronze":   0,
            "Silver":   float(self.silver_cashback_percentage),
            "Gold":     float(self.gold_cashback_percentage),
            "Diamond":  float(self.diamond_cashback_percentage),
            "Platinum": float(self.platinum_cashback_percentage),
        }
        return mapping.get(tier, 0)

    def get_maintenance_threshold(self, tier):
        """
        Returns the monthly maintenance threshold for a tier.
        Bronze returns 0 — no maintenance required.
        """
        mapping = {
            "Bronze":   0,
            "Silver":   float(self.silver_maintenance_threshold),
            "Gold":     float(self.gold_maintenance_threshold),
            "Diamond":  float(self.diamond_maintenance_threshold),
            "Platinum": float(self.platinum_maintenance_threshold),
        }
        return mapping.get(tier, 0)

    def get_bonus_threshold(self, tier):
        """
        Returns the monthly amount needed to earn the bonus.
        Must exceed maintenance threshold to reach this.
        """
        mapping = {
            "Bronze":   0,
            "Silver":   float(self.silver_bonus_threshold),
            "Gold":     float(self.gold_bonus_threshold),
            "Diamond":  float(self.diamond_bonus_threshold),
            "Platinum": float(self.platinum_bonus_threshold),
        }
        return mapping.get(tier, 0)

    def get_monthly_bonus_amount(self, tier):
        """
        Returns the NGN bonus paid when bonus threshold is exceeded.
        """
        mapping = {
            "Bronze":   0,
            "Silver":   float(self.silver_monthly_bonus_amount),
            "Gold":     float(self.gold_monthly_bonus_amount),
            "Diamond":  float(self.diamond_monthly_bonus_amount),
            "Platinum": float(self.platinum_monthly_bonus_amount),
        }
        return mapping.get(tier, 0)

    def get_upgrade_threshold(self, tier):
        """
        Returns the lifetime NGN volume needed to reach a tier.
        """
        mapping = {
            "Silver":   float(self.silver_upgrade_threshold),
            "Gold":     float(self.gold_upgrade_threshold),
            "Diamond":  float(self.diamond_upgrade_threshold),
            "Platinum": float(self.platinum_upgrade_threshold),
        }
        return mapping.get(tier, 0)

    def get_min_withdrawal(self, tier):
        """
        Returns the minimum withdrawal amount for a given tier.
        """
        mapping = {
            "Bronze":   float(self.min_withdrawal_amount),
            "Silver":   float(self.silver_min_withdrawal_amount),
            "Gold":     float(self.gold_min_withdrawal_amount),
            "Diamond":  float(self.diamond_min_withdrawal_amount),
            "Platinum": float(self.diamond_min_withdrawal_amount),
        }
        return mapping.get(tier, float(self.min_withdrawal_amount))

    def to_dict(self):
        return {
            "gift_card_margin_percentage": float(
                self.default_margin_percentage
            ),
            # ADDED — Phase 5.1
            "target_profit_per_usd": float(self.target_profit_per_usd),
            "crypto": {
                "buying_margin_percentage": float(
                    self.default_crypto_margin_percentage
                ),
                "withdrawal_markup_percentage": float(
                    self.crypto_withdrawal_markup_percentage
                ),
                "withdrawal_gas_fee_usd": float(
                    self.crypto_withdrawal_gas_fee_usd
                ),
            },
            # ADDED — Phase 5.1
            "bank_transfer": {
                "expiry_minutes": self.bank_transfer_expiry_minutes,
            },
            "tier_upgrade_thresholds": {
                "Silver":   float(self.silver_upgrade_threshold),
                "Gold":     float(self.gold_upgrade_threshold),
                "Diamond":  float(self.diamond_upgrade_threshold),
                "Platinum": float(self.platinum_upgrade_threshold),
            },
            "monthly_maintenance_thresholds": {
                "Silver":   float(self.silver_maintenance_threshold),
                "Gold":     float(self.gold_maintenance_threshold),
                "Diamond":  float(self.diamond_maintenance_threshold),
                "Platinum": float(self.platinum_maintenance_threshold),
            },
            "monthly_bonus_thresholds": {
                "Silver":   float(self.silver_bonus_threshold),
                "Gold":     float(self.gold_bonus_threshold),
                "Diamond":  float(self.diamond_bonus_threshold),
                "Platinum": float(self.platinum_bonus_threshold),
            },
            "monthly_bonus_amounts": {
                "Silver":   float(self.silver_monthly_bonus_amount),
                "Gold":     float(self.gold_monthly_bonus_amount),
                "Diamond":  float(self.diamond_monthly_bonus_amount),
                "Platinum": float(self.platinum_monthly_bonus_amount),
            },
            "cashback_percentages": {
                "Bronze":   0,
                "Silver":   float(self.silver_cashback_percentage),
                "Gold":     float(self.gold_cashback_percentage),
                "Diamond":  float(self.diamond_cashback_percentage),
                "Platinum": float(self.platinum_cashback_percentage),
            },
            "min_qualifying_trade_amount": float(
                self.min_qualifying_trade_amount
            ),
            # ADDED — Phase 5.1
            "min_qualifying_trade_usd": float(
                self.min_qualifying_trade_usd
            ),
            "referral": {
                "first_trade_bonus": float(self.referral_first_trade_bonus),
                "subsequent_trade_percentage": float(
                    self.referral_subsequent_trade_percentage
                ),
            },
            "withdrawal_limits": {
                "Bronze":   float(self.min_withdrawal_amount),
                "Silver":   float(self.silver_min_withdrawal_amount),
                "Gold":     float(self.gold_min_withdrawal_amount),
                "Diamond":  float(self.diamond_min_withdrawal_amount),
                "Platinum": float(self.diamond_min_withdrawal_amount),
                "max":      float(self.max_withdrawal_amount),
            },
            "phone_bonus": {
                "amount": float(self.phone_bonus_amount),
                "trade_volume_target": float(self.phone_bonus_min_trade_amount),
                "expiry_days": int(self.bonus_expiry_days),
                "countdown_visible": self.bonus_countdown_visible,
            },
            "trading_enabled": self.trading_enabled,
            "banners": [
                {
                    "id": 1,
                    "active": self.banner1_active,
                    "title": self.banner1_title or "",
                    "description": self.banner1_description or "",
                    "action_url": self.banner1_action_url or "/profile",
                    "gradient": self.banner1_gradient or "linear-gradient(135deg, #059669 0%, #0d9488 100%)",
                    "image_url": self.banner1_image_url,
                },
                {
                    "id": 2,
                    "active": self.banner2_active,
                    "title": self.banner2_title or "",
                    "description": self.banner2_description or "",
                    "action_url": self.banner2_action_url or "/sell",
                    "gradient": self.banner2_gradient or "linear-gradient(135deg, #4f46e5 0%, #7c3aed 100%)",
                    "image_url": self.banner2_image_url,
                },
                {
                    "id": 3,
                    "active": self.banner3_active,
                    "title": self.banner3_title or "",
                    "description": self.banner3_description or "",
                    "action_url": self.banner3_action_url or "/referrals",
                    "gradient": self.banner3_gradient or "linear-gradient(135deg, #0891b2 0%, #0e7490 100%)",
                    "image_url": self.banner3_image_url,
                },
            ],
            "registration_enabled": self.registration_enabled,
            "admin_email_notifications": self.admin_email_notifications,
            # Site settings
            "site_name": self.site_name or "CardJolly",
            "tagline": self.tagline or "",
            "logo_url": self.logo_url,
            "favicon_url": self.favicon_url,
            "primary_color": self.primary_color or "#6366f1",
            "meta_title": self.meta_title or "",
            "meta_description": self.meta_description or "",
            "meta_keywords": self.meta_keywords or "",
            "og_image_url": self.og_image_url,
            "support_email": self.support_email or "",
            "support_whatsapp": self.support_whatsapp or "",
            "support_phone": self.support_phone or "",
            "support_hours": self.support_hours or "",
            "social_twitter": self.social_twitter or "",
            "social_instagram": self.social_instagram or "",
            "social_facebook": self.social_facebook or "",
            "social_telegram": self.social_telegram or "",
            "social_youtube": self.social_youtube or "",
            "terms_content": self.terms_content or "",
            "privacy_content": self.privacy_content or "",
            "about_content": self.about_content or "",
            "announcement_text": self.announcement_text or "",
            "announcement_active": self.announcement_active,
            "maintenance_mode": self.maintenance_mode,
            "maintenance_message": self.maintenance_message or "",
        }

    def __repr__(self):
        return (
            f"<PlatformSettings "
            f"margin={self.default_margin_percentage}%>"
        )