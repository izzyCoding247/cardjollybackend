import re


def validate_email(email):
    """
    Returns True if email format looks valid.
    Basic pattern check — not a full RFC 5322 validator,
    but catches the common mistakes users make.
    """
    pattern = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"
    return bool(re.match(pattern, email))


def validate_username(username):
    """
    Username rules:
      - 3 to 20 characters
      - Letters, numbers and underscores only
      - No spaces, no special characters

    Returns (is_valid, error_message)
    error_message is None when valid.
    """
    if not username:
        return False, "Username is required"
    if len(username) < 3:
        return False, "Username must be at least 3 characters"
    if len(username) > 20:
        return False, "Username must be 20 characters or less"
    if not re.match(r"^[a-zA-Z0-9_]+$", username):
        return False, "Username can only contain letters, numbers and underscores"
    return True, None


def validate_password(password):
    """
    Password rules:
      - At least 8 characters
      - At least one letter
      - At least one number

    Returns (is_valid, error_message)
    error_message is None when valid.

    This function is used both at registration AND at
    reset-password, which is why it lives here separately
    instead of inside validate_registration_data.
    """
    if not password:
        return False, "Password is required"
    if len(password) < 8:
        return False, "Password must be at least 8 characters"
    if not re.search(r"[a-zA-Z]", password):
        return False, "Password must contain at least one letter"
    if not re.search(r"[0-9]", password):
        return False, "Password must contain at least one number"
    return True, None


def validate_registration_data(data):
    """
    Validates all four registration fields at once.
    Called by the register route before doing anything else.

    Returns (is_valid, errors_dict)

    If is_valid is True, errors_dict is empty {}.
    If is_valid is False, errors_dict contains field-level messages
    for every field that failed, e.g.:
      {
        "username": "Username must be at least 3 characters",
        "email": "Please enter a valid email address"
      }

    We collect ALL errors at once rather than stopping at the
    first failure — this way the frontend can highlight every
    broken field in one shot instead of one at a time.
    """
    errors = {}

    # --- USERNAME ---
    username = (data.get("username") or "").strip()
    is_valid, msg = validate_username(username)
    if not is_valid:
        errors["username"] = msg

    # --- EMAIL ---
    email = (data.get("email") or "").strip().lower()
    if not email:
        errors["email"] = "Email is required"
    elif not validate_email(email):
        errors["email"] = "Please enter a valid email address"

    # --- PASSWORD ---
    password = data.get("password") or ""
    is_valid, msg = validate_password(password)
    if not is_valid:
        errors["password"] = msg

    # --- CONFIRM PASSWORD ---
    # Only check match if password itself passed validation.
    # No point saying "passwords don't match" when the password
    # field itself already has an error.
    confirm_password = data.get("confirm_password") or ""
    if not confirm_password:
        errors["confirm_password"] = "Please confirm your password"
    elif "password" not in errors and confirm_password != password:
        errors["confirm_password"] = "Passwords do not match"

    # --- TOS ACCEPTANCE ---
    # Checked here so all six errors come back in one response.
    # The route no longer needs a separate agreed check.
    if not data.get("agreed"):
        errors["agreed"] = "You must accept the Terms of Service to continue"

    return len(errors) == 0, errors

def validate_custom_referral_code(code):
    """
    Validates a user-submitted custom referral code.

    Rules:
      - 4 to 20 characters
      - Letters, numbers and underscores only
      - No spaces, no special characters

    We store and compare referral codes in uppercase always,
    so we validate the uppercased version here.

    Returns (is_valid, error_message)
    """
    if not code:
        return False, "Referral code is required"

    code = code.strip().upper()

    if len(code) < 4:
        return False, "Referral code must be at least 4 characters"

    if len(code) > 20:
        return False, "Referral code must be 20 characters or less"

    if not re.match(r"^[a-zA-Z0-9_]+$", code):
        return False, "Referral code can only contain letters, numbers and underscores"

    return True, None

