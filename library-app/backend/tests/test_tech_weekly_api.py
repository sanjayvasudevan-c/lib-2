from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.api.v1.lanes.v6 import get_news_sources
from app.cms.deps import get_store
from app.cms.service import CmsService
from app.cms.store import MemoryStore
from app.jobs import news_sources as ns
from app.ops.deps import get_now
from app.packs.publisher import MemoryPackStorage, Publisher
from main import create_app
from tests.conftest import make_settings, fake_auth, JOB_SECRET

NOW = datetime(2026, 12, 14, 6, 0, tzinfo=timezone.utc)
GOOD = {"uid": "u1", "email": "x@college.edu", "email_verified": True}


@pytest.fixture
def env(monkeypatch):
    store = MemoryStore()
    app = create_app(make_settings())
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_now] = lambda: NOW
    app.dependency_overrides[get_news_sources] = lambda: [ns.FixtureSource()]

    def as_(**claims):
        fake_auth(monkeypatch, {**GOOD, **claims})
        return {"Authorization": "Bearer t"}

    return TestClient(app), store, as_


@pytest.mark.parametrize("claims,code", [({"role": "admin"}, 200), ({"role": "editor"}, 200), ({"role": "club_owner", "clubId": "c"}, 403), ({}, 403)])
def test_draft_route_roles(env, claims, code):
    client, store, as_ = env
    r = client.post("/v1/admin/tech-weekly/draft", headers=as_(**claims))
    assert r.status_code == code
    if code == 200:
        assert r.json()["status"] == "created" and store.get("weeklyIssues", "2026-W51")["status"] == "draft"


def test_draft_route_needs_login(env):
    assert env[0].post("/v1/admin/tech-weekly/draft").status_code in (401, 403)


def test_publishing_an_issue_keeps_candidates_out_of_the_student_pack():
    from app.packs.content import weekly_rows

    issue = {"id": "2026-W51", "week": "2026-W51", "status": "published", "items": [], "candidates": [{"title": "x"}], "candidatesAt": "t", "version": 1}
    row = weekly_rows(issue)[0]
    assert "candidates" not in row and "candidatesAt" not in row and row["week"] == "2026-W51"
    assert weekly_rows({**issue, "status": "draft"}) == []


def test_internal_weekly_job_drafts_offline_and_needs_scheduler_identity(monkeypatch):
    from tests.conftest import SA

    store = MemoryStore()
    app = create_app(make_settings())
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_now] = lambda: NOW
    monkeypatch.delenv("TECH_WEEKLY_LIVE", raising=False)
    c = TestClient(app)
    assert c.post("/internal/jobs/weekly").status_code in (401, 403)
    r = c.post("/internal/jobs/weekly", headers={"X-Internal-Secret": JOB_SECRET})
    assert r.status_code == 200 and r.json()["techWeekly"]["status"] == "created"
    assert store.get("weeklyIssues", "2026-W51")["status"] == "draft"
