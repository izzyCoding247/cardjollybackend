import cloudinary
import cloudinary.uploader

from flask import current_app


# Allowed image MIME types for any upload on this platform
ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp", "image/jpg"}

# Max file size — 5MB in bytes
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024


def validate_image_file(file):
    """
    Validates an uploaded file before sending it to Cloudinary.

    Checks:
      - File was actually provided
      - File has a name (not empty submission)
      - MIME type is jpeg, png or webp
      - File size does not exceed 5MB

    Returns (is_valid, error_message)
    """
    if not file:
        return False, "No file provided"

    if file.filename == "":
        return False, "No file selected"

    mime_type = file.content_type
    if mime_type not in ALLOWED_MIME_TYPES:
        return False, "Only JPEG, PNG and WebP images are accepted"

    file.seek(0, 2)
    file_size = file.tell()
    file.seek(0)

    if file_size > MAX_FILE_SIZE_BYTES:
        return False, "Image must be 5MB or smaller"

    return True, None


def upload_avatar(file, user_id):
    """
    Uploads a user avatar image to Cloudinary.
    Stored at: rocketstrade/avatars/<user_id>
    Returns (url, public_id, error_message)
    """
    try:
        result = cloudinary.uploader.upload(
            file,
            folder="rocketstrade/avatars",
            public_id=user_id,
            overwrite=True,
            transformation=[
                {
                    "width": 400,
                    "height": 400,
                    "crop": "fill",
                    "gravity": "face",
                    "format": "webp",
                    "quality": "auto"
                }
            ]
        )
        return result["secure_url"], result["public_id"], None
    except Exception as e:
        return None, None, str(e)


# ADDED — Phase 5.2
def upload_giftcard_type_image(file, type_id):
    """
    Uploads a gift card brand logo to Cloudinary.
    Stored at: rocketstrade/giftcard_types/<type_id>
    200x200 center crop webp.
    Returns (url, public_id, error_message)
    """
    try:
        result = cloudinary.uploader.upload(
            file,
            folder="rocketstrade/giftcard_types",
            public_id=type_id,
            overwrite=True,
            transformation=[
                {
                    "width": 200,
                    "height": 200,
                    "crop": "fill",
                    "gravity": "center",
                    "format": "webp",
                    "quality": "auto"
                }
            ]
        )
        return result["secure_url"], result["public_id"], None
    except Exception as e:
        return None, None, str(e)


# ADDED — Phase 5.3
def upload_bank_category_logo(file, category_id):
    """
    Uploads a bank category platform logo to Cloudinary.
    Stored at: rocketstrade/bank_categories/logos/<category_id>
    200x200 center crop webp.
    Returns (url, public_id, error_message)
    """
    try:
        result = cloudinary.uploader.upload(
            file,
            folder="rocketstrade/bank_categories/logos",
            public_id=category_id,
            overwrite=True,
            transformation=[
                {
                    "width": 200,
                    "height": 200,
                    "crop": "fill",
                    "gravity": "center",
                    "format": "webp",
                    "quality": "auto"
                }
            ]
        )
        return result["secure_url"], result["public_id"], None
    except Exception as e:
        return None, None, str(e)


# ADDED — Phase 5.3
def upload_bank_category_qr(file, category_id):
    """
    Uploads a bank category QR code image to Cloudinary.
    Stored at: rocketstrade/bank_categories/qr_codes/<category_id>
    600x600 fit (not fill) — preserves the full QR code for scanning.
    Returns (url, public_id, error_message)
    """
    try:
        result = cloudinary.uploader.upload(
            file,
            folder="rocketstrade/bank_categories/qr_codes",
            public_id=category_id,
            overwrite=True,
            transformation=[
                {
                    "width": 600,
                    "height": 600,
                    "crop": "fit",
                    "format": "webp",
                    "quality": "auto"
                }
            ]
        )
        return result["secure_url"], result["public_id"], None
    except Exception as e:
        return None, None, str(e)


