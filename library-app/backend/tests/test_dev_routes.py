"""Dev routes: absent in prod, admin only in dev."""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.cms.deps import get_optional_cms_service, get_store
from app.cms.store import MemoryStore
from app.ops.deps import get_notifier, get_now
from main import create_app
from tests.conftest import fake_auth, make_settings
from tests.test_samples_loans import seeded

H = {"Authorization": "Bearer t"}
NOW = datetime(2026, 12, 12, 4, 0, tzinfo=timezone.utc)
ROUTES = [("get", "/v1/dev/health"), ("post", "/v1/dev/jobs/morning"), ("post", "/v1/dev/jobs/nightly"),
          ("post", "/v1/dev/jobs/publish-due"), ("post", "/v1/dev/samples/step/loans")]


class Rec:
    def send(self, *a, **k):
        pass


def build(app_env, monkeypatch, role="admin"):
    app = create_app(make_settings(app_env=app_env))
    store = MemoryStore()
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_optional_cms_service] = lambda: None
    app.dependency_overrides[get_notifier] = lambda: Rec()
    app.dependency_overrides[get_now] = lambda: NOW
    fake_auth(monkeypatch, {"uid": "u1", "email": "a@college.edu", "email_verified": True, "role": role})
    return TestClient(app), store


@pytest.mark.parametrize("method,path", ROUTES)
def test_prod_has_no_dev_routes(monkeypatch, method, path):
    c, _ = build("prod", monkeypatch)
    assert getattr(c, method)(path, headers=H).status_code == 404
    assert getattr(c, method)(path).status_code == 404


def test_auth_matrix(monkeypatch):
    c, _ = build("dev", monkeypatch)
    assert c.post("/v1/dev/jobs/morning").status_code == 401
    c, _ = build("dev", monkeypatch, role="student")
    assert c.post("/v1/dev/jobs/morning", headers=H).status_code == 403


def test_jobs_run_for_admin(monkeypatch):
    c, _ = build("dev", monkeypatch)
    m = c.post("/v1/dev/jobs/morning", headers=H).json()
    assert {"dueSoon", "overdue", "publishDue"} <= set(m)
    n = c.post("/v1/dev/jobs/nightly", headers=H).json()
    assert "students" in n and "publishDue" in n
    assert c.post("/v1/dev/jobs/publish-due", headers=H).json() == {"publishDue": {"skipped": "storage_not_configured"}}
    assert c.post("/v1/dev/jobs/weekly", headers=H).status_code == 404


def test_health(monkeypatch):
    c, _ = build("dev", monkeypatch)
    h = c.get("/v1/dev/health", headers=H).json()
    assert h["database"] == {"ok": True, "detail": "reachable"} and h["appEnv"] == "dev"


def test_sample_loans_load_and_clear(monkeypatch):
    c, store = build("dev", monkeypatch)
    for k, v in seeded().data.items():
        store.data[k] = v
    r = c.post("/v1/dev/samples/step/loans", headers=H)
    assert r.status_code == 200 and r.json()["result"]["created"] == 7
    assert c.post("/v1/dev/samples/step/loans", headers=H).json()["result"]["created"] == 0
    assert c.post("/v1/dev/samples/step/bogus", headers=H).status_code == 404
    assert c.post("/v1/dev/samples/step/content", headers=H).json()["detail"] == "storage_not_configured"
    assert c.post("/v1/dev/samples/clear", headers=H).json()["loans"] == 6
    assert all(v == 0 for v in c.post("/v1/dev/samples/clear", headers=H).json().values())
