import pytest
from fastapi.testclient import TestClient

from app.cms.deps import get_cms_service, get_pack_storage, get_publisher, get_store
from app.cms.service import CmsService
from app.cms.store import MemoryStore
from app.packs.publisher import MemoryPackStorage, Publisher
from app.topics.tagger import tag_title
from app.topics.vocab import load_vocab
from main import create_app
from scripts.gen_topics_seed import OUT
from tests.conftest import make_settings, fake_auth

V = load_vocab(OUT)
GOOD = {"uid": "u1", "email": "someone@college.edu", "email_verified": True}


@pytest.fixture
def env(monkeypatch):
    store, st = MemoryStore(), MemoryPackStorage()
    svc = CmsService(store, Publisher(store, st), lambda: {"T1"}, lambda: "2026-12-12T00:00:00Z")
    app = create_app(make_settings())
    app.dependency_overrides[get_cms_service] = lambda: svc
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_pack_storage] = lambda: st
    app.dependency_overrides[get_publisher] = lambda: svc.publisher
    for slug in ("calculus", "soil-mechanics", "foundation-engineering", "poetry"):
        store.set("topics", slug, {"slug": slug, "name": slug, "status": "draft"})
    store.set("titles", "T1", {"id": "T1", "title": "A Guide to Soil Mechanics", "callNoClean": "624.15136", "topics": [{"slug": "soil-mechanics", "source": "ddc"}]})

    def as_(**c):
        fake_auth(monkeypatch, {**GOOD, **c})
        return {"Authorization": "Bearer t"}

    return TestClient(app), store, as_


def test_add_and_remove_roundtrip_marks_catalog_dirty_and_audits(env):
    client, store, as_ = env
    r = client.post("/v1/admin/titles/T1/topics", json={"add": ["calculus"], "remove": ["soil-mechanics"]}, headers=as_(role="editor"))
    assert r.status_code == 200 and r.json()["topics"] == [{"slug": "calculus", "source": "admin"}]
    t = store.get("titles", "T1")
    assert t["topicsRemoved"] == ["soil-mechanics"] and "catalog" in store.get("meta", "cmsDirty")["names"]
    assert any(d["action"] == "title.topics" and d["actorUid"] == "u1" for d in store.data["auditLog"].values())
    # adding back clears the removal and replaces nothing else
    r = client.post("/v1/admin/titles/T1/topics", json={"add": ["soil-mechanics"]}, headers=as_(role="admin"))
    assert {e["slug"]: e["source"] for e in r.json()["topics"]} == {"calculus": "admin", "soil-mechanics": "admin"}
    assert store.get("titles", "T1")["topicsRemoved"] == []


def test_unknown_slug_missing_title_overlap_and_roles(env):
    client, store, as_ = env
    h = as_(role="admin")
    r = client.post("/v1/admin/titles/T1/topics", json={"add": ["nope"]}, headers=h)
    assert r.status_code == 422 and r.json() == {"detail": "unknown_topic", "slugs": ["nope"]}
    assert client.post("/v1/admin/titles/T1/topics", json={"add": ["calculus"], "remove": ["calculus"]}, headers=h).status_code == 422
    assert client.post("/v1/admin/titles/NOPE/topics", json={"add": ["calculus"]}, headers=h).status_code == 404
    for who in (dict(), dict(role="club_owner", clubId="c")):
        assert client.post("/v1/admin/titles/T1/topics", json={"add": ["calculus"]}, headers=as_(**who)).status_code == 403
    assert client.post("/v1/admin/titles/T1/topics", json={}).status_code == 401
    assert store.get("titles", "T1")["topics"] == [{"slug": "soil-mechanics", "source": "ddc"}]


def test_human_edits_win_over_the_tagger_end_to_end(env):
    client, store, as_ = env
    h = as_(role="editor")
    client.post("/v1/admin/titles/T1/topics", json={"add": ["poetry"], "remove": ["soil-mechanics"]}, headers=h)
    t = store.get("titles", "T1")
    retag = tag_title(t, None, V, existing=t["topics"], removed=set(t["topicsRemoved"]))
    slugs = {e["slug"]: e["source"] for e in retag}
    assert slugs["poetry"] == "admin" and "soil-mechanics" not in slugs and "foundation-engineering" in slugs
