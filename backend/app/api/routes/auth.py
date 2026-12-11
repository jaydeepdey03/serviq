from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_principal, get_session, get_settings
from app.auth.service import AuthService
from app.core.config import Settings
from app.core.errors import ForbiddenError
from app.core.security import Principal

router = APIRouter(prefix="/v1/auth")


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=256)


def _token_response(token: str, settings: Settings) -> dict[str, Any]:
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": settings.token_ttl_minutes * 60,
    }


@router.post("/register", status_code=201)
async def register(
    body: Credentials,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Self-service signup creates customers only; staff accounts come from the CLI."""
    if not settings.allow_self_registration:
        raise ForbiddenError("self-registration is disabled")
    service = AuthService(session, settings)
    await service.register(body.email, body.password)
    return _token_response(await service.login(body.email, body.password), settings)


@router.post("/login")
async def login(
    body: Credentials,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    token = await AuthService(session, settings).login(body.email, body.password)
    return _token_response(token, settings)


@router.get("/me")
async def me(principal: Principal = Depends(get_principal)) -> dict[str, str]:
    return {"subject": principal.subject, "role": principal.role}
