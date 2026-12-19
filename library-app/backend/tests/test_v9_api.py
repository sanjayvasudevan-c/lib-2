import pytest
from fastapi.testclient import TestClient

from app.assistant.deps import get_assistant
from app.assistant.index import DictPackReader, IndexHolder
from app.assistant.service import Assistant, RateLimiter
from main import create_app
from tests.conftest import make_settings, fake_auth
from tests.v9_fixtures import packs

GOOD = {"uid": "s1", "email": "s@college.edu", "email_verified": True}


@pytest.fixture
def env(monkeypatch):
    bot = Assistant(IndexHolder(DictPackReader(packs())), RateLimiter(per_min=3, per_day=100))
    app = create_app(make_settings())
    app.dependency_overrides[get_assistant] = lambda: bot
    client = TestClient(app)

    def as_(**claims):
        fake_auth(monkeypatch, {**GOOD, **claims})
        return {"Authorization": "Bearer t"}

    return client, as_, bot


def test_auth_required(env):
    client, _, _ = env
    assert client.post("/v1/assistant/ask", json={"q": "hi"}).status_code == 401


def test_ask_schema_and_validation(env):
    client, as_, _ = env
    r = client.post("/v1/assistant/ask", json={"q": "where is T0003"}, headers=as_())
    body = r.json()
    assert r.status_code == 200 and body["intent"] == "locate" and body["model"] == "local-1"
    for k in ("answer", "citations", "chips", "context", "confidence", "fallback", "clarify", "notHeld"):
        assert k in body
    assert client.post("/v1/assistant/ask", json={"q": "x" * 301}, headers=as_()).status_code == 422
    assert client.post("/v1/assistant/ask", json={"q": "  "}, headers=as_()).status_code == 422


def test_rate_limit_429(env):
    client, as_, _ = env
    h = as_()
    for _ in range(3):
        assert client.post("/v1/assistant/ask", json={"q": "hello"}, headers=h).status_code == 200
    r = client.post("/v1/assistant/ask", json={"q": "hello"}, headers=h)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1


def test_index_failure_is_503(env):
    client, as_, bot = env
    bot.holder.get = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
    assert client.post("/v1/assistant/ask", json={"q": "hello"}, headers=as_()).status_code == 503


def test_admin_stats_admin_only(env):
    client, as_, _ = env
    assert client.get("/v1/admin/assistant/stats", headers=as_()).status_code == 403
    r = client.get("/v1/admin/assistant/stats", headers=as_(role="admin"))
    assert r.status_code == 200 and "counters" in r.json() and "q" not in str(r.json())
