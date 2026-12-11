from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from app.core.config import Settings
from app.core.errors import UnauthorizedError

ROLES = ("customer", "agent", "admin")


@dataclass(frozen=True)
class Principal:
    """Authenticated caller. `subject` is the customer id for customers."""

    subject: str
    role: str


def create_token(settings: Settings, subject: str, role: str) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": subject,
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.token_ttl_minutes),
    }
    return jwt.encode(
        payload, settings.jwt_secret.get_secret_value(), algorithm=settings.jwt_algorithm
    )


def decode_token(settings: Settings, token: str) -> Principal:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise UnauthorizedError("invalid or expired token") from exc
    role = claims.get("role")
    if role not in ROLES:
        raise UnauthorizedError("invalid role claim")
    return Principal(subject=str(claims["sub"]), role=role)
