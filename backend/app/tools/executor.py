import asyncio
import hashlib
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.commerce.base import Order, OrderService
from app.core.config import Settings
from app.db.models import Approval, AuditLog, Ticket, ToolCall, utcnow
from app.obs.tracing import span
from app.policies.rules import check_cancellation_eligibility, check_refund_eligibility
from app.tools.schemas import (
    CancellationArgs,
    CancellationResult,
    DeliveryResult,
    OrderArgs,
    OrderResult,
    RefundArgs,
    RefundRequestResult,
    RefundResult,
    TicketArgs,
    TicketResult,
    ToolContext,
    ToolName,
    ToolOutcome,
    ToolStatus,
)

logger = logging.getLogger(__name__)
Handler = Callable[[ToolContext, BaseModel, ToolCall], Awaitable[ToolOutcome]]


@dataclass(frozen=True)
class ToolSpec:
    name: ToolName
    description: str
    args_model: type[BaseModel]
    idempotent: bool  # deduplicated per conversation+args; read-only tools always re-run


SPECS: dict[str, ToolSpec] = {
    s.name.value: s
    for s in [
        ToolSpec(ToolName.GET_ORDER, "Get order details for the customer.", OrderArgs, False),
        ToolSpec(ToolName.CHECK_DELIVERY, "Get delivery/tracking info.", OrderArgs, False),
        ToolSpec(
            ToolName.CHECK_REFUND_ELIGIBILITY,
            "Deterministic refund eligibility check.",
            OrderArgs,
            False,
        ),
        ToolSpec(
            ToolName.INITIATE_CANCELLATION,
            "Request order cancellation. Requires human approval; not executed immediately.",
            CancellationArgs,
            True,
        ),
        ToolSpec(
            ToolName.INITIATE_REFUND,
            "Request a full refund for a delivered order. Requires human approval; "
            "not executed immediately.",
            RefundArgs,
            True,
        ),
        ToolSpec(ToolName.CREATE_TICKET, "Create a support ticket for a human.", TicketArgs, True),
    ]
}


def idempotency_key(conversation_id: uuid.UUID, name: str, args: BaseModel) -> str:
    canonical = json.dumps(args.model_dump(mode="json"), sort_keys=True)
    return hashlib.sha256(f"{conversation_id}|{name}|{canonical}".encode()).hexdigest()


