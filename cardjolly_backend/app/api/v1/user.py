import re
import uuid
import json
from flask import Blueprint, request
from flask_jwt_extended import jwt_required
from datetime import datetime
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.models import User, PlatformSettings
from app.models.user_event import UserEvent
from app.models.login_event import LoginEvent
from app.services.cloudinary_service import validate_image_file, upload_avatar, upload_rte_image
from app.services.otp_service import (
    send_phone_verification_otp,
    send_email_change_otp,
    verify_otp,
)
from app.utils.auth_helpers import get_current_user
from app.utils.validators import (
    validate_custom_referral_code,
    validate_profile_update,
    validate_password,
    validate_phone_number,
)
from app.utils.responses import (
    success_response,
    error_response,
    validation_error_response,
    server_error_response,
)

user_bp = Blueprint("user", __name__)


# ------------------------------------------------------------------
# GET /api/v1/user/profile
# ------------------------------------------------------------------
@user_bp.route("/profile", methods=["GET"])
@jwt_required()
def get_profile():
    """
    Returns the full profile of the currently logged-in user.

    No request body needed — the user is identified from
    their JWT access token in the Authorization header:
      Authorization: Bearer <access_token>

    What this returns:
      user    — all profile fields (name, email, username etc.)
      wallet  — current balances (NGN, BTC, locked, totals)
      ranking — current tier and all trading stats
      phone_bonus — whether the ₦3,000 phone bonus has been earned

    Why we return wallet and ranking alongside the user:
      The frontend dashboard needs all of this to render.
      Returning it in one call means one round trip instead
      of four separate requests on every page load.

    Why wallet/ranking/phone_bonus are guaranteed to exist:
      The Phase 1.5 after_insert event creates all three
      automatically the moment the User row is inserted.
      There is no code path where a user exists without them.
      We still handle None defensively below just in case
      something went wrong during initial setup.
    """
    user, err = get_current_user()
    if err:
        return err

    # These are guaranteed to exist via Phase 1.5 auto-creation
    # but we handle None gracefully rather than letting the
    # route crash with an AttributeError
    wallet_data = user.wallet.to_dict() if user.wallet else None
    ranking_data = user.ranking.to_dict() if user.ranking else None
    phone_bonus_data = user.phone_bonus.to_dict() if user.phone_bonus else None

    # Augment ranking_data with computed progress fields so the
    # dashboard RankCard can show the correct progress bar without
    # a second API call to /api/v1/ranking.
    if user.ranking and ranking_data:
        try:
            settings = PlatformSettings.get_settings()
            tier_thresholds = {
                "Bronze":   0,
                "Silver":   float(settings.silver_upgrade_threshold),
                "Gold":     float(settings.gold_upgrade_threshold),
                "Diamond":  float(settings.diamond_upgrade_threshold),
                "Platinum": float(settings.platinum_upgrade_threshold),
            }
            current_threshold = tier_thresholds.get(user.ranking.tier, 0)
            next_tier = user.ranking.get_next_tier()
            next_threshold = tier_thresholds.get(next_tier, 0) if next_tier else None
            if next_tier and next_threshold:
                progress_pct = user.ranking.progress_to_next_tier(
                    current_threshold, next_threshold
                )
                amount_to_next = max(
                    0, next_threshold - float(user.ranking.total_traded_ngn)
                )
            else:
                progress_pct = 100.0
                amount_to_next = 0
            ranking_data["progress_percentage"] = progress_pct
            ranking_data["amount_to_next_tier"] = round(amount_to_next, 2)
            ranking_data["next_threshold"] = next_threshold
        except Exception as e:
            print(f"PROFILE RANKING COMPUTE ERROR: {e}")

    return success_response(
        "Profile retrieved successfully.",
        {
            "user": user.to_dict(),
            "wallet": wallet_data,
            "ranking": ranking_data,
            "phone_bonus": phone_bonus_data,
        }
    )

