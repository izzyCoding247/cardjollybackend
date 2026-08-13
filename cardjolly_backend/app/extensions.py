from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_jwt_extended import JWTManager
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_cors import CORS
# from flask_mail import Mail
from celery import Celery

db = SQLAlchemy(session_options={"expire_on_commit": False})

migrate = Migrate()

jwt = JWTManager()
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["5000 per day", "500 per hour", "60 per minute"],
    storage_uri="memory://"
)

cors = CORS()
# mail = Mail()

celery = Celery()

import cloudinary

def configure_cloudinary(app):
    """
    Configures the Cloudinary SDK with credentials from app config.
    Called once inside create_app() after all extensions are initialised.
    """
    cloud_name = app.config.get("CLOUDINARY_CLOUD_NAME")
    api_key = app.config.get("CLOUDINARY_API_KEY")
    api_secret = app.config.get("CLOUDINARY_API_SECRET")

    cloudinary.config(
        cloud_name=cloud_name,
        api_key=api_key,
        api_secret=api_secret,
        secure=True
    )