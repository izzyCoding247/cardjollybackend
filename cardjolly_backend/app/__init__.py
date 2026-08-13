from flask import Flask, request, jsonify
# from .extensions import db, migrate, jwt, limiter, cors, mail, celery
from .extensions import db, migrate, jwt, limiter, cors, celery
from .config import config
from app.utils.jwt_callbacks import register_jwt_callbacks


def create_app(config_name="default"):
    """
    The application factory function.

    This function creates and configures a Flask app instance.
    It takes a config_name argument so we can create different
    versions of the app:
        create_app("development")  — for local dev
        create_app("production")   — for live server
        create_app("testing")      — for running tests

    Nothing outside this function should create a Flask app.
    Everything goes through here.
    """

    app = Flask(__name__)

    app.config.from_object(config[config_name])

    db.init_app(app)

    migrate.init_app(app, db)

    # mail.init_app(app)

    from app import models

    jwt.init_app(app)

    register_jwt_callbacks(jwt)

    limiter.init_app(app)

    @limiter.request_filter
    def exempt_options():
        return request.method == "OPTIONS"

    @limiter.request_filter
    def exempt_admin_routes():
        # Admin routes are already protected by JWT + admin-role checks.
        # Exempting them from rate limiting prevents the dashboard's
        # parallel polling requests (tab counts, trade list, notifications)
        # from tripping the limiter.
        return request.path.startswith("/api/v1/admin/")

    cors.init_app(app, resources={
        r"/api/*": {
            "origins": [
                "http://localhost:3000",
                "https://cardjolly-giftcard-platform.vercel.app",
                "https://www.cardjolly.com",
                "https://cardjolly.com",
            ],
            "supports_credentials": True
        }
    })

    celery.conf.update(
        broker_url=app.config["CELERY_BROKER_URL"],
        result_backend=app.config["CELERY_RESULT_BACKEND"],
        task_always_eager=app.config.get("TESTING", False)
    )
    class ContextTask(celery.Task):
        def __call__(self, *args, **kwargs):
            with app.app_context():
                return self.run(*args, **kwargs)

    celery.Task = ContextTask

    from app.extensions import configure_cloudinary
    configure_cloudinary(app)

    register_blueprints(app)

    register_error_handlers(app)

    return app