# ------------------------------------------------------------------
# PATCH /api/v1/user/referral-code
# ------------------------------------------------------------------
@user_bp.route("/referral-code", methods=["PATCH"])
@jwt_required()
def update_referral_code():
    """
    Allows a user to customize their referral code once.

    Expected JSON body:
      {
        "referral_code": "campusboss"
      }

    Rules:
      - Can only be changed once, ever. After that it is locked.
      - 4 to 20 characters, letters/numbers/underscores only.
      - Must not already be taken by another user.
      - Stored and compared in uppercase always.
        "campusboss" and "CAMPUSBOSS" are the same code.

    Why one time only:
      Referral links get shared across WhatsApp, Twitter,
      Instagram etc. If a user could change their code freely,
      all those old links would break and stop earning rewards.
      One change means they can pick a good code once they
      know what they want, but cannot abuse it to invalidate
      their old links intentionally.
    """
    user, err = get_current_user()
    if err:
        return err

    # Check if already customized — enforce one-time rule
    if user.referral_code_customized:
        return error_response(
            "You have already customized your referral code. "
            "This can only be done once.",
            status_code=400
        )

    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON")

    raw_code = (data.get("referral_code") or "").strip()

    # Validate format
    is_valid, error_msg = validate_custom_referral_code(raw_code)
    if not is_valid:
        return validation_error_response({"referral_code": error_msg})

    # Always store uppercase
    new_code = raw_code.upper()

    # Check it is not the same as their current code
    if new_code == user.referral_code:
        return error_response(
            "This is already your current referral code.",
            status_code=400
        )

    # Check uniqueness across all users
    existing = User.query.filter_by(referral_code=new_code).first()
    if existing:
        return validation_error_response({
            "referral_code": "This referral code is already taken. Please choose another."
        })

    # Apply the change and lock it permanently
    try:
        user.referral_code = new_code
        user.referral_code_customized = True
        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    return success_response(
        "Referral code updated successfully. This change is permanent.",
        {"referral_code": user.referral_code}
    )


# ------------------------------------------------------------------
# PATCH /api/v1/user/profile
# ------------------------------------------------------------------
@user_bp.route("/profile", methods=["PATCH"])
@jwt_required()
def update_profile():
    """
    Update the currently logged-in user's profile fields.

    Expected JSON body (all fields optional, send only what changed):
      {
        "first_name": "John",
        "last_name":  "Doe",
        "username":   "john_doe"
      }

    Rules:
      - At least one field must be provided
      - first_name and last_name can be set to null/empty
        to clear them (user might want to remove a name
        they accidentally set)
      - username must remain unique across all users
      - username cannot be left empty if included in the request

    What is NOT updated here:
      - email      — requires OTP verification (separate flow)
      - phone      — requires OTP verification (separate flow)
      - avatar_url — requires Cloudinary upload (separate phase)
      - password   — handled in Phase 2.4
    """
    user, err = get_current_user()
    if err:
        return err

    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON")

    # Must include at least one updatable field
    allowed_fields = {"first_name", "last_name", "username"}
    submitted_fields = set(data.keys()) & allowed_fields
    if not submitted_fields:
        return error_response(
            "No valid fields provided. "
            "Accepted fields are: first_name, last_name, username."
        )

    # Validate all submitted fields
    is_valid, errors = validate_profile_update(data)
    if not is_valid:
        return validation_error_response(errors)

    # --- USERNAME uniqueness check ---
    # Only check if username was submitted and is different
    # from what they already have
    if "username" in data:
        new_username = data["username"].strip()
        if new_username != user.username:
            existing = User.query.filter_by(username=new_username).first()
            if existing:
                return validation_error_response({
                    "username": "This username is already taken"
                })

    # Apply updates — only touch fields that were submitted
    try:
        if "first_name" in data:
            raw = (data["first_name"] or "").strip()
            # Store None if they cleared it, otherwise store the value
            user.first_name = raw if raw else None

        if "last_name" in data:
            raw = (data["last_name"] or "").strip()
            user.last_name = raw if raw else None

        if "username" in data:
            user.username = data["username"].strip()

        user.updated_at = datetime.utcnow()

        db.session.add(UserEvent(
            id=str(uuid.uuid4()),
            user_id=user.id,
            event_type="profile_updated",
            details=json.dumps({"changed_fields": sorted(submitted_fields)}),
        ))

        db.session.commit()

    except Exception:
        db.session.rollback()
        return server_error_response()

    return success_response(
        "Profile updated successfully.",
        {"user": user.to_dict()}
    )


