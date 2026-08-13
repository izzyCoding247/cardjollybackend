from flask import jsonify


def success_response(message, data=None, status_code=200):
    """
    Standard success response.

    Use for any request that completed successfully.

    Examples:
        return success_response("Login successful", {"user": user.to_dict(), "token": token})
        return success_response("Trade submitted successfully", {"transaction": t.to_dict()}, 201)
        return success_response("Profile updated")
    """
    response = {
        "status": "success",
        "message": message,
    }

    if data is not None:
        response["data"] = data

    return jsonify(response), status_code


def error_response(message, errors=None, status_code=400):
    """
    Standard error response.

    Use for validation errors, business logic failures,
    and anything that went wrong but was handled gracefully.

    errors can be:
      - None          → no extra detail needed
      - A string      → single error message
      - A dict        → field-level validation errors
                        e.g. {"email": "Already taken", "username": "Too short"}
      - A list        → multiple error messages

    Examples:
        return error_response("Invalid credentials", status_code=401)
        return error_response("Validation failed", {"email": "Already in use"})
        return error_response("Trade not found", status_code=404)
        return error_response("Insufficient balance", status_code=422)
    """
    response = {
        "status": "error",
        "message": message,
    }

    if errors is not None:
        response["errors"] = errors

    return jsonify(response), status_code


def validation_error_response(errors):
    """
    Shortcut for 422 field-level validation errors.

    Use when request body is missing required fields
    or fields fail validation rules.

    errors should be a dict of field → error message.

    Examples:
        return validation_error_response({
            "email": "This field is required",
            "password": "Must be at least 8 characters"
        })
    """
    return jsonify({
        "status": "error",
        "message": "Validation failed",
        "errors": errors
    }), 422


def not_found_response(resource="Resource"):
    """
    Shortcut for 404 errors.

    Examples:
        return not_found_response("Transaction")
        return not_found_response("User")
        return not_found_response("Gift card rate")
    """
    return jsonify({
        "status": "error",
        "message": f"{resource} not found",
    }), 404


def unauthorized_response(message="Unauthorized. Please log in."):
    """
    Shortcut for 401 errors.

    Examples:
        return unauthorized_response()
        return unauthorized_response("Your session has expired. Please log in again.")
    """
    return jsonify({
        "status": "error",
        "message": message,
    }), 401


def forbidden_response(message="You do not have permission to perform this action."):
    """
    Shortcut for 403 errors.

    Use when the user IS authenticated but doesn't have
    the right role or ownership to do what they're trying to do.

    Examples:
        return forbidden_response()
        return forbidden_response("Admin access required.")
    """
    return jsonify({
        "status": "error",
        "message": message,
    }), 403


def server_error_response(message="An unexpected error occurred. Please try again."):
    """
    Shortcut for 500 errors.

    Use in except blocks when something crashed unexpectedly.
    Always pair this with a db.session.rollback() call before
    returning it so the database doesn't get left in a broken state.

    Example:
        try:
            db.session.add(transaction)
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return server_error_response()
    """
    return jsonify({
        "status": "error",
        "message": message,
    }), 500


def paginated_response(message, items, total, page, per_page, data=None):
    """
    Standard response for any paginated list endpoint.

    items     — the serialized list (e.g. [t.to_dict() for t in transactions])
    total     — total records across all pages
    page      — current page number (1-indexed)
    per_page  — how many items per page
    data      — any additional key/value pairs to include alongside the list

    The frontend can use total + per_page to calculate total_pages:
        total_pages = Math.ceil(total / per_page)

    Example:
        transactions = Transaction.query.paginate(page=page, per_page=20)
        return paginated_response(
            "Transactions retrieved",
            items=[t.to_dict() for t in transactions.items],
            total=transactions.total,
            page=transactions.page,
            per_page=transactions.per_page
        )
    """
    response = {
        "status": "success",
        "message": message,
        "data": {
            "items": items,
            "pagination": {
                "total": total,
                "page": page,
                "per_page": per_page,
                "total_pages": (
                    (total + per_page - 1) // per_page if per_page > 0 else 0
                ),
                "has_next": (page * per_page) < total,
                "has_prev": page > 1,
            }
        }
    }

    if data:
        response["data"].update(data)

    return jsonify(response), 200