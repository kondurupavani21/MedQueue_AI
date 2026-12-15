"""Security utilities: password hashing, verification, and JWT helpers."""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import bcrypt
import jwt

from app.core.config import settings


# Claims controlled by this module or by JWT validation must not be supplied
# through the caller-provided custom claims dictionary.
_RESERVED_JWT_CLAIMS = {
    "sub",
    "exp",
    "iat",
    "nbf",
    "iss",
    "aud",
    "jti",
}


def get_password_hash(password: str) -> str:
    """Hash a password securely using bcrypt."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(
        password.encode("utf-8"),
        salt,
    ).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against a stored bcrypt hash."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except (TypeError, ValueError, AttributeError):
        return False


def create_access_token(
    subject: str,
    claims: Optional[Dict[str, Any]] = None,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Generate a signed JWT without allowing custom claims to override JWT controls."""
    if not isinstance(subject, str) or not subject.strip():
        raise ValueError("JWT subject must be a non-empty string.")

    if expires_delta is not None and expires_delta.total_seconds() <= 0:
        raise ValueError("JWT expiration duration must be positive.")

    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )

    custom_claims = claims or {}
    if not isinstance(custom_claims, dict):
        raise TypeError("JWT claims must be provided as a dictionary.")

    overridden_claims = _RESERVED_JWT_CLAIMS.intersection(custom_claims)
    if overridden_claims:
        names = ", ".join(sorted(overridden_claims))
        raise ValueError(f"Custom JWT claims cannot override reserved claims: {names}")

    to_encode: Dict[str, Any] = {
        "sub": subject.strip(),
        "iat": now,
        "exp": expire,
    }
    to_encode.update(custom_claims)

    return jwt.encode(
        to_encode,
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """Decode and validate a JWT access token."""
    if not isinstance(token, str) or not token.strip():
        return None

    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
        if not isinstance(payload, dict):
            return None
        if not isinstance(payload.get("sub"), str) or not payload["sub"].strip():
            return None
        return payload
    except (jwt.PyJWTError, TypeError, ValueError):
        return None
