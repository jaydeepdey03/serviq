import uuid
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_orders, get_principal, get_session, get_settings, require_roles
from app.approvals.service import ApprovalService
from app.commerce.base import OrderService
from app.core.config import Settings
from app.core.security import Principal
from app.db.models import Approval, ToolCall

router = APIRouter(prefix="/v1/approvals")
staff_only = require_roles("agent", "admin")


class DecisionIn(BaseModel):
    approve: bool
    reason: str | None = Field(default=None, max_length=500)


def _view(a: Approval, call: ToolCall) -> dict[str, Any]:
    return {
        "id": str(a.id),
        "tool_call_id": str(a.tool_call_id),
        "action": call.name,
        "args": call.args,
        "status": a.status,
        "requested_at": a.requested_at.isoformat(),
        "expires_at": a.expires_at.isoformat(),
        "decided_by": a.decided_by,
        "reason": a.reason,
    }


def _service(session: AsyncSession, orders: OrderService, settings: Settings) -> ApprovalService:
    return ApprovalService(session, orders, settings)


@router.get("")
async def list_pending(
    _: Principal = Depends(staff_only),
    session: AsyncSession = Depends(get_session),
    orders: OrderService = Depends(get_orders),
    settings: Settings = Depends(get_settings),
) -> list[dict[str, Any]]:
    svc = _service(session, orders, settings)
    return [_view(a, await svc.get_call(a)) for a in await svc.list_pending()]


@router.post("/{approval_id}/decision")
async def decide(
    approval_id: uuid.UUID,
    body: DecisionIn,
    principal: Principal = Depends(get_principal),  # role re-checked inside the service
    session: AsyncSession = Depends(get_session),
    orders: OrderService = Depends(get_orders),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    svc = _service(session, orders, settings)
    approval = await svc.decide(approval_id, principal, body.approve, body.reason)
    return _view(approval, await svc.get_call(approval))
