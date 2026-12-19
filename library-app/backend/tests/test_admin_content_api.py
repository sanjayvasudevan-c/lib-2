import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.cms.deps import get_cms_service, get_pack_storage, get_publisher, get_store
from app.cms.service import CmsService
from app.cms.store import MemoryStore
from app.packs.publisher import MemoryPackStorage, Publisher
from main import create_app
from tests.conftest import SA, make_settings, fake_auth, JOB_SECRET

GOOD = {"uid": "u1", "email": "someone@college.edu", "email_verified": True}
NOW = "2026-12-12T00:00:00Z"
FIX = Path(__file__).resolve().parents[2] / "seed" / "fixtures"


@pytest.fixture
def env(monkeypatch):
    store, st = MemoryStore(), MemoryPackStorage()
    svc = CmsService(store, Publisher(store, st), lambda: {"T1", "T2"}, lambda: NOW)
    app = create_app(make_settings())
    app.dependency_overrides[get_cms_service] = lambda: svc
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_pack_storage] = lambda: st
    app.dependency_overrides[get_publisher] = lambda: svc.publisher
    client = TestClient(app)
    store.set("topics", "linux", {"slug": "linux", "name": "Linux", "status": "published", "version": 1})
    store.set("clubs", "club-a", {"slug": "club-a", "name": "A", "description": "d", "status": "published", "version": 1})
    store.set("clubs", "club-b", {"slug": "club-b", "name": "B", "description": "d", "status": "published", "version": 1})

    def as_(**claims):
        fake_auth(monkeypatch, {**GOOD, **claims})
        return {"Authorization": "Bearer t"}

    return client, store, st, as_


def post(club="club-a", **kw):
    return {"clubId": club, "title": "A", "excerpt": "e", "body": "b", "topics": ["linux"], "kind": "article", "status": "draft", "version": 0, **kw}


ADMIN = dict(role="admin")
EDITOR = dict(role="editor")
OWNER_A = dict(role="club_owner", clubId="club-a")
STUDENT = dict()


def test_permission_matrix(env):
    client, store, st, as_ = env
    store.set("posts", "pa", post("club-a"))
    store.set("posts", "pb", post("club-b"))
    store.set("reels", "r1", {"id": "r1", "status": "draft", "version": 0})
    cells = [  # (who, method path, body, expected)
        (ADMIN, "/content/article/pa/publish", None, 200),
        (EDITOR, "/content/article/pb/publish", None, 200),
        (OWNER_A, "/content/article/pa/unpublish", None, 200),
        (OWNER_A, "/content/article/pb/publish", None, 403),
        (OWNER_A, "/content/reel/r1/publish", None, 403),
        (STUDENT, "/content/article/pa/publish", None, 403),
        (OWNER_A, "/content/article/validate", {"value": post()}, 200),
        (OWNER_A, "/content/reel/validate", {"value": {}}, 403),
        (STUDENT, "/content/article/validate", {"value": post()}, 403),
        (EDITOR, "/content/run-due", None, 200),
        (OWNER_A, "/content/run-due", None, 403),
        (EDITOR, "/content/remove-samples", None, 403),
        (ADMIN, "/content/remove-samples", None, 200),
        (EDITOR, "/import/topic", {"rows": []}, 200),
        (EDITOR, "/import/club", {"rows": []}, 403),
        (OWNER_A, "/import/article", {"rows": []}, 403),
        (STUDENT, "/import/topic", {"rows": []}, 403),
        (EDITOR, "/import/register", {"titles": [], "copies": []}, 403),
        (ADMIN, "/import/register", {"titles": [], "copies": []}, 200),
        (EDITOR, "/settings", {"value": {}}, 403),
        (OWNER_A, "/settings", {"value": {}}, 403),
    ]
    for who, path, body, want in cells:
        r = client.post(f"/v1/admin{path}", json=body, headers=as_(**who))
        assert r.status_code == want, (who, path, r.status_code, r.text)
    for path in ("/content/run-due", "/content/remove-samples", "/settings", "/import/topic"):
        assert client.post(f"/v1/admin{path}", json={"rows": [], "value": {}}).status_code == 401


def test_publish_invalid_is_422_with_issues_and_nothing_written(env):
    client, store, st, as_ = env
    store.set("posts", "p1", post(excerpt="x" * 281))
    r = client.post("/v1/admin/content/article/p1/publish", headers=as_(**ADMIN))
    assert r.status_code == 422 and r.json() == {"detail": "content_invalid", "issues": [["excerpt", "too_long"]]}
    assert store.get("posts", "p1")["status"] == "draft" and st.calls == []
    assert client.post("/v1/admin/content/article/nope/publish", headers=as_(**ADMIN)).status_code == 404
    assert client.post("/v1/admin/content/bogus/x/publish", headers=as_(**ADMIN)).status_code == 404


