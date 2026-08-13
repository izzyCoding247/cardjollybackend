"""
SSE stream blueprint.

Two routes:
  GET /api/v1/stream/token — JWT-authenticated, issues a 60-second one-time token
  GET /api/v1/stream       — token-authenticated, returns an SSE text/event-stream

Why two separate routes?
  EventSource (the browser SSE API) does not support setting custom request
  headers, so we cannot pass the JWT Authorization header. Instead:
    1. The client calls /stream/token with its normal JWT — gets a short-lived token.
    2. The client opens /stream?token=<token> — EventSource is authenticated
       via the query parameter, which is consumed on first use.
"""

import queue
from flask import Blueprint, Response, request
from flask_jwt_extended import jwt_required, get_jwt_identity

from app.models import User
from app.services.sse_service import subscribe, unsubscribe, create_token, consume_token
from app.utils.responses import success_response, error_response

stream_bp = Blueprint("stream", __name__)


@stream_bp.route("/token", methods=["GET"])
@jwt_required()
def get_sse_token():
    """
    GET /api/v1/stream/token

    Exchange a valid JWT for a short-lived SSE stream token.
    The returned token is valid for 60 seconds and is single-use.
    """
    user = User.query.get(get_jwt_identity())
    if not user:
        return error_response("Unauthorized", 401)

    is_admin_user = user.role in ("admin", "sub_admin")
    token = create_token(str(user.id), is_admin_user)

    return success_response("Token issued", {"token": token})


@stream_bp.route("", methods=["GET"])
def sse_stream():
    """
    GET /api/v1/stream?token=<one-time-token>

    Opens an SSE stream authenticated via the one-time token issued by
    /stream/token. The token is consumed immediately and cannot be reused.

    The client subscribes to:
      - global:all    — rates_updated, trading_paused, trading_resumed
      - user:<id>     — balance, trade status, bonus, referral events (Phase 3+)

    Admin clients additionally subscribe to:
      - admin:all     — pending trade/withdrawal count changes (Phase 4+)

    A ": ping" comment is sent every 15 seconds to keep the connection
    alive through proxies, load balancers, and browsers.
    """
    token = request.args.get("token", "")
    info = consume_token(token)

    if not info:
        return error_response("Invalid or expired token", 401)

    user_id = info["user_id"]
    is_admin_user = info["is_admin"]

    channels = [f"user:{user_id}", "global:all"]
    if is_admin_user:
        channels.append("admin:all")

    def generate():
        q = subscribe(channels)
        try:
            yield ": connected\n\n"
            while True:
                try:
                    payload = q.get(timeout=15)
                    yield f"data: {payload}\n\n"
                except queue.Empty:
                    yield ": ping\n\n"
        finally:
            unsubscribe(channels, q)

    response = Response(generate(), mimetype="text/event-stream")
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Accel-Buffering"] = "no"
    response.headers["Connection"] = "keep-alive"
    return response