# ADDED — Multi-account support
def upload_bank_category_account_qr(file, account_id):
    """
    Uploads a QR code for a specific bank category account to Cloudinary.
    Stored at: rocketstrade/bank_categories/account_qr_codes/<account_id>
    600x600 fit — preserves the full QR code for scanning.
    Returns (url, public_id, error_message)
    """
    try:
        result = cloudinary.uploader.upload(
            file,
            folder="rocketstrade/bank_categories/account_qr_codes",
            public_id=account_id,
            overwrite=True,
            transformation=[
                {
                    "width": 600,
                    "height": 600,
                    "crop": "fit",
                    "format": "webp",
                    "quality": "auto"
                }
            ]
        )
        return result["secure_url"], result["public_id"], None
    except Exception as e:
        return None, None, str(e)


# ADDED — Phase 5.4
def upload_crypto_wallet_logo(file, wallet_id):
    """
    Uploads a crypto wallet logo to Cloudinary.
    e.g. Bitcoin logo, USDT logo, Ethereum logo.
    Shown to the user on the sell-crypto page alongside the wallet address.

    Stored at: rocketstrade/crypto_wallets/logos/<wallet_id>
    200x200 center crop webp — same dimensions as bank category logos.
    Returns (url, public_id, error_message)
    """
    try:
        result = cloudinary.uploader.upload(
            file,
            folder="rocketstrade/crypto_wallets/logos",
            public_id=wallet_id,
            overwrite=True,
            transformation=[
                {
                    "width": 200,
                    "height": 200,
                    "crop": "fill",
                    "gravity": "center",
                    "format": "webp",
                    "quality": "auto"
                }
            ]
        )
        return result["secure_url"], result["public_id"], None
    except Exception as e:
        return None, None, str(e)


# ADDED — Phase 5.4
def upload_crypto_wallet_qr(file, wallet_id):
    """
    Uploads a crypto wallet QR code image to Cloudinary.
    Shown to the user so they can scan to send crypto to the correct address.

    Stored at: rocketstrade/crypto_wallets/qr_codes/<wallet_id>
    600x600 fit (not fill) — preserves full QR code for scanning.
    Same approach as bank category QR codes.
    Returns (url, public_id, error_message)
    """
    try:
        result = cloudinary.uploader.upload(
            file,
            folder="rocketstrade/crypto_wallets/qr_codes",
            public_id=wallet_id,
            overwrite=True,
            transformation=[
                {
                    "width": 600,
                    "height": 600,
                    "crop": "fit",
                    "format": "webp",
                    "quality": "auto"
                }
            ]
        )
        return result["secure_url"], result["public_id"], None
    except Exception as e:
        return None, None, str(e)


def upload_transaction_image(file, transaction_id, index=0):
    """
    Uploads a card image or crypto payment screenshot.
    Multiple images per transaction supported — index differentiates them.
    Returns (url, public_id, error_message)
    """
    try:
        public_id = f"{transaction_id}_{index}"
        result = cloudinary.uploader.upload(
            file,
            folder="rocketstrade/transactions",
            public_id=public_id,
            overwrite=True,
            transformation=[{"quality": "auto", "fetch_format": "auto"}]
        )
        return result["secure_url"], result["public_id"], None
    except Exception as e:
        return None, None, str(e)


def upload_rte_image(file, user_id):
    """
    Uploads an image inserted into a Rich Text Editor field.
    Used by the FAQ answer editor and Site Settings legal pages.

    Stored at: rocketstrade/rte/<user_id>/<timestamp>
    No fixed dimensions — images are displayed inline in content,
    so we preserve original proportions and just optimise quality.
    Max width 1200px to prevent enormous images being embedded.
    Returns (url, public_id, error_message)
    """
    import time
    try:
        public_id = f"{user_id}_{int(time.time())}"
        result = cloudinary.uploader.upload(
            file,
            folder="rocketstrade/rte",
            public_id=public_id,
            overwrite=False,
            transformation=[
                {
                    "width": 1200,
                    "crop": "limit",
                    "quality": "auto",
                    "fetch_format": "auto",
                }
            ]
        )
        return result["secure_url"], result["public_id"], None
    except Exception as e:
        return None, None, str(e)


def delete_image(public_id):
    """
    Deletes an image from Cloudinary by its public_id.
    Returns (success, error_message)
    """
    try:
        result = cloudinary.uploader.destroy(public_id)
        if result.get("result") == "ok":
            return True, None
        return False, "Image not found or already deleted"
    except Exception as e:
        return False, str(e)