# UPDATED — Phase 5.2 (revised)
# Removed: category field from all endpoints.
# GiftcardType now only has name, image_url, is_active.
#
# Endpoints:
#   Gift Card Types (brands):
#     GET    /api/v1/admin/giftcard-types
#     POST   /api/v1/admin/giftcard-types
#     PATCH  /api/v1/admin/giftcard-types/<id>
#     DELETE /api/v1/admin/giftcard-types/<id>
#
#   Gift Card Rates:
#     GET    /api/v1/admin/giftcard-rates
#     POST   /api/v1/admin/giftcard-rates
#     PATCH  /api/v1/admin/giftcard-rates/<id>
#     DELETE /api/v1/admin/giftcard-rates/<id>

import uuid
from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity

from app.extensions import db
from app.models import GiftcardType, GiftcardRate, PlatformSettings, User
from app.utils.responses import (
    success_response,
    error_response,
    validation_error_response,
    server_error_response,
)

giftcard_types_bp = Blueprint(
    "admin_giftcard_types",
    __name__,
    url_prefix="/api/v1/admin"
)

VALID_CARD_TYPES = ("ecode", "physical")


# ─── Helpers ──────────────────────────────────────────────────────────────────

def is_admin(user):
    """Returns True if the user has admin or sub_admin role."""
    return user.role in ("admin", "sub_admin")


def get_platform_margin():
    """Returns the default margin percentage from PlatformSettings."""
    settings = PlatformSettings.get_settings()
    return float(settings.default_margin_percentage)


# ─── Validation ───────────────────────────────────────────────────────────────

def validate_giftcard_type(data, existing_id=None):
    """
    Validates POST/PATCH body for a gift card type.
    existing_id is passed on PATCH to allow the name to stay the same.
    Returns (is_valid, errors_dict).
    """
    errors = {}

    name = data.get("name", "").strip()

    if not name:
        errors["name"] = "Card brand name is required"
    elif len(name) > 100:
        errors["name"] = "Name must be 100 characters or less"
    else:
        # Uniqueness check — skip own row on PATCH
        query = GiftcardType.query.filter(
            db.func.lower(GiftcardType.name) == name.lower()
        )
        if existing_id:
            query = query.filter(GiftcardType.id != existing_id)
        if query.first():
            errors["name"] = f"A card brand named '{name}' already exists"

    return len(errors) == 0, errors


