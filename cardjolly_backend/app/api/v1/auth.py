import uuid
from datetime import datetime
from flask import Blueprint, request
from flask_jwt_extended import (
    jwt_required,
    get_jwt_identity,
    create_access_token,
    decode_token,
    get_jwt,
)
from app.extensions import db, limiter
from app.models import User
from app.models.token_blocklist import TokenBlocklist
from app.services.auth_service import register_user, login_user, change_password
from app.services.otp_service import (
    send_email_verification_otp,
    send_password_reset_otp,
    verify_otp,
)
from app.utils.email_helpers import send_password_reset_success_email
from app.utils.validators import validate_registration_data, validate_password
from app.utils.responses import (
    success_response,
    error_response,
    validation_error_response,
    server_error_response,
)

auth_bp = Blueprint("auth", __name__)

# Bump this string whenever you publish a new version of your Terms or Privacy Policy.
# Any user whose tos_version doesn't match will be prompted to re-accept on next login.
CURRENT_TOS_VERSION = "v1.0"


# ------------------------------------------------------------------
# POST /api/v1/auth/register
# ------------------------------------------------------------------
@auth_bp.route("/register", methods=["POST"])
def register():
    """
    Register a new user account.

    Expected JSON body:
      {
        "username":         "john_doe",
        "email":            "john@example.com",
        "password":         "secret123",
        "confirm_password": "secret123",
        "agreed":           true,
        "referral_code":    "ABC12345"   <-- optional
      }

    What happens:
      1. Validate all fields including TOS acceptance (agreed field)
      2. Create user with consent record in one atomic commit
         (auto-creates wallet, ranking, phone_bonus via after_insert event)
      3. Send email verification OTP
      4. Return 201 with user_id and email

    Consent is atomic: if user creation fails, no consent record is written.
    If consent data cannot be stored, the account is not created.
    User cannot log in until they verify their email.
    """
    data = request.get_json(silent=True)

    if not data:
        return error_response("Request body must be valid JSON")

    # Step 1 — validate all fields including TOS acceptance.
    # agreed is now checked inside validate_registration_data so all
    # field errors including the checkbox are returned in one response.
    is_valid, errors = validate_registration_data(data)
    if not is_valid:
        return validation_error_response(errors)

    username = data["username"].strip()
    email = data["email"].strip().lower()
    password = data["password"]
    referral_code_used = (data.get("referral_code") or "").strip().upper() or None

    # Step 2 — extract consent metadata before creating the user so it
    # is committed atomically in the same transaction as the user row.
    # X-Forwarded-For carries the real client IP when behind a proxy (Render).
    raw_ip = request.headers.get("X-Forwarded-For") or request.remote_addr or ""
    client_ip = raw_ip.split(",")[0].strip()[:45] or None

    # Step 3 — register user; consent fields committed in the same transaction.
    try:
        user, error = register_user(
            username, email, password, referral_code_used,
            tos_accepted_at=datetime.utcnow(),
            tos_version=CURRENT_TOS_VERSION,
            tos_ip_address=client_ip,
        )
    except Exception:
        db.session.rollback()
        return server_error_response()

    if error == "username_taken":
        return validation_error_response({
            "username": "This username is already taken"
        })

    if error == "email_taken":
        return validation_error_response({
            "email": "An account with this email already exists"
        })

    # Step 4 — send verification OTP.
    # Email failure must never undo a successful registration.
    try:
        send_email_verification_otp(user)
    except Exception:
        pass

    # Step 5 — respond.
    # Return user_id so the frontend knows which user to pass to verify-email.
    return success_response(
        "Account created successfully. "
        "Please check your email for a verification code.",
        {
            "user_id": user.id,
            "email": user.email
        },
        201
    )

# ------------------------------------------------------------------
# POST /api/v1/auth/accept-tos
# ------------------------------------------------------------------
@auth_bp.route("/accept-tos", methods=["POST"])
@jwt_required()
def accept_tos():
    """
    Re-accept the Terms of Service after a version bump.

    Called by the frontend gate modal when login_user() returns
    tos_update_required: true. The user cannot reach the dashboard
    until this endpoint returns 200.

    No request body needed — identity comes from the JWT token.

    What happens:
      1. Load the current user
      2. Update tos_accepted_at, tos_version, tos_ip_address
      3. Write a UserEvent record for the acceptance
      4. Return success
    """
    from app.utils.auth_helpers import get_current_user
    from app.models.user_event import UserEvent

    user, err = get_current_user()
    if err:
        return err

    raw_ip = request.headers.get("X-Forwarded-For") or request.remote_addr or ""
    client_ip = raw_ip.split(",")[0].strip()[:45] or None

    try:
        user.tos_accepted_at = datetime.utcnow()
        user.tos_version     = CURRENT_TOS_VERSION
        user.tos_ip_address  = client_ip

        db.session.add(UserEvent(
            id=str(uuid.uuid4()),
            user_id=user.id,
            event_type="tos_accepted",
            ip_address=client_ip,
        ))

        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    return success_response("Terms of Service accepted.")


