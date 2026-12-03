"""Security middleware helpers: HMAC session tokens, strict origin checks, rate limiting, magic-byte validation."""

from __future__ import annotations

import hashlib
import hmac
import time
import uuid
from collections import defaultdict, deque
from threading import Lock
from typing import Optional
from urllib.parse import urlparse

from fastapi import Header, HTTPException, Request, status

from app.config import Settings, get_settings

SESSION_COOKIE_NAME = "squat_app_session"


def _sign(payload: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def create_session_token(settings: Settings) -> tuple[str, str, int]:
    """Generate a signed ephemeral session token (session_id.exp.sig)."""
    session_id = uuid.uuid4().hex
    exp = int(time.time()) + settings.session_ttl_sec
    payload = f"{session_id}.{exp}"
    sig = _sign(payload, settings.session_secret)
    return f"{payload}.{sig}", session_id, exp


def verify_session_token(token: str, settings: Settings) -> str:
    """Validate HMAC signature and expiration, returning session_id."""
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session token format.")
    session_id, exp_str, sig = parts
    try:
        exp = int(exp_str)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed session expiry.") from exc
    if exp < int(time.time()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired. Refresh the page.")
    expected_sig = _sign(f"{session_id}.{exp_str}", settings.session_secret)
    if not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session signature.")
    return session_id


def _extract_origin_from_url(url_value: str) -> str:
    parsed = urlparse(url_value)
    if not parsed.scheme or not parsed.netloc:
        return ""
    return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")


def verify_request_origin(request: Request, settings: Settings, require_header: bool = True) -> None:
    """Reject requests from untrusted Origin/Referer headers or non-browser scripts without valid origin."""
    allowed = set(settings.allowed_origins)
    # Also trust the request's own host origin when running single-origin behind a reverse proxy
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme or "http"
    if host:
        allowed.add(f"{proto}://{host}".rstrip("/"))

    origin = (request.headers.get("origin") or "").rstrip("/")
    referer_origin = _extract_origin_from_url(request.headers.get("referer") or "")
    candidate = origin or referer_origin

    if not candidate:
        if require_header:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Missing Origin/Referer header. Direct API access outside the application is blocked.",
            )
        return

    if candidate not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Origin '{candidate}' is not permitted.",
        )


def require_authenticated_session(
    request: Request,
    x_app_session: Optional[str] = Header(default=None),
    token: Optional[str] = None,
) -> str:
    """Authenticate session from header, HttpOnly cookie, or SSE query token, plus Origin check."""
    settings = get_settings()
    is_write = request.method in {"POST", "PUT", "PATCH", "DELETE"}
    verify_request_origin(request, settings, require_header=is_write)

    raw_token = x_app_session or request.cookies.get(SESSION_COOKIE_NAME) or token
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing application session token.",
        )
    return verify_session_token(raw_token, settings)


class SlidingWindowRateLimiter:
    """Simple thread-safe sliding-window rate limiter keyed by client IP / session."""

    def __init__(self, max_requests: int, window_sec: int) -> None:
        self.max_requests = max_requests
        self.window_sec = window_sec
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_sec
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded. Please wait a minute before uploading another video.",
                )
            bucket.append(now)


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def validate_video_magic_bytes(header: bytes) -> str:
    """Verify container signature (MP4/MOV ISOBMFF ftyp or WebM EBML) from leading bytes."""
    if len(header) >= 12 and header[4:8] == b"ftyp":
        brand = header[8:12]
        if brand == b"qt  ":
            return "mov"
        return "mp4"
    if len(header) >= 4 and header[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Unsupported or corrupted video file signature. Allowed formats: MP4, MOV, WebM.",
    )
