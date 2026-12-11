import uuid
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce.base import OrderService
from app.core.config import Settings
from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.core.security import Principal
from app.db.models import Approval, AuditLog, Message, ToolCall, as_utc, utcnow
from app.policies.rules import check_cancellation_eligibility, check_refund_eligibility
from app.tools.schemas import ToolName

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

    async def get_call(self, approval: Approval) -> ToolCall:
        call = await self._session.get(ToolCall, approval.tool_call_id)
        if call is None:
            raise NotFoundError("tool call not found")
        return call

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
            call.result = {
                **(call.result or {}),
                "status": "denied",
                "message": "Approval expired.",
            }
        elif approve:
            outcome_msg = await self._execute(approval, call, reason)
        else:
            approval.status, call.status = "rejected", "denied"
            call.result = {
                **(call.result or {}),
                "status": "denied",
                "message": reason or "Rejected by human reviewer.",
            }

        approval.decided_by, approval.decided_at = actor.subject, self._now()
        approval.reason = outcome_msg
        self._session.add(
            AuditLog(
                actor=actor.subject,
                action=f"approval.{approval.status}",
                entity="approval",
                entity_id=str(approval.id),
                payload={"tool_call_id": str(call.id)},
            )
        )
        self._session.add(
            Message(
                conversation_id=call.conversation_id,
                role="assistant",
                content=_outcome_text(call, approval),
            )
        )
        await self._session.commit()
        return approval

    async def expire_for_conversation(self, conversation_id: uuid.UUID) -> int:
        """Expire still-pending approvals so closing a conversation leaves nothing actionable."""
        rows = await self._session.execute(
            select(Approval, ToolCall)
            .join(ToolCall, ToolCall.id == Approval.tool_call_id)
            .where(ToolCall.conversation_id == conversation_id, Approval.status == "pending")
        )
        count = 0
        for approval, call in rows.all():
            approval.status, call.status = "expired", "denied"
            approval.reason = "conversation closed"
            approval.decided_at = self._now()
            count += 1
        return count

    async def _execute(self, approval: Approval, call: ToolCall, reason: str | None) -> str | None:
        refund = call.name == ToolName.INITIATE_REFUND.value
        order_id = str(call.args["order_id"])
        order = await self._orders.get_order(order_id)
        # Re-check at execution time: state may have changed since the request.
        if order is None:
            eligible = False
        elif refund:
            eligible = check_refund_eligibility(
                order, self._now(), self._s.refund_window_days
            ).eligible
        else:
            eligible = check_cancellation_eligibility(order).eligible
        kind = "refund" if refund else "cancellation"
        if not eligible:
            approval.status, call.status = "rejected", "denied"
            return f"order no longer eligible for {kind}"
        if refund:
            await self._orders.refund_order(order_id, idempotency_key=call.idempotency_key)
        else:
            await self._orders.cancel_order(order_id, idempotency_key=call.idempotency_key)
        approval.status, call.status = "approved", "ok"
        call.result = {
            **(call.result or {}),
            "status": "ok",
            "message": f"{kind.capitalize()} approved and executed.",
        }
        return reason


def _outcome_text(call: ToolCall, approval: Approval) -> str:
    kind = "refund" if call.name == ToolName.INITIATE_REFUND.value else "cancellation"
    order_id = call.args.get("order_id")
    if approval.status == "approved":
        return f"Update: your {kind} request for order {order_id} was approved and completed."
    why = f" Reason: {approval.reason}" if approval.reason else ""
    return (
        f"Update: your {kind} request for order {order_id} "
        f"was not completed ({approval.status}).{why}"
    )