# ------------------------------------------------------------------
# PATCH /api/v1/user/avatar
# ------------------------------------------------------------------
@user_bp.route("/avatar", methods=["PATCH"])
@jwt_required()
def upload_avatar_route():
    """
    Upload or replace the user's profile avatar.

    Request format — multipart/form-data (NOT JSON):
      Key:   "avatar"
      Value: the image file

    In Postman:
      - Set request type to PATCH
      - Go to Body tab → select form-data
      - Add key "avatar", change type dropdown from Text to File
      - Select your image file

    Accepted formats: JPEG, PNG, WebP
    Maximum size: 5MB

    What happens on upload:
      - Image is validated locally first (type + size)
      - Uploaded to Cloudinary under rocketstrade/avatars/
      - Stored at public_id = user's UUID so re-uploading
        overwrites the old avatar automatically — no orphans
      - Cloudinary resizes to 400x400, crops around face if
        detected, converts to WebP for smaller file size
      - The returned secure URL is saved to user.avatar_url

    Why multipart/form-data and not base64 in JSON:
      Base64 increases file size by ~33% and puts a large
      string inside JSON which is inefficient. multipart
      streams the raw binary directly which is faster and
      uses less bandwidth.
    """
    user, err = get_current_user()
    if err:
        return err

    # File must be in request.files, not request.json
    file = request.files.get("avatar")

    # Validate file locally before hitting Cloudinary
    is_valid, error_msg = validate_image_file(file)
    if not is_valid:
        return error_response(error_msg)

    # Upload to Cloudinary
    url, public_id, upload_error = upload_avatar(file, user.id)

    if upload_error:
        print("CLOUDINARY ERROR:", upload_error)
        return error_response(
            "Image upload failed. Please try again.",
            status_code=500
        )

    # Save the new URL to the user record
    try:
        user.avatar_url = url
        user.updated_at = datetime.utcnow()
        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    return success_response(
        "Avatar uploaded successfully.",
        {"avatar_url": user.avatar_url}
    )

# ------------------------------------------------------------------
# POST /api/v1/user/change-password
# ------------------------------------------------------------------
@user_bp.route("/change-password", methods=["POST"])
@jwt_required()
def change_password():
    """
    Change password for an already logged-in user.

    Expected JSON body:
      {
        "current_password": "secret123",
        "new_password":     "newpassword456",
        "confirm_password": "newpassword456"
      }

    What this checks in order:
      1. All three fields are present
      2. new_password passes the password rules
      3. confirm_password matches new_password
      4. current_password matches what is stored in the database
      5. new_password is not the same as current_password

    Why we check current_password last:
      We validate format and match first so we never make
      a database read for a request that would fail validation
      anyway. More importantly, checking current_password last
      means if someone is trying to brute force this endpoint
      they get a validation error before we even touch the DB.

    Why we require confirm_password here even though the user
    is logged in:
      Password change forms always ask for confirmation because
      users are typing a new password they have not used before.
      A typo with no confirmation would lock them out of their
      own account.
    """
    user, err = get_current_user()
    if err:
        return err

    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON")

    current_password = data.get("current_password") or ""
    new_password = data.get("new_password") or ""
    confirm_password = data.get("confirm_password") or ""

    # Step 1 — check all fields are present
    errors = {}
    if not current_password:
        errors["current_password"] = "Current password is required"
    if not new_password:
        errors["new_password"] = "New password is required"
    if not confirm_password:
        errors["confirm_password"] = "Please confirm your new password"
    if errors:
        return validation_error_response(errors)

    # Step 2 — validate new password meets requirements
    is_valid, pw_error = validate_password(new_password)
    if not is_valid:
        return validation_error_response({"new_password": pw_error})

    # Step 3 — confirm passwords match
    if new_password != confirm_password:
        return validation_error_response({
            "confirm_password": "Passwords do not match"
        })

    # Step 4 — verify current password is correct
    if not check_password_hash(user.password_hash, current_password):
        return error_response(
            "Current password is incorrect.",
            status_code=400
        )

    # Step 5 — new password must be different from current
    if check_password_hash(user.password_hash, new_password):
        return error_response(
            "New password must be different from your current password.",
            status_code=400
        )

    # All checks passed — update the password
    try:
        raw_ip = request.headers.get("X-Forwarded-For") or request.remote_addr or ""
        client_ip = raw_ip.split(",")[0].strip()[:45] or None

        user.password_hash = generate_password_hash(new_password)
        user.updated_at = datetime.utcnow()

        # Increment token_version to invalidate ALL sessions including the
        # device making this request. Every existing token across every device
        # carries the old version number and will be rejected immediately.
        user.token_version += 1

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

    return success_response(
        "Password changed successfully."
    )

