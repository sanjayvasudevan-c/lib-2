import pytest
from fastapi.testclient import TestClient

from app.cms.deps import get_cms_service, get_store
from app.cms.service import CmsService, ContentInvalid
from app.cms.store import MemoryStore
from app.packs.publisher import MemoryPackStorage, Publisher
from main import create_app
from tests.conftest import make_settings, fake_auth

OK = {"loanDays": 21, "renewalDays": 7, "maxRenewals": 2, "reminderLeadDays": 2, "overdueRepeatDays": 4, "overdueMaxNotices": 3}


@pytest.fixture
def env(monkeypatch):
    store = MemoryStore()
    svc = CmsService(store, Publisher(store, MemoryPackStorage()), lambda: set(), lambda: "2026-12-12T00:00:00Z")
    app = create_app(make_settings())
    app.dependency_overrides[get_cms_service] = lambda: svc
    app.dependency_overrides[get_store] = lambda: store

    def as_(**claims):
        fake_auth(monkeypatch, {"uid": "u1", "email": "a@college.edu", "email_verified": True, **claims})
        return {"Authorization": "Bearer t"}

    return TestClient(app), store, svc, as_


def test_save_writes_config_rules_and_audits(env):
    c, store, svc, as_ = env
    r = c.post("/v1/admin/loan-rules", json={"value": OK}, headers=as_(role="admin"))
    assert r.status_code == 200 and r.json()["rules"] == OK
    assert store.get("config", "rules") == OK
    assert any(d["action"] == "loanRules.save" for d in store.data["auditLog"].values())


@pytest.mark.parametrize("bad,field", [({"loanDays": 0}, "loanDays"), ({"maxRenewals": 9}, "maxRenewals")])
def test_invalid_value_is_422_and_writes_nothing(env, bad, field):
    c, store, svc, as_ = env
    r = c.post("/v1/admin/loan-rules", json={"value": {**OK, **bad}}, headers=as_(role="admin"))
    assert r.status_code == 422 and [field, "out_of_range"] in r.json()["issues"]
    assert store.get("config", "rules") is None


def test_missing_field_is_rejected(env):
    c, store, svc, as_ = env
    r = c.post("/v1/admin/loan-rules", json={"value": {k: v for k, v in OK.items() if k != "renewalDays"}}, headers=as_(role="admin"))
    assert r.status_code == 422 and ["renewalDays", "required"] in r.json()["issues"]


@pytest.mark.parametrize("claims,code", [({}, 403), ({"role": "editor"}, 403), ({"role": "club_owner", "clubId": "x"}, 403)])
def test_only_admin_may_save(env, claims, code):
    c, store, svc, as_ = env
    assert c.post("/v1/admin/loan-rules", json={"value": OK}, headers=as_(**claims)).status_code == code