# ------------------------------------------------------------------
# POST /api/v1/auth/verify-email
# ------------------------------------------------------------------
@auth_bp.route("/verify-email", methods=["POST"])
@limiter.limit("5 per 10 minutes")
def verify_email():
    """
    Verify a user's email address using the OTP sent after registration.

    Expected JSON body:
      {
        "user_id": "the-uuid-returned-from-register",
        "code":    "483920"
      }

    What happens:
      1. Find the user by user_id
      2. Check they haven't already verified
      3. Verify the OTP code
      4. Mark is_email_verified = True
      5. Return success

    After this the user can log in (Phase 2.3).
    """
    data = request.get_json(silent=True)

    if not data:
        return error_response("Request body must be valid JSON")

    user_id = (data.get("user_id") or "").strip()
    code = (data.get("code") or "").strip()

    # Validate both fields are present
    errors = {}
    if not user_id:
        errors["user_id"] = "user_id is required"
    if not code:
        errors["code"] = "Verification code is required"
    if errors:
        return validation_error_response(errors)

    # Find the user
    user = db.session.get(User, user_id)
    if not user:
        return error_response("Invalid verification link. Please register again.", status_code=404)

    # Already verified — no need to do it again
    if user.is_email_verified:
        return error_response(
            "This email is already verified. Please log in.",
            status_code=400
        )

    # Verify the OTP
    is_valid, error_msg = verify_otp(user.id, code, purpose="email_verification")
    if not is_valid:
        return error_response(error_msg, status_code=400)

    # Mark email as verified and save
    try:
        from app.models.user_event import UserEvent
        user.is_email_verified = True
        db.session.add(UserEvent(
            id=str(uuid.uuid4()),
            user_id=user.id,
            event_type="email_verified",
        ))
        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    # Send welcome email now that the user is fully verified
    try:
        from app.utils.email_helpers import send_welcome_email
        send_welcome_email(user)
    except Exception as e:
        print(f"WELCOME EMAIL ERROR: {e}")

    return success_response(
        "Email verified successfully. You can now log in."
    )


# ------------------------------------------------------------------
# POST /api/v1/auth/resend-verification
# ------------------------------------------------------------------
@auth_bp.route("/resend-verification", methods=["POST"])
@limiter.limit("5 per hour")
def resend_verification():
    """
    Resend the email verification OTP.

    Used when:
      - User never received the first email
      - The first code expired before they could use it

    Expected JSON body:
      {
        "email": "john@example.com"
      }

    Security note:
      We always return the same success message whether or not
      the email is registered. This prevents attackers from
      using this endpoint to find out which emails have accounts.
    """
    data = request.get_json(silent=True)

    if not data:
        return error_response("Request body must be valid JSON")

    email = (data.get("email") or "").strip().lower()

    if not email:
        return error_response("Email is required")

    user = User.query.filter_by(email=email).first()

    # If email not found OR already verified, return same
    # generic message — never reveal account existence
    if not user or user.is_email_verified:
        return success_response(
            "If that email is registered and unverified, "
            "a new code has been sent."
        )

    try:
        send_email_verification_otp(user)
    except Exception:
        db.session.rollback()
        return server_error_response()

    return success_response(
        "A new verification code has been sent to your email."
    )