# ------------------------------------------------------------------
# POST /api/v1/user/phone
# ------------------------------------------------------------------
@user_bp.route("/phone", methods=["POST"])
@jwt_required()
def add_phone():
    """
    Submit a phone number to be verified.

    Expected JSON body:
      {
        "phone": "+2348012345678"
      }

    What happens:
      1. Validate the phone number format
      2. Check it is not already taken by another user
      3. Save it to user.phone (unverified at this point)
      4. Send a verification OTP to their EMAIL
      5. Return success — user must verify via /phone/verify

    Why we save the phone before verification:
      We need to store which phone number the user is trying
      to verify. The verify endpoint reads user.phone to know
      what they are claiming ownership of. We do NOT set
      is_phone_verified to True here — that only happens after
      the OTP is confirmed.

    Can a user change their phone number?
      Yes — calling this endpoint again with a new number
      overwrites the old one and sends a fresh OTP. If the
      old number was already verified, verification resets
      to False until the new number is confirmed.
    """
    user, err = get_current_user()
    if err:
        return err

    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON")

    phone = (data.get("phone") or "").strip()

    # Validate format
    is_valid, error_msg = validate_phone_number(phone)
    if not is_valid:
        return validation_error_response({"phone": error_msg})

    # Check not already taken by a different user
    existing = User.query.filter_by(phone=phone).first()
    if existing and existing.id != user.id:
        return validation_error_response({
            "phone": "This phone number is already linked to another account"
        })

    # Save phone and reset verification status
    # If they had a previously verified number, it becomes
    # unverified until the new number is confirmed
    try:
        phone_changed = user.phone != phone
        user.phone = phone

        if phone_changed:
            user.is_phone_verified = False
            # Also reset phone_bonus.phone_verified so the bonus
            # cannot be claimed on an unverified number
            if user.phone_bonus:
                user.phone_bonus.phone_verified = False

        user.updated_at = datetime.utcnow()
        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    # Send OTP to their email
    try:
        send_phone_verification_otp(user)
    except Exception:
        pass

    return success_response(
        "Phone number saved. A verification code has been sent to your email."
    )


# ------------------------------------------------------------------
# POST /api/v1/user/phone/verify
# ------------------------------------------------------------------
@user_bp.route("/phone/verify", methods=["POST"])
@jwt_required()
def verify_phone():
    """
    Verify phone number using the OTP sent to email.

    Expected JSON body:
      {
        "code": "483920"
      }

    What happens:
      1. Verify the OTP code
      2. Mark user.is_phone_verified = True
      3. Mark phone_bonus.phone_verified = True
      4. Check if phone bonus should be paid immediately —
         this happens if the user already completed a
         qualifying trade BEFORE verifying their phone.
         Both conditions are now met so we pay the bonus.
      5. Return success with bonus info if applicable

    Phone bonus payment logic:
      The ₦3,000 bonus requires TWO conditions both be True:
        - phone_bonus.phone_verified = True  (set here)
        - phone_bonus.first_trade_completed = True (set when trade completes)

      If the user verified phone first → bonus pending until qualifying trade
      If the user traded first then verifies phone → bonus paid immediately here
    """
    user, err = get_current_user()
    if err:
        return err

    # Must have a phone number saved first
    if not user.phone:
        return error_response(
            "No phone number found. Please add a phone number first.",
            status_code=400
        )

    # Already verified — nothing to do
    if user.is_phone_verified:
        return error_response(
            "Your phone number is already verified.",
            status_code=400
        )

    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON")

    code = (data.get("code") or "").strip()
    if not code:
        return error_response("Verification code is required")

    # Verify the OTP
    is_valid, error_msg = verify_otp(
        user.id, code, purpose="phone_verification"
    )
    if not is_valid:
        return error_response(error_msg, status_code=400)

    # Mark phone as verified on both user and phone_bonus records
    try:
        user.is_phone_verified = True
        user.updated_at = datetime.utcnow()

        if user.phone_bonus:
            user.phone_bonus.phone_verified = True

        event = UserEvent(
            id=str(uuid.uuid4()),
            user_id=user.id,
            event_type="phone_verified",
            ip_address=request.remote_addr,
            details=None,
        )
        db.session.add(event)

        db.session.commit()
    except Exception as e:
        print("PROFILE ERROR:", e)
        db.session.rollback()
        return server_error_response()

    # Update phone_verified on the PhoneBonus record (no auto-pay — user claims manually).
    from app.services.phone_bonus_service import check_phone_bonus_on_verify
    check_phone_bonus_on_verify(user.id)

    return success_response(
        "Phone number verified successfully.",
        {"is_phone_verified": True}
    )