def register_blueprints(app):
    """
    Import and register all API blueprints.

    Each blueprint is a group of related routes defined
    in its own file. Registering them here with a url_prefix
    means every route in auth.py automatically starts with
    /api/v1/auth/, every route in trade.py starts with
    /api/v1/trades/, and so on.

    We import inside this function (not at the top of the file)
    to avoid circular imports — models import db from extensions,
    extensions is imported here, so if routes were imported at
    the top it could create an import loop.
    """
    from .api.v1.auth import auth_bp
    from .api.v1.user import user_bp
    from .api.v1.wallet import wallet_bp
    from .api.v1.bank import bank_bp
    from .api.v1.trade import trade_bp
    from .api.v1.withdrawal import withdrawal_bp
    from .api.v1.notification import notification_bp
    from .api.v1.referral import referral_bp
    from .api.v1.ranking import ranking_bp
    from .api.v1.coupon import coupon_bp
    from .api.v1.admin.dashboard import admin_dashboard_bp
    from .api.v1.admin.users import admin_users_bp
    from .api.v1.admin.trades import admin_trades_bp
    from .api.v1.admin.withdrawals import admin_withdrawals_bp
    from .api.v1.admin.rates import admin_rates_bp
    from .api.v1.admin.coupons import admin_coupons_bp
    from .api.v1.admin.notifications import admin_notifications_bp
    from .api.v1.admin.settings import admin_settings_bp
    from .api.v1.admin.banks import admin_banks_bp
    from .api.v1.admin.crypto_platforms import admin_crypto_platforms_bp
    from app.api.v1.admin.flagged_accounts import flagged_accounts_bp
    # ADDED — Phase 5.2: gift card types and rates management
    from app.api.v1.admin.giftcard_types import giftcard_types_bp
    # ADDED — Phase 5.3: bank transfer categories and rates management
    from app.api.v1.admin.bank_categories import bank_categories_bp
    # ADDED — Phase 5.4: admin crypto wallets and rates management
    from app.api.v1.admin.crypto_wallets import crypto_wallets_bp

    # User-facing routes
    app.register_blueprint(auth_bp,         url_prefix="/api/v1/auth")
    app.register_blueprint(user_bp,         url_prefix="/api/v1/user")
    app.register_blueprint(wallet_bp,       url_prefix="/api/v1/wallet")
    app.register_blueprint(bank_bp,         url_prefix="/api/v1/bank")
    app.register_blueprint(trade_bp,        url_prefix="/api/v1/trade")
    app.register_blueprint(withdrawal_bp,   url_prefix="/api/v1/withdrawals")
    app.register_blueprint(notification_bp, url_prefix="/api/v1/notifications")
    app.register_blueprint(referral_bp,     url_prefix="/api/v1/referrals")
    app.register_blueprint(ranking_bp,      url_prefix="/api/v1/ranking")
    app.register_blueprint(coupon_bp,       url_prefix="/api/v1/coupons")
    app.register_blueprint(flagged_accounts_bp, url_prefix="/api/v1/admin")

    # Admin routes
    app.register_blueprint(admin_dashboard_bp,        url_prefix="/api/v1/admin/dashboard")
    app.register_blueprint(admin_users_bp,            url_prefix="/api/v1/admin/users")
    app.register_blueprint(admin_trades_bp,           url_prefix="/api/v1/admin/trades")
    app.register_blueprint(admin_withdrawals_bp,      url_prefix="/api/v1/admin/withdrawals")
    app.register_blueprint(admin_rates_bp,            url_prefix="/api/v1/admin/rates")
    app.register_blueprint(admin_coupons_bp,          url_prefix="/api/v1/admin/coupons")
    app.register_blueprint(admin_notifications_bp,    url_prefix="/api/v1/admin/notifications")
    app.register_blueprint(admin_settings_bp,         url_prefix="/api/v1/admin/settings")
    app.register_blueprint(admin_banks_bp,            url_prefix="/api/v1/admin/banks")
    app.register_blueprint(admin_crypto_platforms_bp, url_prefix="/api/v1/admin/crypto-platforms")
    # ADDED — Phase 5.2: blueprint already has url_prefix="/api/v1/admin"
    # set inside the file itself, so no url_prefix needed here
    app.register_blueprint(giftcard_types_bp)
    # ADDED — Phase 5.3: same pattern as giftcard_types_bp
    app.register_blueprint(bank_categories_bp)
    # ADDED — Phase 5.4: same pattern as giftcard_types_bp and bank_categories_bp
    app.register_blueprint(crypto_wallets_bp)
    # ADDED — Phase 11.2: site settings and FAQ management
    from app.api.v1.admin.site_settings import site_settings_bp
    from app.api.v1.admin.faq import admin_faq_bp
    from app.api.v1.public import public_bp
    from app.api.v1.admin.banners import admin_banners_bp
    app.register_blueprint(site_settings_bp)
    app.register_blueprint(admin_faq_bp, url_prefix="/api/v1/admin/faq")
    app.register_blueprint(public_bp, url_prefix="/api/v1/public")
    app.register_blueprint(admin_banners_bp)

    # ADDED — Popup modal system
    from app.api.v1.admin.popups import admin_popups_bp
    from app.api.v1.user_popups import user_popups_bp
    app.register_blueprint(admin_popups_bp)
    app.register_blueprint(user_popups_bp, url_prefix="/api/v1")

    # ADDED — Customer reviews (admin CRUD + public read)
    from app.api.v1.admin.reviews import admin_reviews_bp
    app.register_blueprint(admin_reviews_bp)

    # ADDED — Admin audit log viewer
    from app.api.v1.admin.logs import admin_logs_bp
    app.register_blueprint(admin_logs_bp, url_prefix="/api/v1/admin/logs")

    # ADDED — Phase 8: CLI commands (backfill-rankings etc.)
    from app.commands import commands_bp
    app.register_blueprint(commands_bp)

    # SSE stream — token exchange + event stream
    from app.api.v1.stream import stream_bp
    app.register_blueprint(stream_bp, url_prefix="/api/v1/stream")


def register_error_handlers(app):
    """
    Global error handlers.

    Instead of Flask returning an ugly HTML error page when
    something goes wrong, these handlers intercept every
    common error and return clean JSON in our standard format.
    This means the frontend always gets JSON, never HTML.
    """
    @app.errorhandler(400)
    def bad_request(e):
        return jsonify({
            "status": "error",
            "message": "Bad request",
            "errors": str(e)
        }), 400

    @app.errorhandler(401)
    def unauthorized(e):
        return jsonify({
            "status": "error",
            "message": "Unauthorized. Please log in."
        }), 401

    @app.errorhandler(403)
    def forbidden(e):
        return jsonify({
            "status": "error",
            "message": "Forbidden. You do not have permission."
        }), 403

    @app.errorhandler(404)
    def not_found(e):
        return jsonify({
            "status": "error",
            "message": "Resource not found."
        }), 404

    @app.errorhandler(429)
    def too_many_requests(e):
        return jsonify({
            "status": "error",
            "message": "Too many requests. Please slow down."
        }), 429

    @app.errorhandler(500)
    def internal_error(e):
        db.session.rollback()
        return jsonify({
            "status": "error",
            "message": "An internal server error occurred."
        }), 500