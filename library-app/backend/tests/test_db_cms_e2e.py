"""End to end on PostgreSQL: import, publish, rollback, remove samples, re-import (all mock data)."""
import json
from pathlib import Path

import pytest

from app.cms.books_json import import_books_json
from app.cms.importers import import_items, parse_rows_csv
from app.cms.register import register_apply
from app.cms.service import CmsService
from app.packs.rebuild import build_named_pack
from app.packs.publisher import MemoryPackStorage, Publisher

FIX = Path(__file__).resolve().parents[2] / "seed" / "fixtures"
CONTENT = {n: json.loads((FIX / "cms-content" / f"{n}.json").read_text()) for n in ("clubs", "topics", "posts", "others")}
BOOKS = json.loads((FIX / "books-json-sample.json").read_text())
TITLES = parse_rows_csv((FIX / "register-titles-sample.csv").read_text(encoding="utf-8"))
COPIES = parse_rows_csv((FIX / "register-copies-sample.csv").read_text(encoding="utf-8"))
EXTRA_IDS = {"T4046", "T4134", "T3388", "T3568", "T1551", "T1326", "T1203", "T0934"}


@pytest.fixture
def env(db):
    _, store = db
    storage = MemoryPackStorage()
    pub = Publisher(store, storage)
    svc = CmsService(store, pub, lambda: set(store.list_ids("titles")) | EXTRA_IDS, lambda: "2026-12-12T00:00:00Z")
    return store, svc, pub


def manifest(store):
    return store.get("meta", "manifest")["packs"]


def test_whole_flow(env):
    store, svc, pub = env
    # register import, diff first then apply
    out = register_apply(store, TITLES, COPIES)
    assert out["written"] > 0 and len(store.list_ids("books")) == 12

    # books.json in publish mode: 1 verified published, 2 to review, ghost rejected
    r = import_books_json(svc, BOOKS, mode="publish", actor="a")
    assert r.published == ["T4046"] and [x["key"] for x in r.rejected] == ["T9999"]
    approved = svc.approve("titleContent", ["T4134", "T3388"], "a")
    assert all(o.ok for o in approved)

    # content seeds, all mock except one real club
    for t, rows in (("club", CONTENT["clubs"]), ("topic", CONTENT["topics"])):
        assert not import_items(svc, t, rows, actor="a").rejected
    for t, rows in CONTENT["posts"].items():
        assert not import_items(svc, t, rows, actor="a").rejected
    for t, rows in CONTENT["others"].items():
        assert not import_items(svc, t, rows, actor="a").rejected
    for t, col in (("club", "clubs"), ("topic", "topics"), ("article", "posts"), ("podcast", "posts"), ("reel", "reels"), ("roadmap", "roadmaps"), ("weeklyIssue", "weeklyIssues")):
        ids = [d["id"] for d in store.list(col) if d.get("status") != "published" and d.get("kind", t) == t]
        if ids:
            assert all(o.ok for o in svc.approve(t, ids, "a")), t
    pub.mark_dirty(["catalog"])
    pub.publish_pending(lambda n: build_named_pack(n, store))
    m = manifest(store)
    for name in ("content", "chapters", "topics", "hub", "reels", "roadmaps", "weekly-2026-W50", "catalog"):
        assert name in m, name

    # roll back hub one version and re-publish: versions stay monotonic
    v = m["hub"]["v"]
    pub.rollback("hub")
    assert manifest(store)["hub"]["v"] == v - 1
    svc._rebuild({"hub"}, False)
    assert manifest(store)["hub"]["v"] == v + 1  # versions never go backwards

    # remove sample content: the real club survives, packs rebuilt, second run is a no-op
    first = svc.remove_samples("a")
    assert first["archived"] > 0
    assert store.get("clubs", "real-club")["status"] == "published"
    assert store.get("clubs", "sample-tech-circle")["status"] == "archived"
    assert svc.remove_samples("a")["archived"] == 0

    # re-import the same books.json: nothing is written and an admin-edited title is skipped
    store.set("titleContent", "T4046", {"updatedAt": "2027-01-01T00:00:00Z"}, merge=True)
    n_before = len(store.list_ids("titleContent"))
    r2 = import_books_json(svc, BOOKS, mode="draft", actor="a")
    assert {"key": "T4046", "reason": "admin_edited"} in r2.skipped
    assert not r2.created and not r2.updated
    assert n_before == len(store.list_ids("titleContent"))