def validate_giftcard_rate(data, existing_id=None):
    """
    Validates POST/PATCH body for a gift card rate.
    existing_id is passed on PATCH to allow the same combo to stay.
    Returns (is_valid, errors_dict).
    """
    errors = {}

    giftcard_type_id = data.get("giftcard_type_id", "").strip()
    currency = data.get("currency", "").strip().upper()
    country = data.get("country", "").strip()
    card_type = data.get("card_type", "").strip().lower()
    market_rate = data.get("market_rate_per_unit")
    fx_rate = data.get("fx_rate_to_usd")
    margin = data.get("margin_percentage")
    min_val = data.get("min_value")
    max_val = data.get("max_value")
    denominations = data.get("available_denominations")

    # giftcard_type_id — required on POST, optional on PATCH
    if "giftcard_type_id" in data:
        if not giftcard_type_id:
            errors["giftcard_type_id"] = "Card brand is required"
        else:
            if not GiftcardType.query.get(giftcard_type_id):
                errors["giftcard_type_id"] = "Card brand not found"

    # currency
    if "currency" in data:
        if not currency:
            errors["currency"] = "Currency is required (e.g. USD, AUD, GBP)"
        elif len(currency) > 10:
            errors["currency"] = "Currency must be 10 characters or less"

    # country
    if "country" in data:
        if not country:
            errors["country"] = "Country is required"
        elif len(country) > 100:
            errors["country"] = "Country must be 100 characters or less"

    # card_type
    if "card_type" in data:
        if card_type not in VALID_CARD_TYPES:
            errors["card_type"] = "card_type must be 'ecode' or 'physical'"

    # market_rate_per_unit
    if "market_rate_per_unit" in data:
        try:
            if float(market_rate) <= 0:
                errors["market_rate_per_unit"] = (
                    "Market rate must be greater than 0"
                )
        except (TypeError, ValueError):
            errors["market_rate_per_unit"] = (
                "Market rate must be a valid number"
            )

    # fx_rate_to_usd
    if "fx_rate_to_usd" in data:
        try:
            if float(fx_rate) <= 0:
                errors["fx_rate_to_usd"] = "FX rate must be greater than 0"
        except (TypeError, ValueError):
            errors["fx_rate_to_usd"] = "FX rate must be a valid number"

    # margin_percentage — optional but must be valid if provided
    if margin is not None:
        try:
            m = float(margin)
            if not (0 <= m <= 100):
                errors["margin_percentage"] = (
                    "Margin must be between 0 and 100"
                )
        except (TypeError, ValueError):
            errors["margin_percentage"] = "Margin must be a valid number"

    # min_value
    if min_val is not None:
        try:
            if float(min_val) <= 0:
                errors["min_value"] = "Min value must be greater than 0"
        except (TypeError, ValueError):
            errors["min_value"] = "Min value must be a valid number"

    # max_value
    if max_val is not None:
        try:
            max_f = float(max_val)
            min_f = float(min_val) if min_val is not None else 1.0
            if max_f <= 0:
                errors["max_value"] = "Max value must be greater than 0"
            elif max_f <= min_f:
                errors["max_value"] = (
                    "Max value must be greater than min value"
                )
        except (TypeError, ValueError):
            errors["max_value"] = "Max value must be a valid number"

    # available_denominations — optional comma-separated numbers
    if denominations is not None and denominations != "":
        try:
            parts = [d.strip() for d in str(denominations).split(",")]
            for p in parts:
                if float(p) <= 0:
                    raise ValueError
        except (TypeError, ValueError):
            errors["available_denominations"] = (
                "Denominations must be comma-separated positive numbers "
                "e.g. '25,50,100'"
            )

    # Uniqueness check — only when all four combo fields are present
    combo_fields = {"giftcard_type_id", "currency", "country", "card_type"}
    if combo_fields.issubset(data.keys()) and not errors:
        query = GiftcardRate.query.filter_by(
            giftcard_type_id=giftcard_type_id,
            currency=currency,
            country=country,
            card_type=card_type,
        )
        if existing_id:
            query = query.filter(GiftcardRate.id != existing_id)
        if query.first():
            errors["combination"] = (
                f"A rate for {currency} {card_type} in {country} "
                "already exists for this brand"
            )

    return len(errors) == 0, errors


# ==============================================================================
# GIFT CARD TYPES (BRANDS)
# ==============================================================================