# ------------------------------------------------------------------
# POST /api/v1/auth/login
# ------------------------------------------------------------------
@auth_bp.route("/login", methods=["POST"])
def login():
    """
    Log in to an existing account.

    Expected JSON body:
      {
        "email":    "john@example.com",
        "password": "secret123"
      }

    What this returns on success:
      access_token  — short lived (15 min by default from your config).
                      The frontend sends this in the Authorization header
                      on every API request that requires authentication:
                        Authorization: Bearer <access_token>

      refresh_token — long lived (30 days by default).
                      The frontend stores this securely and uses it
                      to get a new access_token when the current one
                      expires, without making the user log in again.

      user          — the user's profile data so the frontend can
                      populate the dashboard immediately without
                      making a separate /user/profile call.

    What this returns on failure:
      401 — wrong email or password (deliberately vague)
      403 — email not verified or account banned
    """
    data = request.get_json(silent=True)

    if not data:
        return error_response("Request body must be valid JSON")

    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    # Basic presence checks before hitting the database
    errors = {}
    if not email:
        errors["email"] = "Email is required"
    if not password:
        errors["password"] = "Password is required"
    if errors:
        return validation_error_response(errors)

    raw_ip = request.headers.get("X-Forwarded-For") or request.remote_addr or ""
    client_ip = raw_ip.split(",")[0].strip()[:45] or None
    user_agent = (request.headers.get("User-Agent") or "")[:255] or None

    result, error = login_user(email, password, ip_address=client_ip, user_agent=user_agent)

    if error == "invalid_credentials":
        # Same message whether email doesn't exist or password is wrong.
        # Never tell an attacker which one failed.
        return error_response(
            "Invalid email or password.",
            status_code=401
        )

    if error == "email_unverified":
        return error_response(
            "Please verify your email before logging in. "
            "Check your inbox or use the resend option.",
            status_code=403
        )

    if error == "account_inactive":
        return error_response(
            "Your account is currently inactive. Please contact support.",
            status_code=403
        )

    if error == "account_banned":
        return error_response(
            "Your account has been suspended. Please contact support.",
            status_code=403
        )

    return success_response("Login successful.", result)


# ------------------------------------------------------------------
# POST /api/v1/auth/refresh
# ------------------------------------------------------------------
@auth_bp.route("/refresh", methods=["POST"])
@jwt_required(refresh=True)
def refresh():
    """
    Get a new access token using a valid refresh token.

    Why this endpoint exists:
      Access tokens expire after 15 minutes for security.
      Rather than making the user log in again every 15 minutes,
      the frontend silently calls this endpoint using the long-lived
      refresh token to get a fresh access token.

    How the frontend uses this:
      1. Make any API request with the current access token
      2. If the response is 401 Unauthorized, call this endpoint
         with the refresh token in the Authorization header
      3. Get the new access token from the response
      4. Retry the original request with the new access token
      5. Store the new access token for future requests

    The refresh token goes in the Authorization header:
      Authorization: Bearer <refresh_token>

    We only return a new access_token here — not a new refresh_token.
    The refresh token stays valid for its full 30-day lifetime.

    We re-check the account status here because a user could be
    banned AFTER they logged in. Without this check their refresh
    token would keep working for 30 days even after a ban.
    """
    user_id = get_jwt_identity()

    user = db.session.get(User, user_id)

    # Account might have been banned or deactivated since login
    if not user or not user.is_active:
        return error_response(
            "Account is no longer active.",
            status_code=401
        )

    if user.is_banned:
        return error_response(
            "Your account has been suspended. Please contact support.",
            status_code=401
        )

    # ADDED: verify token_version on the refresh token too.
    # get_jwt() reads the payload of the current request's token.
    # If the version in the token doesn't match the DB, the session
    # was invalidated (password changed/reset) — reject it.
    token_version_in_token = get_jwt().get("token_version")
    if token_version_in_token != user.token_version:
        return error_response("Session expired. Please log in again.", 401)

    # ADDED: embed current token_version in the new access token
    # so it passes the blocklist check on future protected requests
    additional_claims = {"token_version": user.token_version, "role": user.role}
    new_access_token = create_access_token(
        identity=user_id,
        additional_claims=additional_claims
    )

    return success_response(
        "Token refreshed successfully.",
        {"access_token": new_access_token}
    )

# ------------------------------------------------------------------
# POST /api/v1/auth/forgot-password
# ------------------------------------------------------------------
@auth_bp.route("/forgot-password", methods=["POST"])
@limiter.limit("5 per hour")
def forgot_password():
    """
    Request a password reset OTP.

    Expected JSON body:
      {
        "email": "john@example.com"
      }

    What happens:
      1. Look up the account by email
      2. If found, create a password_reset OTP and send it
      3. Always return the same success message regardless
         of whether the email is registered

    Security note:
      We never reveal whether an email has an account here.
      Both "email found" and "email not found" return the
      exact same 200 response. This prevents attackers from
      using this endpoint to enumerate registered emails.

    The user takes the code from their email and submits it
    to /reset-password along with their new password.
    """
    data = request.get_json(silent=True)

    if not data:
        return error_response("Request body must be valid JSON")

    email = (data.get("email") or "").strip().lower()

    if not email:
        return error_response("Email is required")

    user = User.query.filter_by(email=email).first()

    # Silent success if email not found
    if not user:
        return success_response(
            "If that email is registered, a password reset code has been sent."
        )

    try:
        send_password_reset_otp(user)
    except Exception:
        db.session.rollback()
        return server_error_response()

    return success_response(
        "If that email is registered, a password reset code has been sent."
    )


