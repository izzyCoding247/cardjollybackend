import os
from datetime import timedelta
from dotenv import load_dotenv
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=BASE_DIR / ".env", override=True)


class Config:
    """
    Base configuration class.
    All settings that are shared across every environment live here.
    Development and Production classes inherit from this and
    override only what needs to change.
    """

    # No fallback — if not set, Flask refuses to start. Set in .env for dev,
    # environment variables for production.
    SECRET_KEY = os.getenv("SECRET_KEY")

    # Render gives DATABASE_URL starting with postgres:// but
    # SQLAlchemy requires postgresql:// — fix it here
    _db_url = os.getenv("DATABASE_URL", "sqlite:///cardjolly.db")
    if _db_url.startswith("postgres://"):
        _db_url = _db_url.replace("postgres://", "postgresql://", 1)
    SQLALCHEMY_DATABASE_URI = _db_url

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    SQLALCHEMY_ECHO = False

    _is_sqlite = _db_url.startswith("sqlite")
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        **(
            {
                "pool_recycle": 1800,
                "pool_size": 5,
                "max_overflow": 10,
                "pool_timeout": 30,
                "connect_args": {
                    "connect_timeout": 10,
                    "keepalives": 1,
                    "keepalives_idle": 30,
                    "keepalives_interval": 10,
                    "keepalives_count": 5,
                },
            }
            if not _is_sqlite
            else {}
        ),
    }

    # No fallback — flask-jwt-extended raises at startup if None. Must be set.
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")

    JWT_ACCESS_TOKEN_EXPIRES = timedelta(
        minutes=int(os.getenv("JWT_ACCESS_TOKEN_EXPIRES_MINUTES", 15))
    )

    JWT_REFRESH_TOKEN_EXPIRES = timedelta(
        days=int(os.getenv("JWT_REFRESH_TOKEN_EXPIRES_DAYS", 30))
    )

    JWT_TOKEN_LOCATION = ["headers"]

    JWT_HEADER_TYPE = "Bearer"

    # MAIL_SERVER = os.getenv("MAIL_SERVER")
    # MAIL_PORT = int(os.getenv("MAIL_PORT", 587))
    # MAIL_USE_TLS = os.getenv("MAIL_USE_TLS", "True") == "True"
    # MAIL_USE_SSL = os.getenv("MAIL_USE_SSL", "False") == "True"
    # MAIL_USERNAME = os.getenv("MAIL_USERNAME")
    # MAIL_PASSWORD = os.getenv("MAIL_PASSWORD")
    # MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER")

    RESEND_API_KEY = os.getenv("RESEND_API_KEY")
    RESEND_FROM_EMAIL = os.getenv("RESEND_FROM_EMAIL", "CardJolly <noreply@mail.cardjolly.com>")

    CLOUDINARY_CLOUD_NAME = os.getenv("CLOUDINARY_CLOUD_NAME")
    CLOUDINARY_API_KEY = os.getenv("CLOUDINARY_API_KEY")
    CLOUDINARY_API_SECRET = os.getenv("CLOUDINARY_API_SECRET")

    CELERY_BROKER_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    CELERY_RESULT_BACKEND = os.getenv("REDIS_URL", "redis://localhost:6379/0")

    ADMIN_EMAIL = os.getenv("ADMIN_EMAIL")

    FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000")


class DevelopmentConfig(Config):
    """
    Development configuration — your local machine.
    Inherits everything from Config and overrides
    a few things to make development easier.
    """
    DEBUG = True
    SQLALCHEMY_ECHO = True

    # Dev-only fallbacks so the app starts without a .env file.
    # Never acceptable in production — ProductionConfig has no fallback.
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-secret-not-for-production")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-only-jwt-secret-not-for-production")


class ProductionConfig(Config):
    """
    Production configuration — your live server.
    Stricter and more secure settings.
    """

    DEBUG = False

    SQLALCHEMY_ECHO = False

    SESSION_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"


class TestingConfig(Config):
    """
    Testing configuration — used when running pytest.
    Uses a separate in-memory database so tests never
    touch your real development database.
    """

    TESTING = True
    DEBUG = True

    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"

    WTF_CSRF_ENABLED = False

    # MAIL_SUPPRESS_SEND = True

    # Test-only fallbacks — tests run without a .env file
    SECRET_KEY = os.getenv("SECRET_KEY", "test-only-secret-not-for-production")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "test-only-jwt-secret-not-for-production")

config = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
    "default": DevelopmentConfig,
}