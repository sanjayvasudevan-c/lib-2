"""Scheduler folds publish-due into morning and nightly (exactly 3 Cloud Scheduler jobs)."""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.cms.deps import get_cms_service, get_optional_cms_service, get_pack_storage, get_publisher, get_store
from app.cms.service import CmsService
from app.cms.store import MemoryStore
from app.ops.deps import get_notifier, get_now
from app.packs.publisher import MemoryPackStorage, Publisher
from main import create_app
from tests.conftest import SA, make_settings, fake_auth, JOB_SECRET

NOW_ISO = "2026-12-12T00:00:00Z"
NOW = datetime(2026, 12, 12, 4, 0, tzinfo=timezone.utc)
H = {"Authorization": "Bearer t", "X-Internal-Secret": JOB_SECRET}


class Rec:
    def send(self, *a, **k):
        pass


def post(**kw):
    return {"clubId": "club-a", "title": "A", "excerpt": "e", "body": "b", "topics": ["linux"], "kind": "article",
            "status": "draft", "version": 0, **kw}


@pytest.fixture
def env(monkeypatch):
    store, st = MemoryStore(), MemoryPackStorage()
    svc = CmsService(store, Publisher(store, st), lambda: {"T1"}, lambda: NOW_ISO)
    app = create_app(make_settings())
    app.dependency_overrides[get_cms_service] = lambda: svc
    app.dependency_overrides[get_optional_cms_service] = lambda: svc
    app.dependency_overrides[get_publisher] = lambda: svc.publisher
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_pack_storage] = lambda: st
    app.dependency_overrides[get_notifier] = lambda: Rec()
    app.dependency_overrides[get_now] = lambda: NOW
    store.set("topics", "linux", {"slug": "linux", "name": "Linux", "status": "published", "version": 1})
    store.set("clubs", "club-a", {"slug": "club-a", "name": "A", "description": "d", "status": "published", "version": 1})
    store.set("posts", "p1", post(publishAt="2026-12-11T00:00:00Z"))
    store.set("posts", "p2", post(publishAt="2026-12-13T00:00:00Z"))
    fake_auth(monkeypatch, {"uid": "u1", "email": "a@college.edu", "email_verified": True, "role": "admin"})
    return TestClient(app), store, app


def test_morning_runs_publish_due(env):
    c, store, _ = env
    r = c.post("/internal/jobs/morning", headers=H)
    assert r.status_code == 200 and r.json()["publishDue"]["published"] == ["p1"]
    assert store.get("posts", "p1")["status"] == "published" and store.get("posts", "p2")["status"] == "draft"


def test_nightly_runs_publish_due(env):
    c, store, _ = env
    r = c.post("/internal/jobs/nightly", headers=H)
    assert r.status_code == 200 and r.json()["publishDue"]["published"] == ["p1"]
    assert store.get("posts", "p1")["status"] == "published"


def test_publish_due_twice_is_noop(env):
    c, _, _ = env
    assert c.post("/internal/jobs/morning", headers=H).json()["publishDue"]["published"] == ["p1"]
    assert c.post("/internal/jobs/nightly", headers=H).json()["publishDue"]["published"] == []


def test_morning_still_sends_reminders_when_publishing_unavailable(env):
    c, _, app = env
    app.dependency_overrides[get_optional_cms_service] = lambda: None
    r = c.post("/internal/jobs/morning", headers=H)
    assert r.status_code == 200 and r.json()["publishDue"] == {"skipped": "storage_not_configured"}
    assert "dueSoon" in r.json()


def test_manual_publish_due_stays_admin_only(env, monkeypatch):
    c, _, _ = env
    assert c.post("/v1/admin/content/run-due").status_code == 401
    fake_auth(monkeypatch, {"uid": "s", "email": "s@college.edu", "email_verified": True})
    assert c.post("/v1/admin/content/run-due", headers=H).status_code == 403
