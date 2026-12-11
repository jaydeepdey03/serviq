import hashlib
import io
import uuid
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any, Protocol

from pypdf import PdfReader
from pypdf.errors import PyPdfError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import ConflictError, InvalidInputError
from app.db.models import Chunk, Document
from app.llm.base import LLMProvider
from app.rag.chunking import chunk_text

ALLOWED_SUFFIXES = {".md", ".txt", ".pdf"}
EMBED_BATCH = 32


@dataclass(frozen=True)
class RetrievedChunk:
    id: str
    document_id: str
    title: str
    text: str
    score: float


class Retriever(Protocol):
    async def search(self, query: str, k: int) -> list[RetrievedChunk]: ...


def extract_text(filename: str, data: bytes) -> str:
    suffix = PurePath(filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise InvalidInputError(f"unsupported file type; allowed: {sorted(ALLOWED_SUFFIXES)}")
    if suffix == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(data))
            return "\n\n".join(page.extract_text() or "" for page in reader.pages)
        except (PyPdfError, ValueError) as exc:
            raise InvalidInputError("could not read PDF") from exc
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise InvalidInputError("text files must be UTF-8") from exc


class IngestService:
    def __init__(self, session: AsyncSession, llm: LLMProvider, settings: Settings) -> None:
        self._session, self._llm, self._s = session, llm, settings

    async def ingest(self, filename: str, data: bytes) -> Document:
        if len(data) > self._s.max_upload_bytes:
            raise InvalidInputError("file too large")
        text = extract_text(filename, data)
        chunks = chunk_text(text, self._s.chunk_max_chars, self._s.chunk_overlap)
        if not chunks:
            raise InvalidInputError("document contains no text")
        digest = hashlib.sha256(data).hexdigest()
        if await self._session.scalar(select(Document.id).where(Document.sha256 == digest)):
            raise ConflictError("document already ingested")

        vectors: list[list[float]] = []
        for i in range(0, len(chunks), EMBED_BATCH):
            vectors += await self._llm.embed([c.text for c in chunks[i : i + EMBED_BATCH]])

        doc = Document(
            id=uuid.uuid4(), title=PurePath(filename).stem, source=filename, sha256=digest
        )
        self._session.add(doc)
        await self._session.flush()
        for c, vec in zip(chunks, vectors, strict=True):
            self._session.add(
                Chunk(
                    document_id=doc.id,
                    ord=c.ord,
                    text=c.text,
                    embedding=vec,
                    embed_model=self._s.embed_model,
                    meta={"heading": c.heading},
                )
            )
        await self._session.commit()
        return doc


class PgVectorRetriever:
    """Cosine-similarity search over chunks embedded with the *current* embedding model."""

    def __init__(self, session: AsyncSession, llm: LLMProvider, settings: Settings) -> None:
        self._session, self._llm, self._s = session, llm, settings

    async def search(self, query: str, k: int) -> list[RetrievedChunk]:
        [vec] = await self._llm.embed([query])
        distance: Any = Chunk.embedding.cosine_distance(vec).label("distance")
        rows = await self._session.execute(
            select(Chunk, Document.title, distance)
            .join(Document, Document.id == Chunk.document_id)
            .where(Chunk.embed_model == self._s.embed_model)
            .order_by(distance)
            .limit(k)
        )
        return [
            RetrievedChunk(str(c.id), str(c.document_id), title, c.text, 1.0 - float(d))
            for c, title, d in rows.all()
        ]
