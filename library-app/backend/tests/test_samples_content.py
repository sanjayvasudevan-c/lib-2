import json

import pytest

from app.cms.service import CmsService
from app.cms.store import MemoryStore
from app.packs.publisher import MemoryPackStorage, Publisher
from app.samples.content import SEED_ROOT, SeedError, check_rows, load_content, read_seed_dir

FIX = SEED_ROOT / "fixtures" / "cms-content"
TITLES = {"T4046", "T4134", "T3388", "T3568", "T1551", "T1326", "T1203", "T0934"}


def make():
    store = MemoryStore()
    svc = CmsService(store, Publisher(store, MemoryPackStorage()), lambda: set(TITLES), lambda: "2026-12-12T00:00:00Z")
    return store, svc


def test_reads_fixture_dir_types():
    got = read_seed_dir(FIX)
    assert set(got) == {"club", "topic", "article", "podcast", "reel", "roadmap", "weeklyIssue"}


def test_check_rows_flags_non_mock():
    assert check_rows({"club": [{"slug": "x"}]}) == ["club[0]: isMock must be true"]
    assert check_rows({"club": [{"slug": "x", "isMock": True}]}) == []


def test_bad_files_raise(tmp_path):
    (tmp_path / "bogus.json").write_text("[]")
    with pytest.raises(SeedError):
        read_seed_dir(tmp_path)
    (tmp_path / "bogus.json").write_text("{nope")
    with pytest.raises(SeedError, match="invalid JSON"):
        read_seed_dir(tmp_path)
    (tmp_path / "bogus.json").write_text(json.dumps({"mystery": []}))
    with pytest.raises(SeedError, match="unknown content type"):
        read_seed_dir(tmp_path)


def test_dry_run_writes_nothing():
    store, svc = make()
    rep = load_content(svc, [FIX], apply=False)
    assert store.writes == 0 and rep["club"]["rows"] == 2 and rep["club"]["skippedNotMock"] == 1


def test_apply_publishes_then_is_unchanged():
    store, svc = make()
    first = load_content(svc, [FIX], apply=True)
    assert first["club"]["created"] == 1 and first["topic"]["published"] > 0
    assert store.get("clubs", "sample-tech-circle")["status"] == "published"
    assert store.get("clubs", "real-club") is None  # not mock: skipped
    again = load_content(svc, [FIX], apply=True)
    assert all(v.get("created", 0) == 0 and v.get("updated", 0) == 0 for v in again.values())


def test_missing_title_is_rejected_not_crash(tmp_path):
    (tmp_path / "reel.json").write_text(json.dumps([{"id": "r1", "headline": "H", "topics": ["linux"], "type": "fact",
        "titleId": "T9999", "ctaKind": "title", "ctaId": "T9999", "isMock": True}]))
    store, svc = make()
    rep = load_content(svc, [tmp_path], apply=True)
    assert rep["reel"]["rejected"] and rep["reel"]["created"] == 0


def test_topics_then_content_has_zero_rejections():
    """A store holding only the vocabulary and the catalog ids must accept every lane seed."""
    import csv

    from app.cms.service import CmsService
    from app.cms.store import MemoryStore
    from app.packs.publisher import MemoryPackStorage, Publisher

    store = MemoryStore()
    repo = SEED_ROOT.parent
    with open(repo.parent / "data" / "titles.csv", encoding="utf-8", newline="") as f:
        ids = {r["Title_ID"] for r in csv.DictReader(f)}
    with open(SEED_ROOT / "topics" / "topics.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            store.set("topics", r["slug"], {"slug": r["slug"], "name": r["name"], "status": "published", "version": 1})
    svc = CmsService(store, Publisher(store, MemoryPackStorage()), lambda: ids, lambda: "2026-12-12T00:00:00Z")
    content = load_content(svc, apply=True)
    assert {t: v["rejected"] for t, v in content.items() if v["rejected"]} == {}
    assert content["reel"]["rows"] > 0 and content["roadmap"]["rows"] > 0 and content["weeklyIssue"]["rows"] > 0
