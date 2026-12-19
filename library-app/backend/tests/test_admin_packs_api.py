import pytest
from fastapi.testclient import TestClient

from app.cms.deps import get_pack_storage, get_publisher, get_store
from app.cms.store import MemoryStore
from app.packs.content import build_pack
from app.packs.publisher import MemoryPackStorage, Publisher
from main import create_app
from tests.conftest import make_settings, fake_auth

GOOD = {"uid": "a1", "email": "admin@college.edu", "email_verified": True}


@pytest.fixture
def env(monkeypatch):
    store, st = MemoryStore(), MemoryPackStorage()
    app = create_app(make_settings())
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_pack_storage] = lambda: st
    app.dependency_overrides[get_publisher] = lambda: Publisher(store, st)
    client = TestClient(app)

    def as_(**claims):
        fake_auth(monkeypatch, {**GOOD, **claims})
        return {"Authorization": "Bearer t"}

    return client, store, st, as_


def test_roles_matrix(env):
    client, store, st, as_ = env
    routes = [("get", "/v1/admin/packs"), ("post", "/v1/admin/packs/hub/rebuild"), ("post", "/v1/admin/packs/hub/rollback"), ("post", "/v1/admin/packs/publish-pending")]
    for who in (dict(), dict(role="editor"), dict(role="club_owner", clubId="c")):
        h = as_(**who)
        for m, path in routes:
            assert getattr(client, m)(path, headers=h).status_code == 403, (who, path)
    assert client.get("/v1/admin/packs").status_code == 401


def test_rebuild_rollback_status_codes_and_audit(env):
    client, store, st, as_ = env
    h = as_(role="admin")
    assert client.post("/v1/admin/packs/nope/rebuild", headers=h).status_code == 404
    store.set("clubs", "a", {"id": "a", "status": "published", "slug": "a", "name": "A"})
    r = client.post("/v1/admin/packs/hub/rebuild", headers=h)
    assert r.status_code == 200 and r.json()["v"] == 1 and r.json()["changed"] is True
    assert client.post("/v1/admin/packs/hub/rebuild", headers=h).json()["changed"] is False
    assert client.post("/v1/admin/packs/hub/rollback", headers=h).status_code == 409
    store.set("clubs", "b", {"id": "b", "status": "published", "slug": "b", "name": "B"})
    assert client.post("/v1/admin/packs/hub/rebuild", headers=h).json()["v"] == 2
    assert client.post("/v1/admin/packs/hub/rollback", json={"toVersion": 9}, headers=h).status_code == 404
    assert client.post("/v1/admin/packs/hub/rollback", json={"toVersion": 1}, headers=h).json()["v"] == 1
    status = client.get("/v1/admin/packs", headers=h).json()
    assert status["packs"]["hub"]["current"]["v"] == 1 and len(status["packs"]["hub"]["history"]) == 2
    actions = [d["action"] for d in store.data["auditLog"].values()]
    assert actions.count("pack.rebuild") == 3 and "pack.rollback" in actions


def test_publish_pending_route(env):
    client, store, st, as_ = env
    h = as_(role="admin")
    Publisher(store, st).mark_dirty(["reels"])
    r = client.post("/v1/admin/packs/publish-pending", headers=h)
    assert r.status_code == 200 and [x["name"] for x in r.json()["published"]] == ["reels"]
