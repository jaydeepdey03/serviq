import asyncio
import re
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import ConflictError, InvalidInputError, UnauthorizedError
from app.core.passwords import DUMMY_HASH, hash_password, verify_password
from app.core.security import ROLES, Principal, create_token
from app.db.models import AuditLog, User

_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$")


def normalize_email(email: str) -> str:
    email = email.strip().lower()
    if len(email) > 254 or not _EMAIL.match(email):
        raise InvalidInputError("invalid email address")
    return email


def principal_for(user: User) -> Principal:
    """Customers act as their commerce customer_id; staff act as their user id."""
    return Principal(subject=user.customer_id or str(user.id), role=user.role)


class AuthService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._session, self._s = session, settings

    async def create_user(
        self, email: str, password: str, role: str = "customer", customer_id: str | None = None
    ) -> User:
        """Used by self-registration (customer only) and by the CLI (any role)."""
        if role not in ROLES:
            raise InvalidInputError(f"role must be one of {list(ROLES)}")
        if len(password) < self._s.password_min_length:
            raise InvalidInputError(
                f"password must be at least {self._s.password_min_length} characters"
            )
        email = normalize_email(email)
        if role == "customer" and customer_id is None:
            customer_id = f"cust_{uuid.uuid4().hex[:12]}"
        if role != "customer":
            customer_id = None
        user = User(
            email=email,
            password_hash=await asyncio.to_thread(hash_password, password),
            role=role,
            customer_id=customer_id,
        )
        self._session.add(user)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("email or customer id already registered") from exc
        self._session.add(
            AuditLog(
                actor=str(user.id),
                action="user.create",
                entity="user",
                entity_id=str(user.id),
                payload={"role": role},
            )
        )
        await self._session.commit()
        return user

    async def register(self, email: str, password: str) -> User:
        return await self.create_user(email, password, role="customer")

    async def login(self, email: str, password: str) -> str:
        user = await self._session.scalar(select(User).where(User.email == email.strip().lower()))
        stored = user.password_hash if user else DUMMY_HASH
        valid = await asyncio.to_thread(verify_password, password, stored)
        if user is None or not valid or not user.is_active:
            raise UnauthorizedError("invalid credentials")
        return create_token(self._s, principal_for(user).subject, user.role)
