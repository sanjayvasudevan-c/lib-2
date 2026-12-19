"""Regression tests: limits, seed guard, pack manifest transactions, the development scheduler."""
import threading
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import body_limit
from app.db.models import User
from app.jobs.dev_scheduler import run_due_jobs
from app.ops.notify import InAppNotifier
from app.packs.publisher import MemoryPackStorage, Publisher, bump_config_version
from main import create_app
from tests.conftest import make_settings
from tests.test_api_permissions import env, loan_for  # noqa: F401 - fixture


def test_private_doc_size_is_capped(env):  # noqa: F811
    big = {"roadmaps": {"r1": {"note": "x" * (300 * 1024)}}}
    r = env.call("s1", "PUT", "/v1/users/me/private/roadmapProgress", json=big)
    assert r.status_code == 413 and r.json()["detail"] == "document_too_large"
    half = {"roadmaps": {"r1": {"a": "x" * (200 * 1024)}}}
    assert env.call("s1", "PUT", "/v1/users/me/private/roadmapProgress", json=half).status_code == 200
    grow = {"roadmaps": {"r2": {"a": "x" * (100 * 1024)}}}  # a merge cannot grow it past the cap either
    assert env.call("s1", "PUT", "/v1/users/me/private/roadmapProgress?merge=true", json=grow).status_code == 413


def test_oversized_request_bodies_are_refused():
    c = TestClient(create_app(make_settings()))
    big = b"x" * (body_limit.MAX_BODY_BYTES + 1)
    assert c.post("/v1/auth/login", content=big).status_code == 413
    assert c.post("/v1/auth/login", content=iter([big[: len(big) // 2], big[len(big) // 2:]])).status_code == 413  # chunked


def test_loan_and_request_lists_are_limited(env):  # noqa: F811
    loan_for(env, "s1", "LIB1:ACC-1")
    loan_for(env, "s1", "LIB1:ACC-3")
    assert len(env.call("adm", "GET", "/v1/lending/loans?limit=1").json()) == 1
    assert len(env.call("adm", "GET", "/v1/lending/requests?limit=1").json()) == 1
    assert env.call("adm", "GET", "/v1/lending/loans?limit=501").status_code == 422


def test_seed_refuses_outside_dev(monkeypatch, capsys):
    import scripts.seed_local as seed

    monkeypatch.setattr(seed, "get_settings", lambda: make_settings())
    monkeypatch.setattr(seed, "migrate", lambda url: pytest.fail("must not touch the database"))
    assert seed.main() == 2
    assert "APP_ENV=dev" in capsys.readouterr().err


def test_seed_keeps_an_existing_accounts_role_and_disabled_flag(db):
    import scripts.seed_local as seed

    sf, _ = db
    seed.seed_accounts(sf, "college.edu")
    with sf() as s, s.begin():
        u = s.get(User, "demo-editor")
        u.role, u.disabled = "student", True
    seed.seed_accounts(sf, "college.edu")
    with sf() as s:
        u = s.get(User, "demo-editor")
        assert (u.role, u.disabled) == ("student", True)


def test_concurrent_publishes_do_not_lose_manifest_entries(db):
    _, store = db
    pub = Publisher(store, MemoryPackStorage())
    names = [f"p{i}" for i in range(8)]
    jobs = [threading.Thread(target=pub.publish_pack, args=(n, {"name": n, "rows": [n]})) for n in names]
    jobs += [threading.Thread(target=bump_config_version, args=(pub,)) for _ in range(4)]
    jobs += [threading.Thread(target=pub.mark_dirty, args=([n],)) for n in names]
    for t in jobs:
        t.start()
    for t in jobs:
        t.join()
    status = pub.status()
    assert set(status["packs"]) == set(names) and all(p["current"] for p in status["packs"].values())
    assert status["configV"] == 4 and set(status["dirty"]) == set(names)


def test_publish_pending_keeps_names_marked_during_the_build(db):
    _, store = db
    pub = Publisher(store, MemoryPackStorage())
    pub.mark_dirty(["a"])

    def build(name):
        pub.mark_dirty(["b"])
        return {"rows": [name]}

    pub.publish_pending(build)
    assert pub.status()["dirty"] == ["b"]


def test_dev_scheduler_sends_reminders_and_writes_stats_once(db):
    sf, store = db
    now = datetime.now(timezone.utc)
    due = now + timedelta(days=1)
    store.set("loans", "L1", {"loanId": "L1", "studentUid": "s1", "status": "active", "bookTitle": "C Book",
                              "dueAt": due.isoformat(), "dueDate": due.date().isoformat(),
                              "borrowedAt": (now - timedelta(days=13)).isoformat()})
    notifier = InAppNotifier(store, lambda: now.isoformat())
    first = run_due_jobs(store, MemoryPackStorage(), notifier, now)
    assert first["morning"] == {"dueSoon": 1, "overdue": 0}
    assert first["nightly"]["students"] == 1 and store.get("userStats", "s1")
    assert not any(isinstance(v, dict) and "error" in v for v in first.values()), first
    assert run_due_jobs(store, MemoryPackStorage(), notifier, now)["morning"] == {"dueSoon": 0, "overdue": 0}
    assert len(store.list("notifications", where=[("uid", "==", "s1")])) == 1
