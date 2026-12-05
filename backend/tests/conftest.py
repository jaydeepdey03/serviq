import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.db import models
from app.db.models import Base

# pgvector's Vector type is Postgres-only, so unit tests skip the chunks table.
TABLES = [t for name, t in Base.metadata.tables.items() if name != "chunks"]


@pytest.fixture
def settings() -> Settings:
    return Settings(app_env="dev", embed_dim=8)


@pytest.fixture
async def sessionmaker():
    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=TABLES))
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
async def session(sessionmaker):
    async with sessionmaker() as s:
        conv = models.Conversation(customer_id="cust_alice")
        s.add(conv)
        await s.commit()
        s.conv = conv  # type: ignore[attr-defined]
        yield s  # type: ignore[misc]


AsyncSession  # re-exported for type hints in tests
