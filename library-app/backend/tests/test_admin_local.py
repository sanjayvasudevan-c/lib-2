import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.cms.store import MemoryStore
from app.packs.publisher import MemoryPackStorage

PATH = Path(__file__).resolve().parents[1] / "admin_local.py"
spec = importlib.util.spec_from_file_location("admin_local", PATH)
AL = importlib.util.module_from_spec(spec)
spec.loader.exec_module(AL)

PACKS = MemoryPackStorage()


def run(cmd, store, now=None, storage=PACKS):
    return AL.run_command(cmd, store, now, storage)


NOW = datetime(2026, 12, 12, 4, 0, tzinfo=timezone.utc)


def post(**kw):
    return {"clubId": "club-a", "title": "A", "excerpt": "e", "body": "b", "topics": ["linux"], "kind": "article",
            "status": "draft", "version": 0, **kw}


def seeded():
    store = MemoryStore()
    store.set("topics", "linux", {"slug": "linux", "name": "Linux", "status": "published", "version": 1})
    store.set("clubs", "club-a", {"slug": "club-a", "name": "A", "description": "d", "status": "published", "version": 1})
    store.set("posts", "p1", post(publishAt="2026-12-11T00:00:00Z"))
    store.set("posts", "p2", post(publishAt="2026-12-13T00:00:00Z"))
    return store


def test_run_due_publishes_only_what_is_due_and_is_idempotent():
    store = seeded()
    first = run("run-due", store, NOW)
    assert first == {"published": ["p1"], "failed": []}
    assert store.get("posts", "p1")["status"] == "published" and store.get("posts", "p2")["status"] == "draft"
    assert run("run-due", store, NOW) == {"published": [], "failed": []}


def test_publish_pending_publishes_and_a_second_run_is_a_no_op():
    store, packs = seeded(), MemoryPackStorage()
    run("run-due", store, NOW, packs)
    first = run("publish-pending", store, NOW, packs)
    assert first["published"] == [] or all(r["changed"] for r in first["published"])
    assert first["roadmaps"] == {"skipped": "catalog_pack_missing"} and first["assistant"] == {"changed": True}
    hub = store.get("meta", "manifest")["packs"]["hub"]
    assert packs.read("hub", hub["v"])
    second = run("publish-pending", store, NOW, packs)
    assert second == {"published": [], "roadmaps": {"skipped": "catalog_pack_missing"}, "assistant": {"changed": False}}
    assert store.get("meta", "manifest")["packs"]["hub"]["v"] == hub["v"]


def test_weekly_draft_offline_uses_fixtures_only(monkeypatch):
    import urllib.request

    def boom(*a, **k):
        raise AssertionError("network used")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    store = seeded()
    out = run("weekly-draft-offline", store, NOW)
    assert out["techWeekly"]["candidates"] > 0


def test_recompute_roadmaps_skips_without_a_catalog_pack():
    out = run("recompute-roadmaps", MemoryStore(), NOW)
    assert out.get("skipped") == "catalog_pack_missing"


def test_unknown_command_is_refused():
    with pytest.raises(AL.AdminLocalError):
        run("nope", MemoryStore())
