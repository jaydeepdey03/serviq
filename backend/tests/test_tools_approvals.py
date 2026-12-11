import uuid

import pytest
from sqlalchemy import func, select

from app.approvals.service import ApprovalService
from app.commerce.base import MockOrderService
from app.core.errors import ConflictError, ForbiddenError
from app.core.security import Principal
from app.db.models import Approval, AuditLog, Ticket, ToolCall
from app.tools.executor import ToolExecutor
from app.tools.schemas import ToolContext, ToolStatus


@pytest.fixture
def orders():
    return MockOrderService()


@pytest.fixture
def ctx(session):
    return ToolContext(conversation_id=session.conv.id, customer_id="cust_alice")


@pytest.fixture
def tools(session, orders, settings):
    return ToolExecutor(session, orders, settings)


async def test_get_order_ok(tools, ctx):
    out = await tools.execute(ctx, "get_order", {"order_id": "ORD-1001"})
    assert out.status is ToolStatus.OK and out.data["order_id"] == "ORD-1001"


async def test_cannot_read_other_customers_order(tools, ctx):
    other = await tools.execute(ctx, "get_order", {"order_id": "ORD-2001"})
    missing = await tools.execute(ctx, "get_order", {"order_id": "ORD-9999"})
    assert other.status is ToolStatus.NOT_FOUND
    assert other.message == missing.message  # no existence oracle


async def test_invalid_args_and_unknown_tool(tools, ctx):
    assert (
        await tools.execute(ctx, "get_order", {"order_id": "; DROP TABLE"})
    ).status is ToolStatus.ERROR
    assert (await tools.execute(ctx, "run_sql", {})).status is ToolStatus.ERROR


async def test_refund_uses_deterministic_rule(tools, ctx):
    ok = await tools.execute(ctx, "check_refund_eligibility", {"order_id": "ORD-1001"})
    old = await tools.execute(ctx, "check_refund_eligibility", {"order_id": "ORD-1003"})
    assert ok.data["eligible"] is True and old.data["code"] == "WINDOW_EXPIRED"


async def test_cancellation_needs_approval_and_is_idempotent(session, tools, ctx, orders):
    first = await tools.execute(ctx, "initiate_cancellation", {"order_id": "ORD-1002"})
    second = await tools.execute(ctx, "initiate_cancellation", {"order_id": "ORD-1002"})
    assert first.status is ToolStatus.PENDING_APPROVAL
    assert second.data["approval_id"] == first.data["approval_id"]
    assert await session.scalar(select(func.count()).select_from(Approval)) == 1
    assert (await orders.get_order("ORD-1002")).status.value == "placed"  # not executed yet


async def test_cancellation_denied_for_shipped_order(tools, ctx):
    ctx2 = ToolContext(conversation_id=ctx.conversation_id, customer_id="cust_bob")
    out = await tools.execute(ctx2, "initiate_cancellation", {"order_id": "ORD-2001"})
    assert out.status is ToolStatus.DENIED


async def test_ticket_and_audit(session, tools, ctx):
    out = await tools.execute(ctx, "create_ticket", {"summary": "help me"})
    assert out.status is ToolStatus.OK
    assert await session.scalar(select(func.count()).select_from(Ticket)) == 1
    assert await session.scalar(select(func.count()).select_from(AuditLog)) == 1
    call = await session.scalar(select(ToolCall))
    assert call.latency_ms is not None


async def _pending(tools, ctx):
    out = await tools.execute(ctx, "initiate_cancellation", {"order_id": "ORD-1002"})
    return uuid.UUID(out.data["approval_id"])


AGENT = Principal("agent_1", "agent")


async def test_approve_executes_cancellation(session, tools, ctx, orders, settings):
    aid = await _pending(tools, ctx)
    svc = ApprovalService(session, orders, settings)
    result = await svc.decide(aid, AGENT, True, "ok")
    assert result.status == "approved" and result.decided_by == "agent_1"
    assert (await orders.get_order("ORD-1002")).status.value == "cancelled"
    with pytest.raises(ConflictError):
        await svc.decide(aid, AGENT, True, None)


async def test_reject_does_not_cancel(session, tools, ctx, orders, settings):
    aid = await _pending(tools, ctx)
    result = await ApprovalService(session, orders, settings).decide(aid, AGENT, False, "no")
    assert result.status == "rejected"
    assert (await orders.get_order("ORD-1002")).status.value == "placed"


async def test_rerequest_after_rejection_creates_new_approval(
    session, tools, ctx, orders, settings
):
    first = await tools.execute(ctx, "initiate_cancellation", {"order_id": "ORD-1002"})
    first_id = uuid.UUID(first.data["approval_id"])
    await ApprovalService(session, orders, settings).decide(
        first_id, AGENT, False, "try again later"
    )

    second = await tools.execute(ctx, "initiate_cancellation", {"order_id": "ORD-1002"})
    assert second.status is ToolStatus.PENDING_APPROVAL
    assert second.data["approval_id"] != first.data["approval_id"]
    pending = await ApprovalService(session, orders, settings).list_pending()
    assert [str(a.id) for a in pending] == [second.data["approval_id"]]


async def test_customer_cannot_approve(session, tools, ctx, orders, settings):
    aid = await _pending(tools, ctx)
    with pytest.raises(ForbiddenError):
        await ApprovalService(session, orders, settings).decide(
            aid, Principal("cust_alice", "customer"), True, None
        )


async def test_expired_approval_not_executed(session, tools, ctx, orders, settings):
    from datetime import timedelta

    from app.db.models import utcnow

    aid = await _pending(tools, ctx)
    later = utcnow() + timedelta(hours=settings.approval_ttl_hours + 1)
    result = await ApprovalService(session, orders, settings, now=lambda: later).decide(
        aid, AGENT, True, None
    )
    assert result.status == "expired"
    assert (await orders.get_order("ORD-1002")).status.value == "placed"


async def test_approval_rechecks_eligibility(session, tools, ctx, orders, settings):
    aid = await _pending(tools, ctx)
    await orders.cancel_order("ORD-1002", "external")  # state changed meanwhile
    result = await ApprovalService(session, orders, settings).decide(aid, AGENT, True, None)
    assert result.status == "rejected"
