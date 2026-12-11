import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.loop import SupportAgent
from app.agent.memory import pending_summary_slice, summarize, to_history
from app.api.deps import (
    get_orders,
    get_principal,
    get_retriever_factory,
    get_session,
    get_settings,
    load_conversation,
)
from app.approvals.service import ApprovalService
from app.commerce.base import OrderService
from app.core.config import Settings
from app.core.errors import BudgetExceededError, ConflictError, ForbiddenError
from app.core.security import Principal
from app.db.models import Conversation, Message
from app.llm.base import LLMProvider
from app.rag.service import Retriever
from app.tools.executor import ToolExecutor
from app.tools.schemas import ToolContext

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/v1/conversations")


class MessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=20_000)  # tighter limit enforced by guardrail


def sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@router.post("", status_code=201)
async def create_conversation(
    principal: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)
) -> dict[str, str]:
    conv = Conversation(customer_id=principal.subject)
    session.add(conv)
    await session.commit()
    return {"id": str(conv.id)}


@router.get("")
async def list_conversations(
    principal: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)
) -> list[dict[str, Any]]:
    query = select(Conversation).order_by(Conversation.created_at.desc())
    if principal.role not in ("agent", "admin"):
        query = query.where(Conversation.customer_id == principal.subject)
    return [
        {
            "id": str(c.id),
            "customer_id": c.customer_id,
            "status": c.status,
            "created_at": c.created_at.isoformat(),
        }
        for c in await session.scalars(query)
    ]


@router.post("/{conversation_id}/close")
async def close_conversation(
    conversation_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
    orders: OrderService = Depends(get_orders),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    conv = await load_conversation(session, conversation_id, principal)
    if conv.status != "closed":
        conv.status = "closed"
        await ApprovalService(session, orders, settings).expire_for_conversation(conv.id)
        await session.commit()
    return {"id": str(conv.id), "status": conv.status}


@router.get("/{conversation_id}")
async def get_conversation(
    conversation_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    conv = await load_conversation(session, conversation_id, principal)
    rows = await session.scalars(
        select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at)
    )
    return {
        "id": str(conv.id),
        "status": conv.status,
        "tokens_used": conv.tokens_used,
        "messages": [{"role": m.role, "content": m.content, "intent": m.intent} for m in rows],
    }


@router.post("/{conversation_id}/messages")
async def post_message(
    conversation_id: uuid.UUID,
    body: MessageIn,
    request: Request,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
    retriever_factory: Callable[[AsyncSession], Retriever] = Depends(get_retriever_factory),
) -> StreamingResponse:
    conv = await load_conversation(session, conversation_id, principal)
    if conv.customer_id != principal.subject:
        raise ForbiddenError("only the conversation owner can post messages")
    if conv.status == "closed":
        raise ConflictError("conversation is closed")
    if conv.tokens_used >= settings.conversation_token_budget:
        raise BudgetExceededError("conversation token budget exhausted")

    stream = _stream_turn(
        request.app.state.sessionmaker,
        request.app.state.llm,
        request.app.state.orders,
        retriever_factory,
        settings,
        conv.id,
        principal.subject,
        body.content,
    )
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def NotFoundErr() -> Exception:  # noqa: N802
    from app.core.errors import NotFoundError

    return NotFoundError("conversation not found")


async def _stream_turn(
    sessionmaker: async_sessionmaker[AsyncSession],
    llm: LLMProvider,
    orders: OrderService,
    retriever_factory: Callable[[AsyncSession], Retriever],
    settings: Settings,
    conversation_id: uuid.UUID,
    customer_id: str,
    content: str,
) -> AsyncIterator[str]:
    async with sessionmaker() as session:
        conv = await session.get(Conversation, conversation_id)
        assert conv is not None
        rows = [
            (m.role, m.content)
            for m in await session.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at)
            )
        ]
        session.add(Message(conversation_id=conversation_id, role="user", content=content))
        await session.commit()

        agent = SupportAgent(
            llm, retriever_factory(session), ToolExecutor(session, orders, settings), settings
        )
        ctx = ToolContext(conversation_id=conversation_id, customer_id=customer_id)
        done: dict[str, Any] | None = None
        try:
            async for ev in agent.run(
                content, to_history(rows, settings.history_window), conv.summary, ctx
            ):
                if ev.type == "done":
                    done = ev.data
                yield sse(ev.type, ev.data)
                if ev.type == "token":
                    # Pace post-guardrail token chunks so ASGI flushes separate SSE frames.
                    await asyncio.sleep(1.0)
        except Exception:
            logger.exception("agent turn failed")
            yield sse("error", {"message": "Something went wrong. Please try again."})
            return

        if done is not None:
            await _persist_turn(session, llm, settings, conv, rows, content, done)


async def _persist_turn(
    session: AsyncSession,
    llm: LLMProvider,
    settings: Settings,
    conv: Conversation,
    rows: list[tuple[str, str]],
    content: str,
    done: dict[str, Any],
) -> None:
    session.add(
        Message(
            conversation_id=conv.id,
            role="assistant",
            content=done["answer"],
            intent=done.get("intent"),
            trace_id=done.get("trace_id"),
        )
    )
    usage = done["usage"]
    conv.tokens_used += usage["prompt_tokens"] + usage["completion_tokens"]
    all_rows = [*rows, ("user", content), ("assistant", done["answer"])]
    old = pending_summary_slice(
        all_rows, settings.history_window, conv.summarized_count, settings.summary_batch
    )
    if old:
        conv.summary, u = await summarize(llm, conv.summary, old)
        conv.tokens_used += u.total
        conv.summarized_count += len(old)
    await session.commit()
