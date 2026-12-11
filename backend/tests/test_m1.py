import uuid

import httpx
import pytest

from app.agent.schemas import Decision, Intent, IntentLabel
from app.approvals.service import ApprovalService
from app.commerce.base import MockOrderService
from app.core.security import Principal
from app.db.models import Message
from app.llm.fake import FakeLLM
from app.main import create_app
from app.tools.executor import ToolExecutor
from app.tools.schemas import ToolContext, ToolStatus

AGENT = Principal("agent_1", "agent")


@pytest.fixture
def orders():
    return MockOrderService()


@pytest.fixture
def ctx(session):
    return ToolContext(conversation_id=session.conv.id, customer_id="cust_alice")


async def _refund_pending(session, orders, settings, ctx, order_id="ORD-1001"):
    out = await ToolExecutor(session, orders, settings).execute(
        ctx, "initiate_refund", {"order_id": order_id}
    )
    assert out.status is ToolStatus.PENDING_APPROVAL
    return uuid.UUID(out.data["approval_id"])


async def test_refund_requires_approval_then_executes(session, orders, settings, ctx):
    aid = await _refund_pending(session, orders, settings, ctx)
    assert (await orders.get_order("ORD-1001")).status.value == "delivered"
    result = await ApprovalService(session, orders, settings).decide(aid, AGENT, True, None)
    assert result.status == "approved"
    # approving a refund must never cancel the order
    assert (await orders.get_order("ORD-1001")).status.value == "refunded"


async def test_refund_reject_and_ineligible(session, orders, settings, ctx):
    aid = await _refund_pending(session, orders, settings, ctx)
    result = await ApprovalService(session, orders, settings).decide(aid, AGENT, False, "no")
    assert result.status == "rejected"
    assert (await orders.get_order("ORD-1001")).status.value == "delivered"
    old = await ToolExecutor(session, orders, settings).execute(
        ctx, "initiate_refund", {"order_id": "ORD-1003"}
    )
    assert old.status is ToolStatus.DENIED


async def test_refund_expired_and_state_change(session, orders, settings, ctx):
    from datetime import timedelta

    from app.db.models import utcnow

    aid = await _refund_pending(session, orders, settings, ctx)
    later = utcnow() + timedelta(hours=settings.approval_ttl_hours + 1)
    expired = await ApprovalService(session, orders, settings, now=lambda: later).decide(
        aid, AGENT, True, None
    )
    assert expired.status == "expired"
    assert (await orders.get_order("ORD-1001")).status.value == "delivered"


async def test_refund_rechecks_eligibility(session, orders, settings, ctx):
    aid = await _refund_pending(session, orders, settings, ctx)
    await orders.refund_order("ORD-1001", "external")
    result = await ApprovalService(session, orders, settings).decide(aid, AGENT, True, None)
    assert result.status == "rejected"


async def test_decision_appends_outcome_message(session, orders, settings, ctx):
    from sqlalchemy import select

    aid = await _refund_pending(session, orders, settings, ctx)
    await ApprovalService(session, orders, settings).decide(aid, AGENT, True, None)
    msgs = list(await session.scalars(select(Message)))
    assert len(msgs) == 1 and msgs[0].role == "assistant" and "approved" in msgs[0].content


@pytest.fixture
async def llm():
    return FakeLLM()


@pytest.fixture
async def client(settings, sessionmaker, llm):
    app = create_app(settings, llm=llm, sessionmaker=sessionmaker)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c


async def token(client, sub, role="customer"):
    r = await client.post("/v1/dev/token", json={"subject": sub, "role": role})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def test_list_conversations_isolated(client):
    a, b = await token(client, "cust_alice"), await token(client, "cust_bob")
    cid = (await client.post("/v1/conversations", headers=a)).json()["id"]
    await client.post("/v1/conversations", headers=b)
    mine = (await client.get("/v1/conversations", headers=a)).json()
    assert [c["id"] for c in mine] == [cid]
    staff = await token(client, "agent_1", "agent")
    assert len((await client.get("/v1/conversations", headers=staff)).json()) == 2


async def test_close_blocks_posting_and_expires_approvals(client, llm):
    alice = await token(client, "cust_alice")
    cid = (await client.post("/v1/conversations", headers=alice)).json()["id"]
    llm.script += [
        Intent(label=IntentLabel.REFUND, confidence=0.9),
        Decision(
            action="call_tool", tool_name="initiate_refund", tool_args={"order_id": "ORD-1001"}
        ),
    ]
    r = await client.post(
        f"/v1/conversations/{cid}/messages", headers=alice, json={"content": "refund ORD-1001"}
    )
    assert "refund request" in r.text
    staff = await token(client, "agent_1", "agent")
    assert len((await client.get("/v1/approvals", headers=staff)).json()) == 1

    bob = await token(client, "cust_bob")
    assert (await client.post(f"/v1/conversations/{cid}/close", headers=bob)).status_code == 404
    closed = await client.post(f"/v1/conversations/{cid}/close", headers=alice)
    assert closed.json()["status"] == "closed"
    assert (await client.get("/v1/approvals", headers=staff)).json() == []
    again = await client.post(
        f"/v1/conversations/{cid}/messages", headers=alice, json={"content": "hi"}
    )
    assert again.status_code == 409