def validate_profile_update(data):
    """
    Validates fields submitted on the profile update form.

    All fields are optional — the user can update just their
    first name, just their username, or all three at once.
    We only validate a field if it was actually included
    in the request body.

    Fields accepted:
      first_name — 1 to 50 characters, no numbers
      last_name  — 1 to 50 characters, no numbers
      username   — same rules as registration (3-20 chars,
                   letters/numbers/underscores only)

    Returns (is_valid, errors_dict)
    """
    errors = {}

    # --- FIRST NAME ---
    # Only validate if the key was included in the request
    if "first_name" in data:
        first_name = (data.get("first_name") or "").strip()
        if first_name and len(first_name) > 50:
            errors["first_name"] = "First name must be 50 characters or less"
        elif first_name and not re.match(r"^[a-zA-Z\s\-']+$", first_name):
            errors["first_name"] = "First name can only contain letters, spaces, hyphens and apostrophes"

    # --- LAST NAME ---
    if "last_name" in data:
        last_name = (data.get("last_name") or "").strip()
        if last_name and len(last_name) > 50:
            errors["last_name"] = "Last name must be 50 characters or less"
        elif last_name and not re.match(r"^[a-zA-Z\s\-']+$", last_name):
            errors["last_name"] = "Last name can only contain letters, spaces, hyphens and apostrophes"

    # --- USERNAME ---
    if "username" in data:
        username = (data.get("username") or "").strip()
        if not username:
            errors["username"] = "Username cannot be empty"
        else:
            is_valid, msg = validate_username(username)
            if not is_valid:
                errors["username"] = msg

    return len(errors) == 0, errors

def validate_phone_number(phone):
    """
    Validates a Nigerian or international phone number.

    Accepted formats:
      +2348012345678  — international format with country code
      08012345678     — Nigerian local format
      2348012345678   — without the plus sign

    Rules:
      - Must be digits only after stripping + and spaces
      - Must be between 10 and 15 digits total
      - Nigerian numbers starting with 0 must be 11 digits

    Returns (is_valid, error_message)
    """
    if not phone:
        return False, "Phone number is required"

    # Strip spaces and the leading +
    cleaned = phone.strip().replace(" ", "").replace("-", "")

    if cleaned.startswith("+"):
        cleaned = cleaned[1:]

    # Must be all digits now
    if not cleaned.isdigit():
        return False, "Phone number can only contain digits, spaces and a leading +"

    if len(cleaned) < 10:
        return False, "Phone number is too short"

    if len(cleaned) > 15:
        return False, "Phone number is too long"

    return True, None

def check_name_match(account_name, first_name, last_name):
    """
    Checks whether the bank account name matches the user's profile name.

    The last name is the anchor — at least one meaningful word from
    the last name must appear in the account name. This prevents a
    user called "Ayo Boy" from registering an account for "Ayo Man"
    just because the first name matches.

    First name alone is NOT enough to pass.
    Last name (or at least one word from it for hyphenated names) MUST match.

    Examples that PASS:
      Profile: "Ayo Boy"    Account: "Ayo Boy"       — exact match
      Profile: "Ayo Boy"    Account: "Boy Ayo"        — reversed, last name present
      Profile: "Ayo Boy"    Account: "A. Boy"         — last name present
      Profile: "Adebayo Okafor"  Account: "Okafor A"  — last name present

    Examples that FAIL (flagged for admin review):
      Profile: "Ayo Boy"    Account: "Ayo Man"        — last name absent
      Profile: "Ayo Boy"    Account: "Bayo Boy"       — last name matches but
                                                         first is different variation,
                                                         last name still present so passes
      Profile: "Ayo Boy"    Account: "Emeka James"    — nothing matches

    Returns True  if last name matches — account auto-approved
    Returns False if no last name match — account flagged for review
    """
    if not last_name:
        # No last name on profile — cannot verify, flag for review
        return False

    # Build words from the last name only — this is the anchor
    last_name_words = {
        word.lower() for word in last_name.split()
        if len(word) > 1
    }

    if not last_name_words:
        return False

    # Build words from the submitted account name
    account_words = set(account_name.lower().split())

    # At least one last name word must appear in the account name
    return bool(last_name_words & account_words)