import uuid
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce.base import OrderService
from app.core.config import Settings
from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.core.security import Principal
from app.db.models import Approval, AuditLog, ToolCall, as_utc, utcnow
from app.policies.rules import check_cancellation_eligibility

APPROVER_ROLES = {"agent", "admin"}


class ApprovalService:
    """Executes sensitive actions only after an authorized human decides."""

    def __init__(
        self,
        session: AsyncSession,
        orders: OrderService,
        settings: Settings,
        now: Callable[[], datetime] = utcnow,
    ) -> None:
        self._session, self._orders, self._s, self._now = session, orders, settings, now

    async def list_pending(self) -> list[Approval]:
        rows = await self._session.scalars(
            select(Approval).where(Approval.status == "pending").order_by(Approval.requested_at)
        )
        return list(rows)

    async def decide(
        self, approval_id: uuid.UUID, actor: Principal, approve: bool, reason: str | None
    ) -> Approval:
        if actor.role not in APPROVER_ROLES:
            raise ForbiddenError("only agents or admins may decide approvals")
        approval = await self._session.get(Approval, approval_id)
        if approval is None:
            raise NotFoundError("approval not found")
        if approval.status != "pending":
            raise ConflictError(f"approval already {approval.status}")
        call = await self._session.get(ToolCall, approval.tool_call_id)
        assert call is not None

        outcome_msg = reason
        if as_utc(approval.expires_at) < self._now():
            approval.status, call.status, outcome_msg = "expired", "denied", "approval expired"
        elif approve:
            outcome_msg = await self._execute_cancellation(approval, call, reason)
        else:
            approval.status, call.status = "rejected", "denied"

        approval.decided_by, approval.decided_at = actor.subject, self._now()
        approval.reason = outcome_msg
        self._session.add(AuditLog(
            actor=actor.subject, action=f"approval.{approval.status}", entity="approval",
            entity_id=str(approval.id), payload={"tool_call_id": str(call.id)}))
        await self._session.commit()
        return approval

    async def _execute_cancellation(
        self, approval: Approval, call: ToolCall, reason: str | None
    ) -> str | None:
        order_id = str(call.args["order_id"])
        order = await self._orders.get_order(order_id)
        # Re-check at execution time: state may have changed since the request.
        if order is None or not check_cancellation_eligibility(order).eligible:
            approval.status, call.status = "rejected", "denied"
            return "order no longer eligible for cancellation"
        await self._orders.cancel_order(order_id, idempotency_key=call.idempotency_key)
        approval.status, call.status = "approved", "ok"
        call.result = {**(call.result or {}), "status": "ok",
                       "message": "Cancellation approved and executed."}
        return reason