def test_club_owner_cannot_change_clubid_through_import_and_defer_then_pending(env):
    client, store, st, as_ = env
    r = client.post("/v1/admin/import/article", json={"rows": [post()], "mode": "draft"}, headers=as_(**OWNER_A))
    assert r.status_code == 403
    store.set("posts", "p1", post())
    h = as_(**ADMIN)
    out = client.post("/v1/admin/content/article/p1/publish?defer=true", headers=h).json()
    assert out["status"] == "published" and st.calls == []
    pend = client.post("/v1/admin/packs/publish-pending", headers=h)
    assert pend.status_code == 200 and any(c[1] == "hub" for c in st.calls)


def test_import_rows_csv_and_row_cap(env):
    client, store, st, as_ = env
    h = as_(**ADMIN)
    r = client.post("/v1/admin/import/topic", json={"format": "csv", "rows": [{"slug": "os", "name": "OS", "aliases": "a|b"}]}, headers=h)
    assert r.json()["created"] == ["os"] and store.get("topics", "os")["aliases"] == ["a", "b"]
    r = client.post("/v1/admin/import/topic", json={"rows": [{"slug": f"t{i}", "name": "n"} for i in range(2001)]}, headers=h)
    assert r.status_code == 413 and r.json()["detail"] == "too_many_rows"
    assert client.post("/v1/admin/import/topic", json={"rows": [], "format": "books-json"}, headers=h).status_code == 422


def test_books_json_import_route(env):
    client, store, st, as_ = env
    entries = json.loads((FIX / "books-json-sample.json").read_text())
    store.set("titles", "T4046", {"id": "T4046"})
    r = client.post("/v1/admin/import/titleContent", json={"rows": entries, "format": "books-json", "mode": "draft"}, headers=as_(**ADMIN))
    assert r.status_code == 200 and "verificationCounts" in r.json()


def test_register_route_diff_then_apply_and_413(env):
    client, store, st, as_ = env
    from app.cms.importers import parse_rows_csv

    t = parse_rows_csv((FIX / "register-titles-sample.csv").read_text(encoding="utf-8"))
    c = parse_rows_csv((FIX / "register-copies-sample.csv").read_text(encoding="utf-8"))
    h = as_(**ADMIN)
    d = client.post("/v1/admin/import/register", json={"titles": t, "copies": c}, headers=h).json()
    assert d["applied"] is False and d["summary"]["copies_new"] == 12 and "books" not in store.data
    a = client.post("/v1/admin/import/register", json={"titles": t, "copies": c, "apply": True}, headers=h).json()
    assert a["applied"] is True and len(store.data["books"]) == 12
    r = client.post("/v1/admin/import/register", json={"titles": t, "copies": c[:6], "apply": True}, headers=h)
    assert r.status_code == 409 and r.json()["detail"] == "too_many_missing"
    big = client.post("/v1/admin/import/register", json={"titles": [], "copies": [{}] * 30001}, headers=h)
    assert big.status_code == 413


def test_settings_route_saves_and_bumps_config_version(env):
    client, store, st, as_ = env
    value = json.loads((FIX / "cms-valid" / "settings-1.json").read_text())["value"]
    r = client.post("/v1/admin/settings", json={"value": value}, headers=as_(**ADMIN))
    assert r.status_code == 200 and r.json()["configV"] >= 1 and store.get("config", "app")["reelSessionSize"] == value["reelSessionSize"]
    bad = client.post("/v1/admin/settings", json={"value": {**value, "reelSessionSize": -1}}, headers=as_(**ADMIN))
    assert bad.status_code == 422 and bad.json()["detail"] == "content_invalid"


def test_every_mutating_route_audits_the_actor(env):
    client, store, st, as_ = env
    h = as_(**ADMIN)
    store.set("posts", "p1", post())
    client.post("/v1/admin/content/article/p1/publish", headers=h)
    client.post("/v1/admin/content/article/p1/unpublish", headers=h)
    client.post("/v1/admin/import/topic", json={"rows": []}, headers=h)
    client.post("/v1/admin/content/remove-samples", headers=h)
    acts = {d["action"]: d["actorUid"] for d in store.data["auditLog"].values()}
    assert {"content.publish", "content.unpublish", "import.rows", "content.remove_samples"} <= set(acts)
    assert set(acts.values()) == {"u1"}


def test_internal_publish_due_requires_the_job_secret_and_publishes_due_docs(env, monkeypatch):
    client, store, st, as_ = env
    store.set("posts", "p1", post(publishAt="2026-12-11T00:00:00Z"))
    store.set("posts", "p2", post(publishAt="2026-12-13T00:00:00Z"))
    assert client.post("/internal/jobs/publish-due").status_code == 403
    r = client.post("/internal/jobs/publish-due", headers={"X-Internal-Secret": JOB_SECRET})
    assert r.status_code == 200 and r.json()["published"] == ["p1"]
    assert store.get("posts", "p1")["status"] == "published" and store.get("posts", "p2")["status"] == "draft"
