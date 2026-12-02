import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
from jose import JWTError, jwt

from app.core.config import settings

# bcrypt's underlying algorithm ignores bytes past 72 — reject longer passwords
# up front instead of silently truncating them.
MAX_PASSWORD_BYTES = 72

# Name of the HttpOnly cookie auth.py sets on login/register. A browser
# client can't read this cookie from JS (that's the point - see deps.py),
# so it's set and cleared only by the backend, never by the dashboard.
ACCESS_TOKEN_COOKIE_NAME = "access_token"

PASSWORD_RESET_TOKEN_EXPIRE_MINUTES = 30


def hash_password(password: str) -> str:
    encoded = password.encode("utf-8")
    if len(encoded) > MAX_PASSWORD_BYTES:
        raise ValueError(f"Password must be at most {MAX_PASSWORD_BYTES} bytes")
    return bcrypt.hashpw(encoded, bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str | None) -> bool:
    # A Google-only account (see api/auth.py's /google endpoint) has no
    # password at all - hashed_password is None, not an empty hash - so a
    # password login attempt against it must fail cleanly instead of
    # crashing on None.encode().
    if hashed_password is None:
        return False
    encoded = plain_password.encode("utf-8")
    if len(encoded) > MAX_PASSWORD_BYTES:
        return False
    return bcrypt.checkpw(encoded, hashed_password.encode("utf-8"))


def create_access_token(subject: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {"sub": subject, "exp": expire}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> str | None:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        return payload.get("sub")
    except JWTError:
        return None


def generate_password_reset_token() -> str:
    # The raw token goes in the emailed link and is never stored - only its
    # hash is (see hash_reset_token), same reasoning as a password. 32 random
    # bytes, URL-safe, is not brute-forceable before the 30-minute expiry.
    return secrets.token_urlsafe(32)


def hash_reset_token(token: str) -> str:
    # Plain sha256, not bcrypt: this hashes a high-entropy random token, not
    # a human-chosen password, so there's no offline-guessing risk to defend
    # against with a slow hash - a fast, deterministic digest is enough to
    # look the token up by its hash and is simpler than bcrypt's salt dance.
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def reset_token_expiry() -> datetime:
    return datetime.now(timezone.utc) + timedelta(minutes=PASSWORD_RESET_TOKEN_EXPIRE_MINUTES)
