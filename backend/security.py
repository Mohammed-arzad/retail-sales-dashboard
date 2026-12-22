"""Password hashing (bcrypt) and JWT helpers. No secrets are hardcoded here."""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from .config import get_settings

settings = get_settings()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:  # malformed hash or >72-byte password
        return False


# A real bcrypt hash used to keep login timing similar when the e-mail does not exist.
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def create_access_token(user_id: int, role: str, expires_delta: timedelta) -> tuple[str, str, datetime]:
    """Returns (jwt, jti, expires_at). The jti is stored in user_sessions so tokens can be revoked."""
    jti = str(uuid.uuid4())
    expires_at = utcnow() + expires_delta
    payload = {"sub": str(user_id), "role": role, "jti": jti, "iat": utcnow(), "exp": expires_at}
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm), jti, expires_at


def decode_access_token(token: str) -> dict:
    """Raises jwt.PyJWTError on a bad/expired token."""
    return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm],
                      options={"require": ["exp", "sub", "jti"]})


def new_reset_token() -> tuple[str, str]:
    """Returns (raw token to e-mail, sha256 hash to store)."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
