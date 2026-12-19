from datetime import datetime, timezone

import pytest

from app.cms.store import MemoryStore
from app.jobs import news_sources as ns
from app.jobs.tech_weekly import MockModel, build_candidates, canonical_url, dedup, iso_week, overlaps_source, run_draft, safe_note, score_item

NOW = datetime(2026, 12, 14, 6, 0, tzinfo=timezone.utc)  # a Monday, ISO week 51


def test_canonical_url_strips_trackers_www_fragment_slash_and_forces_https():
    assert canonical_url("http://www.Example.org/a/b/?utm_source=x&id=2&fbclid=z#top") == "https://example.org/a/b?id=2"


def test_dedup_by_url_and_title():
    items = [{"title": "A  Story", "url": "https://example.org/a?utm_x=1"}, {"title": "Other", "url": "https://www.example.org/a/"},
             {"title": "a story!", "url": "https://example.org/z"}, {"title": "Fine", "url": "https://example.org/f"}]
    out = dedup(items)
    assert [i["title"] for i in out] == ["A  Story", "Fine"]
    assert out[0]["url"] == "https://example.org/a"


def test_score_prefers_student_useful_and_penalises_funding_news():
    good = {"kind": "news", "title": "Free beginner tutorial on Git", "points": 100, "topics": []}
    noise = {"kind": "news", "title": "Startup raises funding at new valuation", "points": 100, "topics": []}
    assert score_item(good, NOW) > score_item(noise, NOW)
    assert score_item({"kind": "repo", "title": "x", "stars": 4000, "license": "MIT"}, NOW) > score_item({"kind": "repo", "title": "x", "stars": 10}, NOW)


def test_iso_week():
    assert iso_week(NOW) == "2026-W51"


def test_overlap_guard_and_safe_note_replaces_copied_text():
    src = {"kind": "news", "title": "The quick brown fox jumps over the lazy dog today", "summary": ""}

    class Copycat:
        def write_note(self, item):
            return {"note": "the quick brown fox jumps over the lazy dog", "topics": []}

    assert overlaps_source("the quick brown fox jumps over", src["title"])
    assert not overlaps_source("a different sentence entirely here", src["title"])
    out = safe_note(Copycat(), src)
    assert not overlaps_source(out["note"], src["title"])


def test_safe_note_survives_model_error_and_too_long_note():
    class Boom:
        def write_note(self, item):
            raise RuntimeError("x")

    class Long:
        def write_note(self, item):
            return {"note": "x" * 300, "topics": []}

    it = {"kind": "repo", "title": "t", "summary": ""}
    assert safe_note(Boom(), it)["note"]
    assert len(safe_note(Long(), it)["note"]) <= 240


def test_mock_model_is_deterministic():
    it = {"kind": "news", "title": "t", "topics": ["linux-unix"]}
    assert MockModel().write_note(it) == MockModel().write_note(it)


def test_fixture_candidates_are_deduped_scored_and_short():
    cands = build_candidates([ns.FixtureSource()], MockModel(), NOW)
    urls = [c["url"] for c in cands]
    assert len(urls) == len(set(urls))
    assert sum(1 for u in urls if "containers-intro" in u) == 1
    assert all(c["note"] and len(c["note"]) <= 240 and c["url"].startswith("https://example.org") for c in cands)
    assert [c["score"] for c in cands] == sorted((c["score"] for c in cands), reverse=True)
    assert {"news", "repo"} <= {c["kind"] for c in cands}


def test_a_failing_source_is_skipped():
    class Bad:
        name = "bad"

        def fetch(self, now):
            raise OSError("down")

    assert build_candidates([Bad(), ns.FixtureSource()], MockModel(), NOW)


def test_run_draft_creates_draft_never_published():
    store = MemoryStore()
    out = run_draft(store, [ns.FixtureSource()], MockModel(), NOW)
    assert out["status"] == "created" and out["week"] == "2026-W51"
    d = store.get("weeklyIssues", "2026-W51")
    assert d["status"] == "draft" and d["items"] == [] and len(d["candidates"]) == out["candidates"] > 0


def test_rerun_keeps_admin_items_and_skips_published():
    store = MemoryStore()
    run_draft(store, [ns.FixtureSource()], MockModel(), NOW)
    store.set("weeklyIssues", "2026-W51", {"items": [{"title": "picked"}], "intro": "mine"}, merge=True)
    assert run_draft(store, [ns.FixtureSource()], MockModel(), NOW)["status"] == "updated"
    d = store.get("weeklyIssues", "2026-W51")
    assert d["items"] == [{"title": "picked"}] and d["intro"] == "mine" and d["candidates"]
    store.set("weeklyIssues", "2026-W51", {"status": "published"}, merge=True)
    before = store.get("weeklyIssues", "2026-W51")
    assert run_draft(store, [ns.FixtureSource()], MockModel(), NOW)["status"] == "skipped"
    assert store.get("weeklyIssues", "2026-W51") == before


def test_default_sources_are_offline_unless_live_flag(monkeypatch):
    monkeypatch.delenv("TECH_WEEKLY_LIVE", raising=False)
    assert [type(s).__name__ for s in ns.default_sources()] == ["FixtureSource"]
    monkeypatch.setenv("TECH_WEEKLY_LIVE", "0")
    assert [type(s).__name__ for s in ns.default_sources()] == ["FixtureSource"]
    monkeypatch.setenv("TECH_WEEKLY_LIVE", "1")
    assert [type(s).__name__ for s in ns.default_sources()] == ["GitHubSource", "HackerNewsSource", "RssSource"]


def test_live_sources_parse_with_injected_http_never_the_network():
    gh = '{"items":[{"full_name":"a/b","html_url":"https://github.com/a/b","description":"d","stargazers_count":60,"language":"Go","license":{"spdx_id":"MIT"},"created_at":"2026-12-10T00:00:00Z"}]}'
    hn = '{"hits":[{"title":"T","url":"https://e.org/x","points":200,"created_at":"2026-12-11T00:00:00Z"},{"title":"no url","url":null}]}'
    rss = "<rss><channel><item><title>R</title><link>https://e.org/r</link><description>&lt;b&gt;hi&lt;/b&gt;</description></item></channel></rss>"
    calls = []

    def fake(url, headers=None):
        calls.append(url)
        return gh if "github" in url else hn if "algolia" in url else rss

    assert ns.GitHubSource(fake).fetch(NOW)[0]["stars"] == 60
    assert [i["title"] for i in ns.HackerNewsSource(fake).fetch(NOW)] == ["T"]
    assert ns.RssSource([("Blog", "https://e.org/feed")], fake).fetch(NOW)[0]["title"] == "R"
    assert len(calls) == 3


@pytest.fixture(autouse=True)
def _no_live(monkeypatch):
    monkeypatch.delenv("TECH_WEEKLY_LIVE", raising=False)
