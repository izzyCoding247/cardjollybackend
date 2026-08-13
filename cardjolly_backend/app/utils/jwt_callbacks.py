from flask import g
from flask_jwt_extended import JWTManager
from app.models.user import User
from app.models.token_blocklist import TokenBlocklist


def register_jwt_callbacks(jwt: JWTManager):
    """
    Registers all JWT event callbacks on the JWTManager instance.
    Call this inside create_app() after jwt.init_app(app).

    The blocklist loader runs on EVERY protected request before the
    route handler. It returns True to reject the token with 401.

    Two layers of invalidation:

    1. Per-token JTI blocklist (single-device logout)
       When a user logs out from one device, the access and refresh
       token JTIs are written to token_blocklist. Any subsequent
       request carrying a blocklisted JTI is rejected immediately,
       even if the token has not expired yet.

    2. token_version (all-device logout)
       Every JWT contains a copy of user.token_version at issue time.
       Incrementing token_version in the DB (on password change/reset
       or logout-all-devices) invalidates ALL existing tokens across
       every device at once.
    """

    @jwt.token_in_blocklist_loader
    def check_token_blocklist(jwt_header, jwt_payload):
        user_id = jwt_payload.get("sub")
        token_version = jwt_payload.get("token_version")
        jti = jwt_payload.get("jti")

        # Block malformed tokens missing required claims
        if user_id is None or token_version is None:
            return True

        # Check per-token JTI blocklist first — fast PK lookup.
        # This covers single-device logout without touching the user row.
        if jti and TokenBlocklist.query.filter_by(jti=jti).first():
            return True

        user = User.query.get(user_id)

        # Block tokens for users that no longer exist
        if not user:
            return True

        # Store on g so get_current_user() can reuse this object
        # without issuing a second identical DB query in the same request.
        g._jwt_user = user

        # Block tokens that were issued before a password change or
        # all-device logout (token_version mismatch)
        return user.token_version != token_version
