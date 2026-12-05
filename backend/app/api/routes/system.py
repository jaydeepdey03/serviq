from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session, get_settings
from app.core.config import Settings
from app.core.errors import ForbiddenError
from app.core.security import ROLES, create_token

router = APIRouter()


@router.get("/healthz")
async def healthz(session: AsyncSession = Depends(get_session)) -> dict[str, str]:
    await session.execute(text("SELECT 1"))
    return {"status": "ok"}


class DevTokenIn(BaseModel):
    subject: str
    role: str = "customer"


@router.post("/v1/dev/token")
async def dev_token(body: DevTokenIn, settings: Settings = Depends(get_settings)) -> dict[str, str]:
    """Development-only token minting; disabled unless APP_ENV=dev."""
    if settings.app_env != "dev" or body.role not in ROLES:
        raise ForbiddenError("not available")
    return {"access_token": create_token(settings, body.subject, body.role)}