@giftcard_types_bp.route("/giftcard-types", methods=["GET"])
@jwt_required()
def list_giftcard_types():
    """
    GET /api/v1/admin/giftcard-types
    Returns all card brands (active + inactive).

    Query params:
      ?include_rates=true  — include full rate details (default false)
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        include_rates = (
            request.args.get("include_rates", "false").lower() == "true"
        )

        types = GiftcardType.query.order_by(GiftcardType.name.asc()).all()

        platform_default = get_platform_margin()

        type_ids = [gt.id for gt in types]
        all_rates = (
            GiftcardRate.query.filter(
                GiftcardRate.giftcard_type_id.in_(type_ids)
            ).all()
            if type_ids else []
        )

        from collections import defaultdict
        rates_by_type = defaultdict(list)
        for r in all_rates:
            rates_by_type[r.giftcard_type_id].append(r)

        result = []
        for gt in types:
            gt_rates = rates_by_type[gt.id]
            data = gt.to_dict(include_rates=False)
            if include_rates:
                data["rates"] = [
                    r.to_dict(platform_default=platform_default, admin=True)
                    for r in gt_rates
                ]
            data["total_rates"] = len(gt_rates)
            data["active_rates"] = sum(1 for r in gt_rates if r.is_active)
            result.append(data)

        return success_response(
            "Gift card types fetched",
            {"types": result, "total": len(result)}
        )

    except Exception:
        return server_error_response()


@giftcard_types_bp.route("/giftcard-types", methods=["POST"])
@jwt_required()
def create_giftcard_type():
    """
    POST /api/v1/admin/giftcard-types
    Creates a new gift card brand with an optional logo upload
    in a single request.

    Content-Type: multipart/form-data
    Body:
      name    string  required  e.g. "Apple"
      image   file    optional  JPEG, PNG or WebP, max 5MB

    Why multipart/form-data instead of JSON:
      JSON cannot carry binary file data. Using form-data lets
      the admin send the brand name and logo image together in
      one request instead of two separate calls.

    What happens if image is provided:
      1. Name is validated first — if name fails, we stop early
         before wasting a Cloudinary upload on a bad request
      2. Image is validated (type and size)
      3. Brand is saved to the database with a generated UUID
      4. Image is uploaded to Cloudinary using that UUID as public_id
      5. image_url is saved back to the brand record
      6. Full brand data is returned including the image_url

    What happens if no image is provided:
      Brand is created with image_url = null.
      Admin can upload the logo later via
      PATCH /api/v1/admin/giftcard-types/<id>/image
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        # Read name from form data (not JSON — this is multipart)
        name = request.form.get("name", "").strip()
        trade_terms = request.form.get("trade_terms", "").strip() or None

        # Validate name first before touching Cloudinary
        is_valid, errors = validate_giftcard_type({"name": name})
        if not is_valid:
            return validation_error_response(errors)

        # Generate the ID now so we can use it as the Cloudinary public_id
        type_id = str(uuid.uuid4())
        image_url = None

        # Handle optional image upload
        file = request.files.get("image")
        if file and file.filename != "":
            from app.services.cloudinary_service import (
                validate_image_file,
                upload_giftcard_type_image as cloudinary_upload,
            )

            is_valid_file, file_error = validate_image_file(file)
            if not is_valid_file:
                return error_response(file_error, 400)

            url, public_id, upload_error = cloudinary_upload(file, type_id)
            if upload_error:
                return error_response(
                    f"Image upload failed: {upload_error}", 500
                )
            image_url = url

        # Save brand to database
        gt = GiftcardType(
            id=type_id,
            name=name,
            image_url=image_url,
            trade_terms=trade_terms,
        )
        db.session.add(gt)
        db.session.commit()

        return success_response(
            f"'{name}' added successfully",
            {"type": gt.to_dict(include_rates=False)},
            201
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@giftcard_types_bp.route(
    "/giftcard-types/<string:type_id>", methods=["PATCH"]
)
@jwt_required()
def update_giftcard_type(type_id):
    """
    PATCH /api/v1/admin/giftcard-types/<id>
    Edit name, image_url or is_active.
    Only fields sent in the body are updated.

    Body (all optional):
      name       string
      image_url  string  (send empty string "" to clear it)
      is_active  bool
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        gt = GiftcardType.query.get(type_id)
        if not gt:
            return error_response("Card brand not found", 404)

        data = request.get_json() or {}
        if not data:
            return error_response("No fields provided to update", 400)

        # Only validate name if it is being changed
        if "name" in data:
            is_valid, errors = validate_giftcard_type(
                {"name": data["name"]}, existing_id=type_id
            )
            if not is_valid:
                return validation_error_response(errors)
            gt.name = data["name"].strip()

        if "image_url" in data:
            # Empty string clears the image
            gt.image_url = data["image_url"].strip() or None

        if "is_active" in data:
            if not isinstance(data["is_active"], bool):
                return error_response("is_active must be true or false", 400)
            gt.is_active = data["is_active"]

        if "trade_terms" in data:
            # Empty string clears the trade terms
            gt.trade_terms = data["trade_terms"].strip() or None

        db.session.commit()

        return success_response(
            f"'{gt.name}' updated successfully",
            {"type": gt.to_dict(include_rates=False)}
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@giftcard_types_bp.route(
    "/giftcard-types/<string:type_id>/image", methods=["PATCH"]
)
@jwt_required()
def upload_giftcard_type_image(type_id):
    """
    PATCH /api/v1/admin/giftcard-types/<id>/image
    Uploads or replaces the brand logo for a gift card type.

    Content-Type: multipart/form-data
    Body:
      image   file   required   JPEG, PNG or WebP, max 5MB

    What happens:
      1. Validates the file locally (type and size)
      2. Uploads to Cloudinary at rocketstrade/giftcard_types/<type_id>
      3. Overwrites any existing logo for this brand automatically
      4. Saves the returned Cloudinary URL to giftcard_type.image_url
      5. Returns the updated type with the new image_url

    Why overwrite=True on Cloudinary:
      Each brand gets exactly one image slot identified by type_id.
      Uploading a new logo replaces the old one in the same slot
      so no orphaned images build up in Cloudinary over time.
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        gt = GiftcardType.query.get(type_id)
        if not gt:
            return error_response("Card brand not found", 404)

        # Get the uploaded file from the multipart form
        file = request.files.get("image")

        # Validate before hitting Cloudinary
        from app.services.cloudinary_service import (
            validate_image_file,
            upload_giftcard_type_image as cloudinary_upload,
        )

        is_valid, error_msg = validate_image_file(file)
        if not is_valid:
            return error_response(error_msg, 400)

        # Upload to Cloudinary
        url, public_id, upload_error = cloudinary_upload(file, type_id)
        if upload_error:
            return error_response(
                f"Image upload failed: {upload_error}", 500
            )

        # Save the Cloudinary URL to the database
        gt.image_url = url
        db.session.commit()

        return success_response(
            f"Logo uploaded for '{gt.name}'",
            {
                "type": gt.to_dict(include_rates=False),
            }
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@giftcard_types_bp.route(
    "/giftcard-types/<string:type_id>", methods=["DELETE"]
)
@jwt_required()
def delete_giftcard_type(type_id):
    """
    DELETE /api/v1/admin/giftcard-types/<id>
    Deletes a card brand and ALL its rates (cascade).

    Blocked if any approved/completed transactions exist
    for this brand. Admin should deactivate instead.
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        gt = GiftcardType.query.get(type_id)
        if not gt:
            return error_response("Card brand not found", 404)

        # Safety check — block if live transaction history exists
        from app.models import Transaction, GiftcardRate
        live_count = Transaction.query.join(
            GiftcardRate, Transaction.giftcard_rate_id == GiftcardRate.id
        ).filter(
            GiftcardRate.giftcard_type_id == type_id,
            Transaction.status.in_(["approved", "completed"])
        ).count()

        if live_count > 0:
            return error_response(
                f"Cannot delete '{gt.name}' — {live_count} approved or "
                "completed transaction(s) are linked to this brand. "
                "Deactivate it instead.",
                409
            )

        name = gt.name
        db.session.delete(gt)
        db.session.commit()

        return success_response(
            f"'{name}' and all its rates have been deleted"
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


# ==============================================================================
# GIFT CARD RATES
# ==============================================================================

@giftcard_types_bp.route("/giftcard-rates", methods=["GET"])
@jwt_required()
def list_giftcard_rates():
    """
    GET /api/v1/admin/giftcard-rates
    Returns all rates (active + inactive) with admin view.

    Query params:
      ?giftcard_type_id=xxx  — filter by one brand (optional)
      ?active_only=true      — only active rates (default false)
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        type_id_filter = request.args.get("giftcard_type_id")
        active_only = (
            request.args.get("active_only", "false").lower() == "true"
        )

        query = GiftcardRate.query

        if type_id_filter:
            if not GiftcardType.query.get(type_id_filter):
                return error_response("Card brand not found", 404)
            query = query.filter_by(giftcard_type_id=type_id_filter)

        if active_only:
            query = query.filter_by(is_active=True)

        rates = query.order_by(
            GiftcardRate.giftcard_type_id.asc(),
            GiftcardRate.currency.asc(),
            GiftcardRate.card_type.asc()
        ).all()

        platform_default = get_platform_margin()

        return success_response(
            "Gift card rates fetched",
            {
                "rates": [
                    r.to_dict(platform_default=platform_default, admin=True)
                    for r in rates
                ],
                "total": len(rates)
            }
        )

    except Exception:
        return server_error_response()


@giftcard_types_bp.route("/giftcard-rates", methods=["POST"])
@jwt_required()
def create_giftcard_rate():
    """
    POST /api/v1/admin/giftcard-rates
    Creates a new rate row for a brand+country+currency+card_type combo.

    Body:
      giftcard_type_id       string   required
      currency               string   required  e.g. "USD"
      country                string   required  e.g. "United States"
      country_flag           string   optional  e.g. "🇺🇸"
      card_type              string   required  "ecode" or "physical"
      market_rate_per_unit   number   required  e.g. 1000
      fx_rate_to_usd         number   required  e.g. 1.0 for USD, 0.65 for AUD
      margin_percentage      number   optional  overrides platform default
      available_denominations string  optional  e.g. "25,50,100"
      min_value              number   optional  default 1.00
      max_value              number   optional
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        data = request.get_json() or {}

        required = [
            "giftcard_type_id",
            "currency",
            "country",
            "card_type",
            "market_rate_per_unit",
            "fx_rate_to_usd",
        ]
        missing = [f for f in required if f not in data]
        if missing:
            return validation_error_response(
                {f: "This field is required" for f in missing}
            )

        is_valid, errors = validate_giftcard_rate(data)
        if not is_valid:
            return validation_error_response(errors)

        currency = data["currency"].strip().upper()
        country = data["country"].strip()
        card_type = data["card_type"].strip().lower()

        denominations = None
        if data.get("available_denominations"):
            parts = [
                d.strip()
                for d in str(data["available_denominations"]).split(",")
            ]
            denominations = ",".join(parts)

        rate = GiftcardRate(
            id=str(uuid.uuid4()),
            giftcard_type_id=data["giftcard_type_id"].strip(),
            currency=currency,
            country=country,
            country_flag=data.get("country_flag", "").strip() or None,
            card_type=card_type,
            market_rate_per_unit=float(data["market_rate_per_unit"]),
            fx_rate_to_usd=float(data["fx_rate_to_usd"]),
            margin_percentage=(
                float(data["margin_percentage"])
                if data.get("margin_percentage") is not None
                else None
            ),
            available_denominations=denominations,
            min_value=float(data.get("min_value", 1.00)),
            max_value=(
                float(data["max_value"])
                if data.get("max_value") is not None
                else None
            ),
        )

        db.session.add(rate)
        db.session.commit()

        from app.services.sse_service import broadcast_all
        broadcast_all("rates_updated", {"category": "giftcard"})

        platform_default = get_platform_margin()

        return success_response(
            "Rate added successfully",
            {
                "rate": rate.to_dict(
                    platform_default=platform_default,
                    admin=True
                )
            },
            201
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@giftcard_types_bp.route("/giftcard-rates/bulk", methods=["POST"])
@jwt_required()
def create_giftcard_rates_bulk():
    """
    POST /api/v1/admin/giftcard-rates/bulk
    Creates multiple rates for one brand in a single transaction.

    Body:
      giftcard_type_id  string  required
      rates             array   required  (at least 1 item)
        Each item:
          country        string  required
          currency       string  required
          country_flag   string  optional
          fx_rate_to_usd number  required
          ecode_rate     number  optional  — creates ecode row if > 0
          physical_rate  number  optional  — creates physical row if > 0
          margin_percentage number optional

    Duplicate combos (brand+country+currency+card_type) are skipped silently.
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        data = request.get_json() or {}

        giftcard_type_id = data.get("giftcard_type_id", "").strip()
        if not giftcard_type_id:
            return validation_error_response(
                {"giftcard_type_id": "Required"}
            )

        gt = GiftcardType.query.get(giftcard_type_id)
        if not gt:
            return error_response("Card brand not found", 404)

        rows = data.get("rates", [])
        if not isinstance(rows, list) or not rows:
            return validation_error_response(
                {"rates": "At least one rate row is required"}
            )

        created = []
        skipped = 0

        for row in rows:
            country = str(row.get("country", "")).strip()
            currency = str(row.get("currency", "")).strip().upper()
            flag = str(row.get("country_flag", "")).strip() or None

            if not country or not currency:
                continue

            try:
                fx = float(row.get("fx_rate_to_usd", 1.0))
                if fx <= 0:
                    fx = 1.0
            except (TypeError, ValueError):
                fx = 1.0

            margin = row.get("margin_percentage")
            if margin is not None:
                try:
                    margin = float(margin)
                except (TypeError, ValueError):
                    margin = None

            try:
                min_val = float(row.get("min_value", 10.0))
                if min_val <= 0:
                    min_val = 10.0
            except (TypeError, ValueError):
                min_val = 10.0

            for card_type, rate_key in (
                ("ecode", "ecode_rate"),
                ("physical", "physical_rate"),
            ):
                raw = row.get(rate_key)
                if raw is None:
                    continue
                try:
                    rate_val = float(raw)
                    if rate_val <= 0:
                        continue
                except (TypeError, ValueError):
                    continue

                existing = GiftcardRate.query.filter_by(
                    giftcard_type_id=giftcard_type_id,
                    currency=currency,
                    country=country,
                    card_type=card_type,
                ).first()

                if existing:
                    skipped += 1
                    continue

                rate_obj = GiftcardRate(
                    id=str(uuid.uuid4()),
                    giftcard_type_id=giftcard_type_id,
                    currency=currency,
                    country=country,
                    country_flag=flag,
                    card_type=card_type,
                    market_rate_per_unit=rate_val,
                    fx_rate_to_usd=fx,
                    margin_percentage=margin,
                    min_value=min_val,
                )
                db.session.add(rate_obj)
                created.append(rate_obj)

        if not created and skipped == 0:
            return validation_error_response(
                {"rates": "No valid rates found to create"}
            )

        db.session.commit()

        from app.services.sse_service import broadcast_all
        broadcast_all("rates_updated", {"category": "giftcard"})

        platform_default = get_platform_margin()
        msg = f"{len(created)} rate(s) created"
        if skipped:
            msg += f", {skipped} skipped (already exist)"

        return success_response(
            msg,
            {
                "created": len(created),
                "skipped": skipped,
                "rates": [
                    r.to_dict(platform_default=platform_default, admin=True)
                    for r in created
                ],
            },
            201,
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@giftcard_types_bp.route(
    "/giftcard-rates/<string:rate_id>", methods=["PATCH"]
)
@jwt_required()
def update_giftcard_rate(rate_id):
    """
    PATCH /api/v1/admin/giftcard-rates/<id>
    Update any field on a rate. Only sent fields are changed.

    Body (all optional):
      market_rate_per_unit    number
      fx_rate_to_usd          number
      margin_percentage       number  (send null to clear override)
      currency                string
      country                 string
      country_flag            string
      card_type               string
      available_denominations string
      min_value               number
      max_value               number
      is_active               bool
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        rate = GiftcardRate.query.get(rate_id)
        if not rate:
            return error_response("Rate not found", 404)

        data = request.get_json() or {}
        if not data:
            return error_response("No fields provided to update", 400)

        is_valid, errors = validate_giftcard_rate(data, existing_id=rate_id)
        if not is_valid:
            return validation_error_response(errors)

        if "market_rate_per_unit" in data:
            rate.previous_market_rate_per_unit = rate.market_rate_per_unit
            rate.market_rate_per_unit = float(data["market_rate_per_unit"])

        if "fx_rate_to_usd" in data:
            rate.fx_rate_to_usd = float(data["fx_rate_to_usd"])

        if "margin_percentage" in data:
            # null clears the override → falls back to platform default
            rate.margin_percentage = (
                float(data["margin_percentage"])
                if data["margin_percentage"] is not None
                else None
            )

        if "currency" in data:
            rate.currency = data["currency"].strip().upper()

        if "country" in data:
            rate.country = data["country"].strip()

        if "country_flag" in data:
            rate.country_flag = data["country_flag"].strip() or None

        if "card_type" in data:
            rate.card_type = data["card_type"].strip().lower()

        if "available_denominations" in data:
            val = data["available_denominations"]
            if val:
                parts = [d.strip() for d in str(val).split(",")]
                rate.available_denominations = ",".join(parts)
            else:
                rate.available_denominations = None

        if "min_value" in data:
            rate.min_value = float(data["min_value"])

        if "max_value" in data:
            rate.max_value = (
                float(data["max_value"])
                if data["max_value"] is not None
                else None
            )

        if "is_active" in data:
            if not isinstance(data["is_active"], bool):
                return error_response("is_active must be true or false", 400)
            rate.is_active = data["is_active"]

        db.session.commit()

        from app.services.sse_service import broadcast_all
        broadcast_all("rates_updated", {"category": "giftcard"})

        platform_default = get_platform_margin()

        return success_response(
            "Rate updated successfully",
            {
                "rate": rate.to_dict(
                    platform_default=platform_default,
                    admin=True
                )
            }
        )

    except Exception:
        db.session.rollback()
        return server_error_response()


@giftcard_types_bp.route(
    "/giftcard-rates/<string:rate_id>", methods=["DELETE"]
)
@jwt_required()
def delete_giftcard_rate(rate_id):
    """
    DELETE /api/v1/admin/giftcard-rates/<id>
    Deletes a single rate row.

    Blocked if any approved/completed transactions used this rate.
    Admin should deactivate instead.
    """
    try:
        user = User.query.get(get_jwt_identity())
        if not user or not is_admin(user):
            return error_response("Admin access required", 403)

        rate = GiftcardRate.query.get(rate_id)
        if not rate:
            return error_response("Rate not found", 404)

        from app.models import Transaction
        live_count = Transaction.query.filter(
            Transaction.giftcard_rate_id == rate_id,
            Transaction.status.in_(["approved", "completed"])
        ).count()

        if live_count > 0:
            return error_response(
                f"Cannot delete this rate — {live_count} approved or "
                "completed transaction(s) used it. Deactivate it instead.",
                409
            )

        description = (
            f"{rate.currency} {rate.card_type} rate for {rate.country}"
        )

        db.session.delete(rate)
        db.session.commit()

        return success_response(f"{description} deleted successfully")

    except Exception:
        db.session.rollback()
        return server_error_response()