import uuid
import secrets
import string
import hmac as _hmac
import hashlib
from datetime import datetime, timedelta

from flask import current_app
from app.extensions import db
from app.models import OTP


def generate_otp_code():
    """
    Returns a random 6-digit numeric string.
    e.g. "483920", "001847"

    We use secrets.choice() so leading zeros are preserved and
    the output is cryptographically secure.
    """
    return "".join(secrets.choice(string.digits) for _ in range(6))


def _hash_otp(code):
    """
    Returns HMAC-SHA256(SECRET_KEY, code) as a hex string.
    Using HMAC with the app secret means even a full DB dump cannot
    reverse the codes without also knowing the key.
    """
    key = (current_app.config.get("SECRET_KEY") or "").encode()
    return _hmac.new(key, code.encode(), hashlib.sha256).hexdigest()


def create_otp(user_id, purpose, expires_in_minutes=10):
    """
    Invalidates any existing unused OTPs for this user + purpose,
    then creates a fresh one and flushes it to the session.

    We flush (not commit) so this can be part of a larger
    transaction. The caller commits when they're ready.

    Returns (otp, raw_code).
      otp      — the OTP model instance (code field is the hash)
      raw_code — the plain 6-digit code to include in the email
    """
    OTP.query.filter_by(
        user_id=user_id,
        purpose=purpose,
        is_used=False
    ).update({"is_used": True})

    db.session.flush()

    raw_code = generate_otp_code()
    otp = OTP(
        id=str(uuid.uuid4()),
        user_id=user_id,
        code=_hash_otp(raw_code),
        purpose=purpose,
        is_used=False,
        expires_at=datetime.utcnow() + timedelta(minutes=expires_in_minutes)
    )
    db.session.add(otp)
    db.session.flush()

    return otp, raw_code


def send_email_verification_otp(user):
    """
    Creates a fresh email_verification OTP for this user
    and sends the verification email.

    Called:
      - Immediately after registration
      - When user requests a resend

    If the email send fails we do NOT raise — the OTP is
    already saved in the database so the user can request
    a resend. We never want an email failure to crash registration.

    Returns the OTP object (mainly useful for testing).
    """
    otp, raw_code = create_otp(user.id, purpose="email_verification")

    # Commit the OTP to the database before attempting to send
    # the email. This way even if the email fails, the OTP
    # exists and the user can request a resend.
    db.session.commit()

    try:
        from app.utils.email_helpers import send_otp_email
        send_otp_email(user, raw_code, purpose="email_verification")
    except Exception:
        pass

    return otp

def verify_otp(user_id, code, purpose):
    """
    Checks whether a submitted OTP code is valid.

    Hashes the submitted code and looks for a matching OTP row that is:
      - Correct user
      - Correct hashed code
      - Correct purpose
      - Not already used

    Returns (is_valid, error_message)
      Success: (True, None)
      Failure: (False, "reason as string")

    On success it marks the OTP as used immediately so it
    cannot be submitted again. A used code is permanently
    invalid — user must request a new one.

    On failure it does NOT mark the OTP as used. This matters
    because if a user misreads one digit we don't want to
    invalidate their code — they should be able to try again
    with the correct code until it expires naturally.

    We order by created_at desc so if somehow two valid codes
    exist for the same user+purpose (should not happen after
    create_otp invalidates old ones, but defensive), the most
    recently created one wins.
    """
    hashed = _hash_otp(code)
    otp = OTP.query.filter_by(
        user_id=user_id,
        code=hashed,
        purpose=purpose,
        is_used=False
    ).order_by(OTP.created_at.desc()).first()

    if not otp:
        return False, "Invalid code. Please check and try again."

    if otp.is_expired():
        return False, "This code has expired. Please request a new one."

    # Mark as used — this code can never be submitted again
    otp.is_used = True
    db.session.flush()

    return True, None

def send_password_reset_otp(user):
    """
    Creates a fresh password_reset OTP for this user
    and sends the reset email.

    Called when user submits the forgot-password form.

    Same pattern as send_email_verification_otp:
      - OTP is committed to the database first
      - Email failure does not raise — OTP is already saved
        and user can request again if email doesn't arrive

    Returns the OTP object.
    """
    otp, raw_code = create_otp(user.id, purpose="password_reset")

    db.session.commit()

    try:
        from app.utils.email_helpers import send_otp_email
        send_otp_email(user, raw_code, purpose="password_reset")
    except Exception:
        pass

    return otp

def send_phone_verification_otp(user):
    """
    Creates a fresh phone_verification OTP and sends it
    to the user's EMAIL address.

    Why email and not SMS:
      This platform uses email-based OTPs only. No SMS
      gateway is configured. The user receives the code
      in their email and enters it on the verify screen.

    Called when:
      - User submits a phone number for the first time
      - User requests a resend

    Returns the OTP object.
    """
    otp, raw_code = create_otp(user.id, purpose="phone_verification")

    db.session.commit()

    try:
        from app.utils.email_helpers import send_otp_email
        send_otp_email(user, raw_code, purpose="phone_verification")
    except Exception:
        pass

    return otp


def send_email_change_otp(user, new_email):
    """
    Creates a fresh email_change OTP and sends it to the NEW
    email address (not the user's current one).

    Sending to the new address proves the user owns it before
    we update their account. The current email is not involved.

    Called when:
      - User submits a new email address via /user/email-change/request

    Returns the OTP object.
    """
    otp, raw_code = create_otp(user.id, purpose="email_change")

    db.session.commit()

    try:
        from app.utils.email_helpers import send_otp_email
        send_otp_email(user, raw_code, purpose="email_change", recipient=new_email)
    except Exception:
        pass

    return otp
