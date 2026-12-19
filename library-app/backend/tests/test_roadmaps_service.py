"""Recompute service, admin route and the nightly hook (memory store, memory pack storage)."""
import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.cms.deps import get_cms_service, get_optional_cms_service, get_pack_storage, get_publisher, get_store
from app.cms.service import CmsService
from app.cms.store import MemoryStore
from app.ops.deps import get_notifier, get_now
from app.packs.publisher import MemoryPackStorage, Publisher
from app.roadmaps.ratelimit import RateLimited, hit
from app.roadmaps.service import load_corpus, publish_pending_with_suggestions, recompute, recompute_step
from main import create_app
from tests.conftest import SA, make_settings, fake_auth, JOB_SECRET
from tests.test_roadmaps_suggest import TOPICS, pack

NOW = datetime(2026, 12, 12, 4, 0, tzinfo=timezone.utc)
H = {"Authorization": "Bearer t", "X-Internal-Secret": JOB_SECRET}


def const(v):
    return lambda: v


def stage(id, title, topics, **kw):
    return {"id": id, "title": title, "description": "d", "topics": topics, **kw}


def setup(with_catalog=True):
    store, st = MemoryStore(), MemoryPackStorage()
    pub = Publisher(store, st, lambda: "2026-12-12T00:00:00Z")
    if with_catalog:
        pub.publish_pack("catalog", pack([("A", "Linux Shell Programming", 2022, 3, [0]), ("B", "Linux in a Nutshell", 2005, 3, [0])]))
    pub.publish_pack("topics", {"schema": 1, "kind": "topics", "rows": TOPICS})
    store.set("roadmaps", "devops", {"slug": "devops", "title": "DevOps", "status": "published", "version": 1, "isMock": True,
                                    "stages": [stage("s1", "Linux shell", ["t-linux"]), stage("s2", "Kubernetes", ["t-git"])]})
    store.set("roadmaps", "draft1", {"slug": "draft1", "title": "Draft", "status": "draft", "stages": [stage("d1", "Linux", ["t-linux"])]})
    return store, pub


def test_recompute_writes_stage_fields_and_republishes_the_pack():
    store, pub = setup()
    out = recompute(store, pub, 2026)
    assert out["changed"] == 2 and out["pack"]["changed"] is True
    st = {s["id"]: s for s in store.get("roadmaps", "devops")["stages"]}
    assert st["s1"]["suggestedTitleIds"][:2] == ["A", "B"] and st["s1"]["coverage"] in ("good", "thin")
    assert st["s2"]["coverage"] == "none" and st["s2"]["suggestedTitleIds"] == []
    rep = {r["id"]: r for r in out["roadmaps"]}
    assert rep["devops"]["gaps"] == ["s2"] and rep["devops"]["stages"][0]["suggested"][0]["title"].startswith("Linux")
    from app.packs.publisher import Publisher  # the pack students read now carries coverage
    rows = json.loads(__import__("gzip").decompress(pub.storage.read("roadmaps", pub.manifest()["packs"]["roadmaps"]["v"])))["rows"]
    assert [r["slug"] for r in rows] == ["devops"] and rows[0]["stages"][1]["coverage"] == "none"


def test_publish_pending_with_suggestions_computes_after_publishing_and_is_idempotent():
    store, pub = setup()
    from app.packs.rebuild import build_named_pack

    build = lambda n: build_named_pack(n, store)  # noqa: E731
    first = publish_pending_with_suggestions(pub, store, build, 2026)
    assert first["roadmaps"] == {"changed": 2}
    assert {s["id"]: s["coverage"] for s in store.get("roadmaps", "devops")["stages"]}["s2"] == "none"
    second = publish_pending_with_suggestions(pub, store, build, 2026)
    assert second["roadmaps"] == {"changed": 0} and second["published"] == []
    assert first["assistant"] == {"changed": True} and second["assistant"] == {"changed": False}


