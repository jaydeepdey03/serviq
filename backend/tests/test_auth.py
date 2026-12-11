import httpx
import pytest

from app.core.config import Settings
from app.llm.fake import FakeLLM
from app.main import create_app

PASSWORD = "correct-horse-battery"


def make_client(settings, sessionmaker):
    app = create_app(settings, llm=FakeLLM(), sessionmaker=sessionmaker)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


@pytest.fixture
async def client(sessionmaker):
    s = Settings(app_env="dev", embed_dim=8, allow_self_registration=True)
    async with make_client(s, sessionmaker) as c:
        yield c


async def register(client, email="Alice@Example.com", password=PASSWORD, **extra):
    return await client.post(
        "/v1/auth/register", json={"email": email, "password": password, **extra}
    )


async def test_register_login_and_me(client):
    r = await register(client)
    assert r.status_code == 201 and r.json()["token_type"] == "bearer"
    login = await client.post(
        "/v1/auth/login", json={"email": "alice@example.com", "password": PASSWORD}
    )
    assert login.status_code == 200
    h = {"Authorization": f"Bearer {login.json()['access_token']}"}
    me = (await client.get("/v1/auth/me", headers=h)).json()
    assert me["role"] == "customer" and me["subject"].startswith("cust_")


async def test_register_disabled(settings, sessionmaker):
    async with make_client(settings, sessionmaker) as c:
        assert (await register(c)).status_code == 403


async def test_duplicate_and_weak_password(client):
    assert (await register(client)).status_code == 201
    assert (await register(client)).status_code == 409
    assert (await register(client, email="b@example.com", password="short")).status_code == 422
    assert (await register(client, email="not-an-email")).status_code == 422


async def test_wrong_password_and_unknown_user_look_identical(client):
    await register(client)
    bad = await client.post(
        "/v1/auth/login", json={"email": "alice@example.com", "password": "x" * 12}
    )
    unknown = await client.post(
        "/v1/auth/login", json={"email": "no@example.com", "password": "x" * 12}
    )
    assert bad.status_code == unknown.status_code == 401
    assert bad.json()["detail"] == unknown.json()["detail"]


async def test_inactive_user_cannot_login(client, sessionmaker):
    from sqlalchemy import update

    from app.db.models import User

    await register(client)
    async with sessionmaker() as s:
        await s.execute(update(User).values(is_active=False))
        await s.commit()
    r = await client.post(
        "/v1/auth/login", json={"email": "alice@example.com", "password": PASSWORD}
    )
    assert r.status_code == 401


async def test_register_cannot_escalate_role(client):
    r = await register(client, role="admin", customer_id="cust_alice")
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    me = (await client.get("/v1/auth/me", headers=h)).json()
    assert me["role"] == "customer" and me["subject"] != "cust_alice"


async def test_me_requires_token(client):
    assert (await client.get("/v1/auth/me")).status_code == 401
