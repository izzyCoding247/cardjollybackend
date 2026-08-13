"""
SSE (Server-Sent Events) publish/subscribe service.

Architecture:
  Each connected client subscribes to one or more named channels and receives
  a single queue.Queue. Events published to any of those channels land in that
  queue and are streamed to the client.

  Channels used:
    global:all     — every connected user and admin (rate changes, announcements)
    admin:all      — every connected admin (new trades, new withdrawals)
    user:<id>      — one specific user (balance, trade status, notifications)

Redis mode (REDIS_URL is set):
  All publish() calls go through Redis pub/sub so events reach clients
  connected to ANY gunicorn worker, not just the one that raised the event.
  Tokens are stored in Redis with a 60-second TTL — a token issued by worker A
  can be consumed by worker B.

In-memory fallback (REDIS_URL not set):
  Events and tokens are stored in-process. This works for single-worker
  development but does NOT work in a multi-worker production deployment.
"""

import json
import os
import queue
import secrets
import threading
import time

# ─── Redis setup ──────────────────────────────────────────────────────────────

_REDIS_URL = os.environ.get("REDIS_URL") or os.environ.get("CELERY_BROKER_URL")
_redis = None
_USE_REDIS = False

if _REDIS_URL:
    try:
        import redis as _redis_lib
        # decode_responses=True → we work with str everywhere, not bytes
        _redis = _redis_lib.from_url(_REDIS_URL, decode_responses=True)
        _redis.ping()          # fail fast if Redis is unreachable at startup
        _USE_REDIS = True
    except Exception as _e:
        print(f"[SSE] Redis unavailable ({_e}), falling back to in-memory mode")
        _redis = None

# ─── Local queue registry (one per worker process) ────────────────────────────

_ch_lock = threading.Lock()
_channels: dict = {}   # channel_name -> list[queue.Queue]


def subscribe(channels: list) -> queue.Queue:
    """
    Subscribe a new queue to all given channels.
    Returns the single queue that will receive events from every channel.
    """
    q: queue.Queue = queue.Queue(maxsize=100)
    with _ch_lock:
        for ch in channels:
            if ch not in _channels:
                _channels[ch] = []
            _channels[ch].append(q)
    return q


def unsubscribe(channels: list, q: queue.Queue) -> None:
    """Remove q from all given channels. Called on client disconnect."""
    with _ch_lock:
        for ch in channels:
            if ch in _channels:
                try:
                    _channels[ch].remove(q)
                except ValueError:
                    pass
                if not _channels[ch]:
                    del _channels[ch]


def _deliver_local(channel: str, payload: str) -> None:
    """Put a serialized payload into every local queue subscribed to channel."""
    with _ch_lock:
        queues = list(_channels.get(channel, []))
    for q in queues:
        try:
            q.put_nowait(payload)
        except queue.Full:
            # Slow consumer — drop rather than block the caller.
            pass


def publish(channel: str, event_type: str, data: dict) -> None:
    """
    Send one event to every subscriber of `channel`.

    In Redis mode the message is published on the Redis 'sse' channel.
    The background listener thread picks it up and calls _deliver_local(),
    which routes to the correct in-process queues on EVERY worker.

    In in-memory mode we call _deliver_local() directly.
    """
    payload = json.dumps({"type": event_type, "data": data})
    if _USE_REDIS:
        try:
            envelope = json.dumps({"channel": channel, "payload": payload})
            _redis.publish("sse", envelope)
            return
        except Exception as e:
            print(f"[SSE] Redis publish failed ({e}), delivering locally")
    # In-memory fallback (or Redis failure fallback)
    _deliver_local(channel, payload)


def broadcast_all(event_type: str, data: dict) -> None:
    """Publish to global:all — reaches every connected client."""
    publish("global:all", event_type, data)


def broadcast_admin(event_type: str, data: dict) -> None:
    """Publish to admin:all — reaches only connected admin sessions."""
    publish("admin:all", event_type, data)


def publish_to_user(user_id: str, event_type: str, data: dict) -> None:
    """Publish a private event to one specific user."""
    publish(f"user:{user_id}", event_type, data)


# ─── Redis subscriber thread ───────────────────────────────────────────────────

def _redis_listener() -> None:
    """
    Background daemon thread (one per worker process).

    Subscribes to the Redis 'sse' channel and routes incoming envelopes
    to the correct local queues. Reconnects automatically on errors.
    """
    while True:
        try:
            pubsub = _redis.pubsub()
            pubsub.subscribe("sse")
            for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                try:
                    envelope = json.loads(message["data"])
                    _deliver_local(envelope["channel"], envelope["payload"])
                except Exception:
                    pass
        except Exception as e:
            print(f"[SSE] Redis listener error ({e}), reconnecting in 2s...")
            time.sleep(2)


if _USE_REDIS:
    _listener_thread = threading.Thread(
        target=_redis_listener,
        daemon=True,
        name="sse-redis-listener",
    )
    _listener_thread.start()


# ─── Token store ──────────────────────────────────────────────────────────────
#
# Redis mode  : tokens stored as Redis keys with 60s TTL.
#               A token issued by worker A can be consumed by worker B.
# In-memory   : tokens stored in a dict per worker. Works only in single-worker
#               setups — do NOT use with multiple gunicorn workers.

_TOKEN_TTL = 60  # seconds

# In-memory fallback store
_tk_lock = threading.Lock()
_tokens: dict = {}   # token -> {"user_id", "is_admin", "expires_at"}


def create_token(user_id: str, is_admin: bool) -> str:
    """
    Generate a 60-second single-use token for SSE authentication.

    EventSource does not support custom request headers, so we cannot
    pass the JWT directly. The client exchanges its JWT for this short-lived
    opaque token and passes it as a query parameter to the stream endpoint.
    """
    token = secrets.token_urlsafe(32)
    if _USE_REDIS:
        try:
            value = json.dumps({"user_id": user_id, "is_admin": is_admin})
            _redis.setex(f"sse_token:{token}", _TOKEN_TTL, value)
            return token
        except Exception as e:
            print(f"[SSE] Redis token store failed ({e}), using in-memory")
    # In-memory fallback
    with _tk_lock:
        _tokens[token] = {
            "user_id": user_id,
            "is_admin": is_admin,
            "expires_at": time.time() + _TOKEN_TTL,
        }
        _purge_expired_tokens()
    return token


def consume_token(token: str):
    """
    Consume a one-time token. Returns the token payload or None.
    The token is deleted immediately — it cannot be reused.
    """
    if _USE_REDIS:
        try:
            key = f"sse_token:{token}"
            # Atomic GET + DEL via pipeline to prevent double-consume
            pipe = _redis.pipeline()
            pipe.get(key)
            pipe.delete(key)
            raw, _ = pipe.execute()
            if raw:
                return json.loads(raw)
            return None
        except Exception as e:
            print(f"[SSE] Redis token consume failed ({e}), trying in-memory")
    # In-memory fallback
    with _tk_lock:
        info = _tokens.pop(token, None)
    if not info or time.time() > info["expires_at"]:
        return None
    return info


def _purge_expired_tokens() -> None:
    """Remove stale in-memory tokens. Must be called while _tk_lock is held."""
    now = time.time()
    stale = [t for t, v in _tokens.items() if now > v["expires_at"]]
    for t in stale:
        del _tokens[t]
