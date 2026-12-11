import uuid
from typing import Any

from fastapi import APIRouter, Depends, UploadFile
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_llm, get_session, get_settings, require_roles
from app.core.config import Settings
from app.core.errors import NotFoundError
from app.core.security import Principal
from app.db.models import AuditLog, Document
from app.llm.base import LLMProvider
from app.rag.service import IngestService

router = APIRouter(prefix="/v1/documents")
admin_only = require_roles("admin")


@router.post("", status_code=201)
async def upload_document(
    file: UploadFile,
    principal: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
    llm: LLMProvider = Depends(get_llm),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    data = await file.read(settings.max_upload_bytes + 1)
    doc = await IngestService(session, llm, settings).ingest(file.filename or "upload.txt", data)
    session.add(
        AuditLog(
            actor=principal.subject,
            action="document.ingest",
            entity="document",
            entity_id=str(doc.id),
            payload={"title": doc.title},
        )
    )
    await session.commit()
    return {"id": str(doc.id), "title": doc.title}


@router.get("")
async def list_documents(
    _: Principal = Depends(admin_only), session: AsyncSession = Depends(get_session)
) -> list[dict[str, Any]]:
    rows = await session.scalars(select(Document).order_by(Document.created_at))
    return [{"id": str(d.id), "title": d.title, "source": d.source} for d in rows]


@router.delete("/{document_id}", status_code=204)
async def delete_document(
    document_id: uuid.UUID,
    principal: Principal = Depends(admin_only),
    session: AsyncSession = Depends(get_session),
) -> None:
    if await session.get(Document, document_id) is None:
        raise NotFoundError("document not found")
    await session.execute(delete(Document).where(Document.id == document_id))
    session.add(
        AuditLog(
            actor=principal.subject,
            action="document.delete",
            entity="document",
            entity_id=str(document_id),
        )
    )
    await session.commit()
