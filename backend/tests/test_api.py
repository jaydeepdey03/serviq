import json

import httpx
import pytest

from app.agent.schemas import Decision, Intent, IntentLabel
from app.llm.fake import FakeLLM
from app.main import create_app
from app.rag.service import RetrievedChunk


class Retr:
    async def search(self, query, k):
        return [RetrievedChunk("c-id", "d-id", "Returns", "Refunds within 30 days.", 0.9)]


@pytest.fixture
def llm():
    return FakeLLM()


@pytest.fixture
async def client(settings, sessionmaker, llm):
    app = create_app(
        settings, llm=llm, sessionmaker=sessionmaker, retriever_factory=lambda s: Retr()
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c


async def token(client, sub, role="customer"):
    r = await client.post("/v1/dev/token", json={"subject": sub, "role": role})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def parse_sse(text):
    out = []
    for block in text.strip().split("\n\n"):
        event, data = block.split("\n")
        out.append((event.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return out


async def test_requires_auth(client):
    r = await client.post("/v1/conversations")
    assert r.status_code == 401 and r.headers["content-type"].startswith("application/problem+json")


async def test_chat_stream_persists_turn(client, llm):
    h = await token(client, "cust_alice")
    cid = (await client.post("/v1/conversations", headers=h)).json()["id"]
    llm.script += [
        Intent(label=IntentLabel.POLICY_QUESTION, confidence=0.9),
        Decision(action="answer", answer="Within 30 days.", citations=["c1"]),
    ]
    r = await client.post(
        f"/v1/conversations/{cid}/messages", headers=h, json={"content": "refund policy?"}
    )
    events = parse_sse(r.text)
    assert r.headers["content-type"].startswith("text/event-stream")
    assert [e for e, _ in events][-1] == "done" and "citation" in dict(events)
    convo = (await client.get(f"/v1/conversations/{cid}", headers=h)).json()
    assert [m["role"] for m in convo["messages"]] == ["user", "assistant"]
    assert convo["tokens_used"] == 30  # 2 LLM calls x 15 tokens


async def test_conversation_isolated_between_customers(client):
    a = await token(client, "cust_alice")
    cid = (await client.post("/v1/conversations", headers=a)).json()["id"]
    b = await token(client, "cust_bob")
    assert (await client.get(f"/v1/conversations/{cid}", headers=b)).status_code == 404
    assert (
        await client.post(f"/v1/conversations/{cid}/messages", headers=b, json={"content": "hi"})
    ).status_code == 404


async def test_cancellation_approval_flow_end_to_end(client, llm):
    alice = await token(client, "cust_alice")
    cid = (await client.post("/v1/conversations", headers=alice)).json()["id"]
    llm.script += [
        Intent(label=IntentLabel.CANCEL, confidence=0.9),
        Decision(
            action="call_tool",
            tool_name="initiate_cancellation",
            tool_args={"order_id": "ORD-1002"},
        ),
    ]
    r = await client.post(
        f"/v1/conversations/{cid}/messages", headers=alice, json={"content": "cancel ORD-1002"}
    )
    approval_id = dict(parse_sse(r.text))["approval_required"]["approval_id"]

    assert (await client.get("/v1/approvals", headers=alice)).status_code == 403
    assert (
        await client.post(
            f"/v1/approvals/{approval_id}/decision", headers=alice, json={"approve": True}
        )
    ).status_code == 403
    staff = await token(client, "agent_1", "agent")
    assert len((await client.get("/v1/approvals", headers=staff)).json()) == 1
    d = await client.post(
        f"/v1/approvals/{approval_id}/decision", headers=staff, json={"approve": True}
    )
    assert d.json()["status"] == "approved"
    again = await client.post(
        f"/v1/approvals/{approval_id}/decision", headers=staff, json={"approve": True}
    )
    assert again.status_code == 409


async def test_documents_admin_only_and_rejects_bad_type(client):
    cust = await token(client, "cust_alice")
    assert (await client.get("/v1/documents", headers=cust)).status_code == 403
    admin = await token(client, "root", "admin")
    r = await client.post("/v1/documents", headers=admin, files={"file": ("x.exe", b"MZ")})
    assert r.status_code == 422


async def test_token_budget_enforced(client, settings, sessionmaker):
    from app.db.models import Conversation

    h = await token(client, "cust_alice")
    cid = (await client.post("/v1/conversations", headers=h)).json()["id"]
    async with sessionmaker() as s:
        import uuid

        conv = await s.get(Conversation, uuid.UUID(cid))
        conv.tokens_used = settings.conversation_token_budget
        await s.commit()
    r = await client.post(f"/v1/conversations/{cid}/messages", headers=h, json={"content": "hi"})
    assert r.status_code == 429


async def test_dev_token_disabled_in_prod(sessionmaker):
    from app.core.config import Settings

    prod = Settings(app_env="prod", jwt_secret="x" * 40, embed_dim=8)
    app = create_app(prod, llm=FakeLLM(), sessionmaker=sessionmaker)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/v1/dev/token", json={"subject": "x", "role": "admin"})
    assert r.status_code == 403