class ToolExecutor:
    """Runs LLM-requested tools. All authorization lives here, never in prompts."""

    def __init__(
        self,
        session: AsyncSession,
        orders: OrderService,
        settings: Settings,
        now: Callable[[], datetime] = utcnow,
    ) -> None:
        self._session, self._orders, self._s, self._now = session, orders, settings, now
        self._handlers: dict[str, Handler] = {
            ToolName.GET_ORDER: self._get_order,
            ToolName.CHECK_DELIVERY: self._check_delivery,
            ToolName.CHECK_REFUND_ELIGIBILITY: self._check_refund,
            ToolName.INITIATE_CANCELLATION: self._initiate_cancellation,
            ToolName.INITIATE_REFUND: self._initiate_refund,
            ToolName.CREATE_TICKET: self._create_ticket,
        }

    def describe(self) -> str:
        lines = []
        for spec in SPECS.values():
            fields = ", ".join(spec.args_model.model_fields)
            lines.append(f"- {spec.name.value}({fields}): {spec.description}")
        return "\n".join(lines)

    async def execute(
        self, ctx: ToolContext, name: str, raw_args: dict[str, object]
    ) -> ToolOutcome:
        spec = SPECS.get(name)
        if spec is None:
            return ToolOutcome(tool=name, status=ToolStatus.ERROR, message="unknown tool")
        try:
            args = spec.args_model.model_validate(raw_args)
        except ValidationError as exc:
            fields = sorted({str(e["loc"][0]) for e in exc.errors() if e["loc"]})
            return ToolOutcome(
                tool=name, status=ToolStatus.ERROR, message=f"invalid arguments: {fields}"
            )

        key = (
            idempotency_key(ctx.conversation_id, name, args)
            if spec.idempotent
            else uuid.uuid4().hex
        )
        if spec.idempotent:
            key, prior = await self._resolve_idempotent_key(key)
            if prior is not None:
                return prior

        call = ToolCall(
            conversation_id=ctx.conversation_id,
            name=name,
            args=args.model_dump(mode="json"),
            status="running",
            idempotency_key=key,
        )
        self._session.add(call)
        try:
            await self._session.flush()
        except IntegrityError:  # concurrent duplicate request
            await self._session.rollback()
            prior = await self._existing(key)
            if prior:
                return prior
            raise

        started = time.perf_counter()
        try:
            with span(f"tool.{name}", ctx.otel_ctx, **{"tool.name": name}):
                outcome = await asyncio.wait_for(
                    self._handlers[name](ctx, args, call), self._s.tool_timeout_s
                )
        except TimeoutError:
            outcome = ToolOutcome(tool=name, status=ToolStatus.ERROR, message="tool timed out")
        except Exception:
            logger.exception("tool %s failed", name)
            outcome = ToolOutcome(tool=name, status=ToolStatus.ERROR, message="internal tool error")

        call.result = outcome.model_dump(mode="json")
        call.status = outcome.status.value
        call.latency_ms = int((time.perf_counter() - started) * 1000)
        self._session.add(
            AuditLog(
                actor=ctx.actor,
                action=f"tool.{name}",
                entity="tool_call",
                entity_id=str(call.id),
                payload={"customer_id": ctx.customer_id, "status": call.status},
            )
        )
        await self._session.commit()
        return outcome

    async def _existing(self, key: str) -> ToolOutcome | None:
        row = await self._session.scalar(select(ToolCall).where(ToolCall.idempotency_key == key))
        return ToolOutcome.model_validate(row.result) if row and row.result else None

    async def _resolve_idempotent_key(self, base_key: str) -> tuple[str, ToolOutcome | None]:
        """Deduplicate in-flight/active calls while allowing re-requests after rejection/expiry."""
        attempt = 0
        while True:
            candidate = base_key if attempt == 0 else f"{base_key}:{attempt}"
            row = await self._session.scalar(
                select(ToolCall).where(ToolCall.idempotency_key == candidate)
            )
            if row is None:
                return candidate, None
            approval_status = await self._session.scalar(
                select(Approval.status).where(Approval.tool_call_id == row.id)
            )
            if approval_status in ("rejected", "expired"):
                attempt += 1
                continue
            outcome = ToolOutcome.model_validate(row.result) if row.result else None
            return candidate, outcome

    async def _owned_order(self, ctx: ToolContext, order_id: str) -> Order | None:
        order = await self._orders.get_order(order_id)
        # Same response for "missing" and "someone else's" so order ids cannot be probed.
        return order if order and order.customer_id == ctx.customer_id else None

    @staticmethod
    def _not_found(tool: str) -> ToolOutcome:
        return ToolOutcome(
            tool=tool,
            status=ToolStatus.NOT_FOUND,
            message="No order with that ID was found for this account.",
        )

    @staticmethod
    def _ok(tool: str, result: BaseModel) -> ToolOutcome:
        return ToolOutcome(tool=tool, status=ToolStatus.OK, data=result.model_dump(mode="json"))

    async def _get_order(self, ctx: ToolContext, args: BaseModel, _: ToolCall) -> ToolOutcome:
        assert isinstance(args, OrderArgs)
        o = await self._owned_order(ctx, args.order_id)
        if o is None:
            return self._not_found("get_order")
        return self._ok(
            "get_order",
            OrderResult(
                order_id=o.id,
                status=o.status.value,
                total=str(o.total),
                currency=o.currency,
                items=[f"{i.quantity}x {i.name}" for i in o.items],
                placed_at=o.placed_at.isoformat(),
            ),
        )

    async def _check_delivery(self, ctx: ToolContext, args: BaseModel, _: ToolCall) -> ToolOutcome:
        assert isinstance(args, OrderArgs)
        o = await self._owned_order(ctx, args.order_id)
        if o is None:
            return self._not_found("check_delivery")

        def iso(d: datetime | None) -> str | None:
            return d.isoformat() if d else None

        return self._ok(
            "check_delivery",
            DeliveryResult(
                order_id=o.id,
                status=o.status.value,
                carrier=o.carrier,
                tracking_number=o.tracking_number,
                estimated_delivery=iso(o.estimated_delivery),
                delivered_at=iso(o.delivered_at),
            ),
        )

    async def _check_refund(self, ctx: ToolContext, args: BaseModel, _: ToolCall) -> ToolOutcome:
        assert isinstance(args, OrderArgs)
        o = await self._owned_order(ctx, args.order_id)
        if o is None:
            return self._not_found("check_refund_eligibility")
        d = check_refund_eligibility(o, self._now(), self._s.refund_window_days)
        return self._ok(
            "check_refund_eligibility",
            RefundResult(order_id=o.id, eligible=d.eligible, code=d.code, reason=d.reason),
        )

    async def _initiate_cancellation(
        self, ctx: ToolContext, args: BaseModel, call: ToolCall
    ) -> ToolOutcome:
        assert isinstance(args, CancellationArgs)
        o = await self._owned_order(ctx, args.order_id)
        if o is None:
            return self._not_found("initiate_cancellation")
        decision = check_cancellation_eligibility(o)
        if not decision.eligible:
            return ToolOutcome(
                tool="initiate_cancellation",
                status=ToolStatus.DENIED,
                data=CancellationResult(
                    order_id=o.id, state="rejected", reason=decision.reason
                ).model_dump(mode="json"),
                message=decision.reason,
            )
        approval = Approval(
            tool_call_id=call.id,
            expires_at=self._now() + timedelta(hours=self._s.approval_ttl_hours),
        )
        self._session.add(approval)
        await self._session.flush()
        return ToolOutcome(
            tool="initiate_cancellation",
            status=ToolStatus.PENDING_APPROVAL,
            data=CancellationResult(
                order_id=o.id,
                state="pending_approval",
                reason="Awaiting human approval.",
                approval_id=str(approval.id),
            ).model_dump(mode="json"),
            message="Cancellation requires human approval.",
        )

    async def _initiate_refund(
        self, ctx: ToolContext, args: BaseModel, call: ToolCall
    ) -> ToolOutcome:
        assert isinstance(args, RefundArgs)
        o = await self._owned_order(ctx, args.order_id)
        if o is None:
            return self._not_found("initiate_refund")
        decision = check_refund_eligibility(o, self._now(), self._s.refund_window_days)
        if not decision.eligible:
            return ToolOutcome(
                tool="initiate_refund",
                status=ToolStatus.DENIED,
                data=RefundRequestResult(
                    order_id=o.id, state="rejected", reason=decision.reason
                ).model_dump(mode="json"),
                message=decision.reason,
            )
        approval = Approval(
            tool_call_id=call.id,
            expires_at=self._now() + timedelta(hours=self._s.approval_ttl_hours),
        )
        self._session.add(approval)
        await self._session.flush()
        return ToolOutcome(
            tool="initiate_refund",
            status=ToolStatus.PENDING_APPROVAL,
            data=RefundRequestResult(
                order_id=o.id,
                state="pending_approval",
                reason="Awaiting human approval.",
                approval_id=str(approval.id),
            ).model_dump(mode="json"),
            message="Refund requires human approval.",
        )

    async def _create_ticket(self, ctx: ToolContext, args: BaseModel, _: ToolCall) -> ToolOutcome:
        assert isinstance(args, TicketArgs)
        ticket = Ticket(
            conversation_id=ctx.conversation_id,
            customer_id=ctx.customer_id,
            summary=args.summary,
            priority=args.priority,
        )
        self._session.add(ticket)
        await self._session.flush()
        return self._ok("create_ticket", TicketResult(ticket_id=str(ticket.id), status="open"))