def test_publish_pending_with_suggestions_never_raises_from_the_recompute(monkeypatch):
    store, pub = setup()
    import app.roadmaps.service as svc

    def boom(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(svc, "recompute", boom)
    out = publish_pending_with_suggestions(pub, store, lambda n: {"schema": 1, "kind": n, "rows": []}, 2026)
    assert out["roadmaps"] == {"error": "RuntimeError"} and out["assistant"] == {"changed": True}


def test_recompute_is_idempotent_and_keeps_other_fields():
    store, pub = setup()
    recompute(store, pub, 2026)
    v = pub.manifest()["packs"]["roadmaps"]["v"]
    writes = store.writes
    again = recompute(store, pub, 2026)
    assert again["changed"] == 0 and store.writes == writes and pub.manifest()["packs"]["roadmaps"]["v"] == v
    assert store.get("roadmaps", "devops")["version"] == 1 and store.get("roadmaps", "devops")["isMock"] is True


def test_recompute_without_catalog_pack_writes_nothing():
    store, pub = setup(with_catalog=False)
    writes = store.writes
    assert recompute(store, pub, 2026)["skipped"] == "catalog_pack_missing" and store.writes == writes
    assert load_corpus(pub) is None


def test_nightly_step_never_raises():
    assert recompute_step(None, 2026) == {"skipped": "storage_not_configured"}

    class Boom:
        store = publisher = None

    assert recompute_step(Boom(), 2026) == {"error": "AttributeError"}


def test_rate_limit_window_and_per_bucket():
    s = MemoryStore()
    for _ in range(3):
        hit(s, "u1", "b", 3, 60, 100.0)
    with pytest.raises(RateLimited) as e:
        hit(s, "u1", "b", 3, 60, 130.0)
    assert 1 <= e.value.retry_after <= 30
    hit(s, "u1", "other", 3, 60, 130.0)   # another bucket is independent
    hit(s, "u2", "b", 3, 60, 130.0)       # another user is independent
    hit(s, "u1", "b", 3, 60, 161.0)       # window rolled over


@pytest.fixture
def env(monkeypatch):
    store, pub = setup()
    svc = CmsService(store, pub, lambda: {"A", "B"}, lambda: "2026-12-12T00:00:00Z")
    app = create_app(make_settings())
    for dep, val in ((get_cms_service, svc), (get_optional_cms_service, svc), (get_publisher, pub), (get_store, store),
                     (get_pack_storage, pub.storage)):
        app.dependency_overrides[dep] = const(val)
    app.dependency_overrides[get_notifier] = lambda: type("N", (), {"send": lambda *a, **k: None})()
    app.dependency_overrides[get_now] = lambda: NOW
    state = {"role": "admin"}
    fake_auth(monkeypatch, lambda: {"uid": state.get("uid", "u1"), "email": "a@college.edu", "email_verified": True, "role": state["role"]})
    return TestClient(app), store, state


def test_admin_recompute_route_roles(env):
    c, store, state = env
    r = c.post("/v1/admin/roadmaps/recompute", headers=H)
    assert r.status_code == 200 and r.json()["changed"] == 2
    state["role"] = "student"
    assert c.post("/v1/admin/roadmaps/recompute", headers=H).status_code == 403
    state["role"] = "editor"
    assert c.post("/v1/admin/roadmaps/recompute", headers=H).status_code == 200
    assert c.post("/v1/admin/roadmaps/recompute").status_code == 401


def test_nightly_job_runs_recompute_and_keeps_stats_keys(env):
    c, store, _ = env
    r = c.post("/internal/jobs/nightly", headers=H)
    assert r.status_code == 200
    body = r.json()
    assert body["roadmaps"]["changed"] == 2 and "publishDue" in body
    assert store.get("roadmaps", "devops")["stages"][0]["coverage"] != ""
    assert c.post("/internal/jobs/nightly", headers=H).json()["roadmaps"]["changed"] == 0


# ---- custom stage ----
def student(state, uid="s1"):
    state["role"] = "student"
    state["uid"] = uid


def with_linux(env):
    c, store, state = env
    recompute(store, c.app.dependency_overrides[get_publisher](), 2026)
    store.set("availability", "cse", {"counts": {"A": 2, "B": 0}, "backOn": {"B": "2026-12-20"}})
    student(state)
    return c, store, state


def post_cs(c, **kw):
    return c.post("/v1/roadmaps/custom-stage", headers=H, json={"roadmapId": "devops", "title": "Linux", **kw})


def test_custom_stage_returns_books_with_availability_and_saves_privately(env):
    c, store, state = with_linux(env)
    r = post_cs(c)
    assert r.status_code == 200
    j = r.json()
    assert j["stage"]["topics"] == ["t-linux"] and j["stage"]["title"] == "Linux"
    by = {b["id"]: b for b in j["books"]}
    assert by["A"]["available"] == 2 and by["B"]["available"] == 0 and by["B"]["backOn"] == "2026-12-20"
    saved = store.get("users/s1/private", "roadmapProgress")["roadmaps"]["devops"]["custom"]
    assert [s["id"] for s in saved] == [j["stage"]["id"]]
    assert store.get("users/s2/private", "roadmapProgress") is None


def test_custom_stage_with_no_books_offers_a_prefilled_request(env):
    c, store, state = with_linux(env)
    j = post_cs(c, title="Basket weaving").json()
    assert j["stage"]["coverage"] == "none" and j["books"] == []
    assert j["request"]["title"] == "Basket weaving" and j["request"]["roadmapStageRef"].startswith("devops/c-")


@pytest.mark.parametrize("title", ["", " ", "a", "x" * 61, "<script>alert(1)</script>", "!!!", "bad\x00title", None, 5])
def test_custom_stage_rejects_bad_titles(env, title):
    c, store, state = with_linux(env)
    r = c.post("/v1/roadmaps/custom-stage", headers=H, json={"roadmapId": "devops", "title": title})
    assert r.status_code == 422
    assert store.get("users/s1/private", "roadmapProgress") is None


def test_custom_stage_unknown_or_draft_roadmap_and_bad_anchor(env):
    c, store, state = with_linux(env)
    assert post_cs(c, roadmapId="nope").status_code == 404
    assert post_cs(c, roadmapId="draft1").status_code == 404
    r = post_cs(c, afterStageId="zzz")
    assert r.status_code == 422 and r.json()["detail"] == "after_stage_invalid"
    assert post_cs(c, afterStageId="s1").status_code == 200


def test_sixth_custom_stage_is_refused_but_other_roadmaps_and_users_are_free(env):
    c, store, state = with_linux(env)
    store.set("roadmaps", "web", {"slug": "web", "title": "Web", "status": "published", "stages": [stage("w1", "HTML", ["t-git"])]})
    for i in range(5):
        assert post_cs(c, title=f"Linux {i}").status_code == 200
        state["tick"] = i
    r = post_cs(c, title="Linux six")
    assert r.status_code == 409 and r.json()["detail"] == "custom_stage_limit"
    assert post_cs(c, roadmapId="web", title="Linux web").status_code == 200
    student(state, "s2")
    assert post_cs(c, title="Linux other user").status_code == 200


def test_custom_stage_burst_is_rate_limited_with_retry_after(env):
    c, store, state = with_linux(env)
    store.set("roadmaps", "r2", {"slug": "r2", "title": "R2", "status": "published", "stages": [stage("w1", "HTML", ["t-git"])]})
    codes = [post_cs(c, roadmapId="devops" if i < 5 else "r2", title=f"Linux {i}").status_code for i in range(8)]
    assert codes[:6] == [200] * 5 + [200] and 429 in codes
    last = post_cs(c, roadmapId="r2", title="Linux again")
    assert last.status_code == 429 and int(last.headers["Retry-After"]) >= 1


def test_custom_stage_needs_a_signed_in_student(env):
    c, store, state = with_linux(env)
    assert c.post("/v1/roadmaps/custom-stage", json={"roadmapId": "devops", "title": "Linux"}).status_code == 401
    store.set("meta", "manifest", {"packs": {}})  # no packs published: suggestions unavailable
    from app.roadmaps.service import reset_corpus_cache
    reset_corpus_cache()
    r = post_cs(c)
    assert r.status_code == 503 and r.json()["detail"] == "suggestions_unavailable"