# ------------------------------------------------------------------
# POST /api/v1/user/claim-bonus
# ------------------------------------------------------------------
@user_bp.route("/claim-bonus", methods=["POST"])
@jwt_required()
def claim_bonus():
    """
    Manually claim the phone signup bonus.

    No request body needed.

    Eligibility (all must be true):
      - Phone number is verified
      - Cumulative trade volume >= snapshotted target
      - Bonus not already paid
      - Bonus window not expired (expires_at is null or in the future)

    Returns 200 with credited amount on success, 400 with reason on failure.
    """
    user, err = get_current_user()
    if err:
        return err

    from app.services.phone_bonus_service import claim_phone_bonus
    success, message, bonus_amount = claim_phone_bonus(user.id)

    if success:
        return success_response(message, {"bonus_amount": bonus_amount})

    return error_response(message, status_code=400)


# ------------------------------------------------------------------
# ADDED: POST /api/v1/user/logout-all-devices
# New endpoint — kills every active session on every device
# by incrementing token_version. All existing tokens across
# all devices immediately become invalid. The user must log
# in again everywhere. Useful if they suspect their account
# was accessed from an unknown device.
# ------------------------------------------------------------------
@user_bp.route("/logout-all-devices", methods=["POST"])
@jwt_required()
def logout_all_devices():
    """
    Log out all active sessions on every device and browser.

    No request body needed.

    What happens:
      - user.token_version is incremented by 1
      - Every existing JWT token across every device now carries
        the old version number
      - The blocklist checker in jwt_callbacks.py will reject
        all those old tokens on their next request
      - The user must log in again on every device

    When to use this:
      - User suspects someone else is logged into their account
      - User lost a device and wants to kill that session
      - User wants a clean slate across all devices
    """
    user, err = get_current_user()
    if err:
        return err

    try:
        # ADDED: this single increment invalidates every session everywhere
        user.token_version += 1
        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    return success_response(
        "All devices have been logged out successfully."
    )

# ------------------------------------------------------------------
# POST /api/v1/user/upload-image
# ------------------------------------------------------------------
@user_bp.route("/upload-image", methods=["POST"])
@jwt_required()
def upload_rte_image_endpoint():
    """
    Uploads an image for use inside a Rich Text Editor field.
    Used by the FAQ answer editor and Site Settings legal page editors.

    Content-Type: multipart/form-data
    Body:
      image   file   required   JPEG, PNG or WebP, max 5MB

    Returns:
      { "data": { "url": "https://res.cloudinary.com/..." } }

    The RTE inserts the returned URL directly as an <img> src.
    Images are stored at rocketstrade/rte/<user_id>_<timestamp>
    and optimised to max 1200px width automatically.
    """
    user, err = get_current_user()
    if err:
        return err

    file = request.files.get("image")

    is_valid, error_msg = validate_image_file(file)
    if not is_valid:
        return error_response(error_msg, 400)

    url, public_id, upload_error = upload_rte_image(file, user.id)
    if upload_error:
        return error_response(f"Image upload failed: {upload_error}", 500)

    return success_response("Image uploaded", {"url": url})


