import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt

from app.config import get_settings


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=256 * 1024 * 1024)
    return f"scrypt${salt.hex()}${key.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, salt, expected = encoded.split("$")
        if algorithm != "scrypt":
            return False
        key = hashlib.scrypt(
            password.encode(),
            salt=bytes.fromhex(salt),
            n=2**17,
            r=8,
            p=1,
            maxmem=256 * 1024 * 1024,
        )
        return hmac.compare_digest(key, bytes.fromhex(expected))
    except (ValueError, TypeError):
        return False


# Apply the same password work for unknown accounts.
DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(32))


def create_access_token(user_id: uuid.UUID, version: int) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(user_id),
            "ver": version,
            "iat": now,
            "nbf": now,
            "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
            "iss": "metor",
            "aud": "metor-api",
        },
        settings.secret_key.get_secret_value(),
        algorithm="HS256",
    )


def decode_access_token(token: str) -> tuple[uuid.UUID, int]:
    claims = jwt.decode(
        token,
        get_settings().secret_key.get_secret_value(),
        algorithms=["HS256"],
        issuer="metor",
        audience="metor-api",
        options={"require": ["sub", "ver", "exp", "iat", "nbf", "iss", "aud"]},
    )
    if type(claims["ver"]) is not int:
        raise ValueError("Invalid token version")
    return uuid.UUID(claims["sub"]), claims["ver"]