# ------------------------------------------------------------------
# POST /api/v1/auth/reset-password
# ------------------------------------------------------------------
@auth_bp.route("/reset-password", methods=["POST"])
@limiter.limit("5 per 10 minutes")
def reset_password():
    
    data = request.get_json(silent=True)

    if not data:
        return error_response("Request body must be valid JSON")

    email = (data.get("email") or "").strip().lower()
    code = (data.get("code") or "").strip()
    new_password = data.get("new_password") or ""

    # Validate all fields before touching the database
    errors = {}
    if not email:
        errors["email"] = "Email is required"
    if not code:
        errors["code"] = "Reset code is required"

    # Validate new password meets requirements
    is_valid_pw, pw_error = validate_password(new_password)
    if not is_valid_pw:
        errors["new_password"] = pw_error

    if errors:
        return validation_error_response(errors)

    # Find the user
    user = User.query.filter_by(email=email).first()
    if not user:
        # Deliberately vague — same principle as forgot-password
        return error_response(
            "Invalid email or reset code.",
            status_code=400
        )

    # Verify OTP — this marks the code as used on success
    # so it cannot be replayed
    is_valid, error_msg = verify_otp(user.id, code, purpose="password_reset")
    if not is_valid:
        return error_response(error_msg, status_code=400)

    # Update password and commit
    try:
        from app.models.user_event import UserEvent
        change_password(user, new_password)

        # Increment token_version to invalidate ALL active sessions across
        # every device. Anyone logged in with the old password is immediately
        # kicked out — their tokens carry the old version number.
        user.token_version += 1

        raw_ip = request.headers.get("X-Forwarded-For") or request.remote_addr or ""
        client_ip = raw_ip.split(",")[0].strip()[:45] or None
        db.session.add(UserEvent(
            id=str(uuid.uuid4()),
            user_id=user.id,
            event_type="password_changed",
            ip_address=client_ip,
        ))

        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    try:
        send_password_reset_success_email(user)
    except Exception:
        pass

    return success_response(
        "Password reset successfully. You can now log in with your new password."
    )


# ------------------------------------------------------------------
# POST /api/v1/auth/logout
# ------------------------------------------------------------------
@auth_bp.route("/logout", methods=["POST"])
@jwt_required()
def logout():
    """
    Log out the current device by invalidating the access token
    and (optionally) the refresh token server-side.

    Authorization: Bearer <access_token>

    Optional JSON body:
      {
        "refresh_token": "<refresh_token_string>"
      }

    What happens:
      1. The access token's JTI is added to the token blocklist —
         the token is dead immediately, even before it expires.
      2. If a refresh token is provided and valid, its JTI is also
         blocklisted so it cannot generate new access tokens.
      3. The client should clear its cookies after receiving 200.

    Why this matters:
      Without this endpoint, logging out only removes the cookies
      locally. The refresh token stays valid on the server for its
      full 30-day lifetime, so anyone who captured it could still
      use it. This endpoint makes logout truly server-side.
    """
    jwt_data = get_jwt()
    jti = jwt_data["jti"]
    expires_at = datetime.utcfromtimestamp(jwt_data["exp"])

    try:
        db.session.add(TokenBlocklist(jti=jti, expires_at=expires_at))
        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    # Also block the refresh token if the client sent it
    data = request.get_json(silent=True) or {}
    refresh_token_raw = (data.get("refresh_token") or "").strip()
    if refresh_token_raw:
        try:
            refresh_payload = decode_token(refresh_token_raw)
            refresh_jti = refresh_payload.get("jti")
            refresh_exp = refresh_payload.get("exp")
            if refresh_jti and refresh_exp:
                db.session.add(TokenBlocklist(
                    jti=refresh_jti,
                    expires_at=datetime.utcfromtimestamp(refresh_exp)
                ))
                db.session.commit()
        except Exception:
            pass

    return success_response("Logged out successfully.")