# ------------------------------------------------------------------
# POST /api/v1/user/email-change/request
# ------------------------------------------------------------------
@user_bp.route("/email-change/request", methods=["POST"])
@jwt_required()
def request_email_change():
    """
    Step 1 of email change — send a verification OTP to the new address.

    Expected JSON body:
      {
        "new_email": "newaddress@example.com"
      }

    What happens:
      1. Validate the new email format
      2. Confirm it is not already taken by another account
      3. Save it to user.pending_email (the live email is unchanged)
      4. Send a 6-digit OTP to the NEW email address
      5. User must verify via /email-change/verify to complete the change

    Why we send to the new email (not the current one):
      Sending to the new address proves the user owns it.
      The old address is untouched until verification succeeds.
    """
    user, err = get_current_user()
    if err:
        return err

    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON")

    new_email = (data.get("new_email") or "").strip().lower()

    if not new_email or not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", new_email):
        return validation_error_response({"new_email": "Enter a valid email address"})

    if new_email == user.email:
        return error_response(
            "This is already your current email address.",
            status_code=400
        )

    existing = User.query.filter(
        User.email == new_email,
        User.id != user.id
    ).first()
    if existing:
        return validation_error_response({
            "new_email": "This email is already linked to another account"
        })

    try:
        user.pending_email = new_email
        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    try:
        send_email_change_otp(user, new_email)
    except Exception:
        pass

    return success_response(
        "A verification code has been sent to your new email address."
    )


# ------------------------------------------------------------------
# POST /api/v1/user/email-change/verify
# ------------------------------------------------------------------
@user_bp.route("/email-change/verify", methods=["POST"])
@jwt_required()
def verify_email_change():
    """
    Step 2 of email change — confirm the OTP and apply the new address.

    Expected JSON body:
      {
        "code": "483920"
      }

    What happens:
      1. Check there is a pending email on file
      2. Verify the OTP code
      3. Swap user.email to user.pending_email
      4. Clear pending_email

    The user's old email is replaced permanently on success.
    All existing sessions remain valid (email change does not
    invalidate tokens — only password changes do).
    """
    user, err = get_current_user()
    if err:
        return err

    if not user.pending_email:
        return error_response(
            "No email change request found. Please request an email change first.",
            status_code=400
        )

    data = request.get_json(silent=True)
    if not data:
        return error_response("Request body must be valid JSON")

    code = (data.get("code") or "").strip()
    if not code:
        return error_response("Verification code is required")

    is_valid, error_msg = verify_otp(user.id, code, purpose="email_change")
    if not is_valid:
        return error_response(error_msg, status_code=400)

    try:
        old_email = user.email
        user.email = user.pending_email
        user.pending_email = None
        user.updated_at = datetime.utcnow()

        raw_ip = request.headers.get("X-Forwarded-For") or request.remote_addr or ""
        client_ip = raw_ip.split(",")[0].strip()[:45] or None

        db.session.add(UserEvent(
            id=str(uuid.uuid4()),
            user_id=user.id,
            event_type="email_changed",
            ip_address=client_ip,
            details=json.dumps({"old_email_domain": old_email.split("@")[-1]}),
        ))

        db.session.commit()
    except Exception:
        db.session.rollback()
        return server_error_response()

    return success_response(
        "Email address updated successfully.",
        {"email": user.email}
    )


# ------------------------------------------------------------------
# GET /api/v1/user/login-history
# ------------------------------------------------------------------
@user_bp.route("/login-history", methods=["GET"])
@jwt_required()
def login_history():
    """
    Returns the 20 most recent login events for the current user.

    Shows both successful and failed attempts so users can spot
    suspicious access they did not initiate.

    Response fields per event:
      ip_address     — originating IP (shown for security transparency)
      user_agent     — browser/device string
      success        — true for successful login, false for failure
      failure_reason — why the attempt failed (null on success)
      created_at     — ISO 8601 timestamp
    """
    user, err = get_current_user()
    if err:
        return err

    events = (
        LoginEvent.query
        .filter_by(user_id=user.id)
        .order_by(LoginEvent.created_at.desc())
        .limit(20)
        .all()
    )

    return success_response(
        "Login history fetched",
        {"events": [e.to_dict() for e in events]}
    )