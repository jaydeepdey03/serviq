from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.routes import approvals, auth, conversations, documents, system
from app.commerce.base import MockOrderService, OrderService
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import make_engine, make_sessionmaker
from app.llm.base import LLMProvider
from app.llm.openai_compat import OpenAICompatProvider
from app.obs.tracing import setup_tracing
from app.rag.service import PgVectorRetriever, Retriever


def create_app(
    settings: Settings | None = None,
    *,
    llm: LLMProvider | None = None,
    orders: OrderService | None = None,
    sessionmaker: async_sessionmaker[AsyncSession] | None = None,
    retriever_factory: Callable[[AsyncSession], Retriever] | None = None,
) -> FastAPI:
    """App factory. Dependencies are injectable so tests need no network or Postgres."""
    settings = settings or get_settings()
    setup_tracing(settings)
    engine = None if sessionmaker else make_engine(settings.database_url)
    sm = sessionmaker or make_sessionmaker(engine)  # type: ignore[arg-type]
    provider = llm or OpenAICompatProvider(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        yield
        if engine is not None:
            await engine.dispose()

    app = FastAPI(title="Support Agent", lifespan=lifespan)
    app.state.settings = settings
    app.state.sessionmaker = sm
    app.state.llm = provider
    app.state.orders = orders or MockOrderService()
    app.state.retriever_factory = retriever_factory or (
        lambda session: PgVectorRetriever(session, provider, settings)
    )

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            media_type="application/problem+json",
            content={
                "type": "about:blank",
                "title": exc.code,
                "status": exc.status_code,
                "detail": exc.detail,
            },
        )

    for router in (
        system.router,
        auth.router,
        conversations.router,
        documents.router,
        approvals.router,
    ):
        app.include_router(router)
    return app
