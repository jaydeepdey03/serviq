"""Needs Postgres with pgvector and `alembic upgrade head` applied; skipped otherwise.

Run with PG_TEST_URL=postgresql+asyncpg://... and EMBED_DIM=8 (FakeLLM vectors are 8-dim).
"""

import os

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.llm.fake import FakeLLM
from app.rag.service import IngestService, PgVectorRetriever

PG_URL = os.environ.get("PG_TEST_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="PG_TEST_URL not set")


async def test_ingest_and_cosine_retrieval():
    settings = Settings(app_env="dev", embed_dim=8, embed_model="fake-embed")
    llm = FakeLLM()
    engine = create_async_engine(PG_URL)
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            body = b"# Returns\n\nRefunds are available within 30 days of delivery."
            await IngestService(session, llm, settings).ingest("returns-pg-test.md", body)
            hits = await PgVectorRetriever(session, llm, settings).search(
                "Returns\n\nRefunds are available within 30 days of delivery.", 3
            )
        assert hits and hits[0].score > 0.99
    finally:
        await engine.dispose()
