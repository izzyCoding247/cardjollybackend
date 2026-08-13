from flask import g
from flask_jwt_extended import get_jwt_identity
from app.models import User
from app.utils.responses import unauthorized_response, forbidden_response


def get_current_user():
    """
    Returns the currently authenticated user object.

    Call this inside any @jwt_required() protected route to
    get the full User object from the database.

    Returns (user, error_response) — exactly one of them is None.

    Pattern for every protected route:
        @auth_bp.route("/some-route")
        @jwt_required()
        def some_route():
            user, err = get_current_user()
            if err:
                return err
            # user is now a clean User object, safe to use

    Why we re-check is_banned and is_active here:
        A JWT token is valid for 15 minutes. A user could be
        banned by admin 5 minutes after logging in. Their token
        is still cryptographically valid but they should not
        be allowed through. Re-checking on every request catches
        this and blocks them immediately.

    Why we return (user, err) instead of raising an exception:
        Flask route functions return responses — they don't raise
        HTTP exceptions in our pattern. Returning the error response
        directly keeps all route code consistent and readable.
    """
    from app.utils.responses import error_response

    user_id = get_jwt_identity()

    # Reuse the user already fetched by the blocklist callback earlier
    # in this same request — avoids a second identical DB round-trip.
    user = getattr(g, "_jwt_user", None)
    if user is None or user.id != user_id:
        user = User.query.get(user_id)

    if not user:
        return None, error_response(
            "Account not found.",
            status_code=401
        )

    if user.is_banned:
        return None, error_response(
            "Your account has been suspended. Please contact support.",
            status_code=403
        )

    if not user.is_active:
        return None, error_response(
            "Your account is inactive. Please contact support.",
            status_code=403
        )

    return user, None

def get_current_admin():
    """
    Same as get_current_user() but also checks the user
    has role = "admin". Used on every admin-only route.

    Returns (user, None) on success.
    Returns (None, error_response) if not authenticated or not admin.
    """
    user, err = get_current_user()
    if err:
        return None, err

    if user.role not in ("admin", "sub_admin"):
        return None, forbidden_response()

    return user, None