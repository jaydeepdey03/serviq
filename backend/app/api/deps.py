import uuid
from collections.abc import AsyncIterator, Callable

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce.base import OrderService
from app.core.config import Settings
from app.core.errors import ForbiddenError, NotFoundError, UnauthorizedError
from app.core.security import Principal, decode_token
from app.db.models import Conversation
from app.llm.base import LLMProvider
from app.rag.service import Retriever

_bearer = HTTPBearer(auto_error=False)


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_llm(request: Request) -> LLMProvider:
    llm: LLMProvider = request.app.state.llm
    return llm


def get_orders(request: Request) -> OrderService:
    orders: OrderService = request.app.state.orders
    return orders


def get_retriever_factory(request: Request) -> Callable[[AsyncSession], Retriever]:
    factory: Callable[[AsyncSession], Retriever] = request.app.state.retriever_factory
    return factory


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessionmaker() as session:
        yield session


def get_principal(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(get_settings),
) -> Principal:
    if creds is None:
        raise UnauthorizedError("missing bearer token")
    return decode_token(settings, creds.credentials)


def require_roles(*roles: str) -> Callable[[Principal], Principal]:
    def dependency(principal: Principal = Depends(get_principal)) -> Principal:
        if principal.role not in roles:
            raise ForbiddenError("insufficient role")
        return principal

    return dependency


async def load_conversation(
    session: AsyncSession, conversation_id: uuid.UUID, principal: Principal
) -> Conversation:
    """Customers see only their own conversations; staff roles see all."""
    conv = await session.get(Conversation, conversation_id)
    owns = conv is not None and conv.customer_id == principal.subject
    if conv is None or not (owns or principal.role in ("agent", "admin")):
        raise NotFoundError("conversation not found")
    return conv
