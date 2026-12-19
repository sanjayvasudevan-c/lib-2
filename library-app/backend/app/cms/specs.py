"""Field-spec tables: the second implementation of frontend/src/cms/specs (kept in step by shared fixtures
and seed/fixtures/cms-spec-shape.json)."""
from __future__ import annotations

import re


from .types import ContentSpec, Ctx, Issue
from .validate import is_https, parse_iso


def F(key: str, kind: str, **kw) -> dict:
    d = {"key": key, "kind": kind}
    d.update({k: v for k, v in kw.items() if v is not None})
    return d


def tags(key, **kw):
    return F(key, "tags", max=120, **kw)


def txt(key, max, required=False):
    return F(key, "text", max=max, required=required)


# ---- club / topic / settings ----
club = ContentSpec("club", "clubs", "slug", [
    txt("name", 80, True), F("slug", "text", required=True, pattern="slug", max=60), txt("tagline", 120),
    F("description", "longtext", required=True, max=2000), F("logoUrl", "image"),
    F("links", "list", maxItems=6, of=[txt("label", 40, True), F("url", "url", required=True)]),
    txt("contactEmail", 120), F("order", "number", min=0, max=999),
], title_key="name")

topic = ContentSpec("topic", "topics", "slug", [
    F("slug", "text", required=True, pattern="slug", max=60), txt("name", 60, True),
    F("aliases", "tags", maxItems=12), F("parent", "text", pattern="slug", max=60), F("ddcPrefixes", "tags"),
    F("freeResources", "list", maxItems=5, of=[
        txt("label", 80, True), F("url", "url", required=True),
        F("kind", "select", options=["article", "video", "docs", "course"])]),
], title_key="name")


def _num(key, mn, mx):
    return F(key, "number", required=True, min=mn, max=mx)


_settings_fields = [
    F("quietStart", "text", required=True, pattern="hhmm"), F("quietEnd", "text", required=True, pattern="hhmm"),
    _num("reelSessionSize", 3, 20), _num("reelSessionsPerDay", 1, 10), _num("assistantDailyLimit", 1, 100),
    _num("xpWeeklyCap", 0, 2000),
    F("ambientDefault", "select", required=True, options=["soft-pad", "rain-hush", "warm-drone", "night-bells"]),
]
settings = ContentSpec("settings", "config", "app", _settings_fields, title_key="quietStart")

# Loan and reminder rules (config/rules). The bounds are mirrored in app.ops.core.RULE_BOUNDS.
loan_rules = ContentSpec("loanRules", "config", "rules", [
    _num("loanDays", 1, 60), _num("renewalDays", 1, 30), _num("maxRenewals", 0, 3),
    _num("reminderLeadDays", 0, 7), _num("overdueRepeatDays", 1, 30), _num("overdueMaxNotices", 0, 10),
], title_key="loanDays")

# ---- posts ----
_club = F("clubId", "text", required=True, refKind="club", max=80)
_title = txt("title", 120, True)
_topics = F("topics", "topicRefs", minItems=1)
_linked = F("linkedTitleIds", "titleRefs")


def _excerpt(required):
    return F("excerpt", "longtext", required=required, max=280)


article = ContentSpec("article", "posts", "id", [
    _club, _title, _excerpt(True), F("body", "markdown", required=True, max=20000), _topics, _linked,
    F("linkedRoadmapIds", "tags"), F("coverUrl", "image"),
], title_key="title")

podcast = ContentSpec("podcast", "posts", "id", [
    _club, _title, _excerpt(True), F("showNotes", "markdown", max=20000),
    F("audioUrl", "url", required=True), F("durationMin", "number", min=1, max=600), _topics, _linked,
], title_key="title")


def _event_extra(value: dict, ctx: Ctx) -> list[Issue]:
    if not ctx.publishing or not ctx.now or not isinstance(value.get("eventAt"), str):
        return []
    at, now = parse_iso(value["eventAt"]), parse_iso(ctx.now)
    return [("eventAt", "past_date")] if at is not None and now is not None and at < now else []


event = ContentSpec("event", "posts", "id", [
    _club, _title, _excerpt(False), F("eventAt", "date", required=True), txt("venue", 120), F("linkUrl", "url"),
    F("topics", "topicRefs"), _linked,
], extra=_event_extra, title_key="title")

# ---- titleContent ----


MAX_NOTE_WORDS = 150  # V9a: a chapter note is at most 150 words


def _tc_extra(value: dict, ctx: Ctx) -> list[Issue]:
    out: list[Issue] = []
    sim = value.get("similar")
    if isinstance(sim, list) and isinstance(value.get("titleId"), str):
        out += [(f"similar.{i}", "bad_ref") for i, s in enumerate(sim) if s == value["titleId"]]
    notes = value.get("chapterNotes")
    if isinstance(notes, list):
        seen: set = set()
        for i, note in enumerate(notes):
            if not isinstance(note, dict):
                continue
            if isinstance(note.get("summary"), str) and len(note["summary"].split()) > MAX_NOTE_WORDS:
                out.append((f"chapterNotes.{i}.summary", "too_long"))
            n = note.get("n")
            if isinstance(n, (int, float)) and not isinstance(n, bool):
                if n in seen:
                    out.append((f"chapterNotes.{i}.n", "duplicate"))
                seen.add(n)
    return out


title_content = ContentSpec("titleContent", "titleContent", "titleId", [
    F("titleId", "text", required=True, refKind="title", max=20), F("summary", "longtext", required=True, max=4000),
    F("chapters", "list", maxItems=80, of=[F("", "text", max=200)]),
    tags("keyTopics", maxItems=20), tags("prerequisites", maxItems=10),
    F("difficulty", "select", options=["Beginner", "Intermediate", "Advanced"]),
    tags("subjectsServed", maxItems=12), F("bestFor", "longtext", max=600), txt("hook", 280), tags("moodTags", maxItems=10),
    F("hotspots", "list", maxItems=8, of=[txt("concept", 300, True), txt("angle", 400)]),
    F("facts", "list", maxItems=8, of=[F("", "text", max=400)]),
    F("similar", "titleRefs", maxItems=8),
    F("verification", "select", required=True, options=["verified", "partial", "unverified"]),
    txt("editionNote", 600), F("sources", "list", maxItems=8, of=[F("", "url")]),
    # V9a: optional per-chapter notes (empty today); filled later by a CMS import.
    F("chapterNotes", "list", maxItems=80, of=[
        F("n", "number", required=True, min=1, max=200), txt("title", 200, True),
        F("summary", "longtext", required=True, max=1100)]),
], extra=_tc_extra, title_key="titleId")

# ---- reel ----
REEL_TYPES = ["hook", "fact", "concept", "quiz", "stat", "analogy", "myth", "where", "roadmap", "club"]
CTA_KINDS = ["title", "stage", "post", "issue", "url"]


def _bullets(**kw):
    return F("bullets", "list", of=[F("", "text", max=90)], **kw)


def _reel_extra(value: dict, ctx: Ctx) -> list[Issue]:
    out: list[Issue] = []

    def s(k):
        return value[k] if isinstance(value.get(k), str) else ""

    if value.get("type") == "fact":
        by_title = s("titleId") != "" and (ctx.title_ids is None or s("titleId") in ctx.title_ids)
        if s("sourceUrl") == "" and not by_title:
            out.append(("sourceUrl", "source_required"))
    kind = s("ctaKind")
    if kind != "" and kind in CTA_KINDS:
        cid = s("ctaId")
        if cid == "":
            out.append(("ctaId", "required"))
        elif kind == "url":
            if not is_https(cid):
                out.append(("ctaId", "bad_url"))
        else:
            st = {"title": ctx.title_ids, "stage": ctx.stage_ids, "post": ctx.post_ids}.get(kind, ctx.issue_ids)
            if st is not None and cid not in st:
                out.append(("ctaId", "bad_ref"))
    return out


_title_req = F("titleId", "text", required=True, refKind="title", max=20)
reel = ContentSpec("reel", "reels", "id", [
    F("type", "select", required=True, options=REEL_TYPES),
    F("layout", "select", options=["gradient", "cover", "split", "stat"]), txt("palette", 20),
    txt("headline", 90, True), F("body", "longtext", max=220), _bullets(maxItems=6),
    F("titleId", "text", refKind="title", max=20), F("ctaKind", "select", options=CTA_KINDS), txt("ctaId", 200),
    txt("sourceNote", 200), F("sourceUrl", "url"), F("topics", "topicRefs", minItems=1),
    F("ambient", "select", options=["soft-pad", "rain-hush", "warm-drone", "night-bells"]),
    F("durationHintSec", "number", min=3, max=60),
], variant_key="type", variants={
    "hook": [_title_req], "fact": [], "concept": [_bullets(minItems=2, maxItems=4)],
    "quiz": [txt("front", 140, True), txt("back", 140, True)],
    "stat": [txt("statValue", 20, True), txt("statUnit", 20), txt("statCaption", 80, True)],
    "analogy": [], "myth": [txt("myth", 140, True), txt("fact", 140, True)], "where": [_title_req],
    "roadmap": [F("ctaKind", "select", required=True, options=["stage"])],
    "club": [F("ctaKind", "select", required=True, options=["post"])],
}, extra=_reel_extra, title_key="headline")

# ---- roadmap ----


def _roadmap_extra(value: dict, ctx: Ctx) -> list[Issue]:
    if not isinstance(value.get("stages"), list):
        return []
    seen: set[str] = set()
    out: list[Issue] = []
    for i, st in enumerate(value["stages"]):
        sid = st["id"] if isinstance(st, dict) and isinstance(st.get("id"), str) else ""
        if sid and sid in seen:
            out.append((f"stages.{i}.id", "duplicate"))
        seen.add(sid)
    return out


roadmap = ContentSpec("roadmap", "roadmaps", "slug", [
    F("slug", "text", required=True, pattern="slug", max=60), txt("title", 100, True), txt("domain", 60, True),
    F("summary", "longtext", required=True, max=600), F("level", "select", options=["Beginner", "Intermediate", "Advanced"]),
    F("estWeeks", "number", min=1, max=104), F("order", "number", min=0, max=999),
    F("stages", "list", minItems=3, maxItems=15, of=[
        F("id", "text", required=True, pattern="slug", max=60), txt("title", 80, True),
        F("description", "longtext", required=True, max=500), F("topics", "topicRefs", minItems=1),
        F("outcomes", "list", maxItems=5, of=[F("", "text", max=120)]), F("pinnedTitleIds", "titleRefs"),
        F("freeResources", "list", maxItems=5, of=[txt("label", 80, True), F("url", "url", required=True)]),
        F("optional", "bool"), F("estHours", "number", min=0, max=500)]),
], extra=_roadmap_extra, title_key="title")

# ---- weekly issue ----
_TRACKER = re.compile(r"[?&](utm_[a-z]+|fbclid|gclid)=", re.IGNORECASE)


def _weekly_extra(value: dict, ctx: Ctx) -> list[Issue]:
    if not isinstance(value.get("items"), list):
        return []
    out: list[Issue] = []
    seen: set[str] = set()
    for i, it in enumerate(value["items"]):
        url = it["url"] if isinstance(it, dict) and isinstance(it.get("url"), str) else ""
        if not url:
            continue
        if _TRACKER.search(url):
            out.append((f"items.{i}.url", "bad_url"))
        canon = re.sub(r"/+$", "", re.sub(r"#.*$", "", url)).lower()
        if canon in seen:
            out.append((f"items.{i}.url", "duplicate"))
        seen.add(canon)
    return out


weekly_issue = ContentSpec("weeklyIssue", "weeklyIssues", "week", [
    F("week", "text", required=True, pattern="isoweek"), txt("title", 100, True), F("intro", "longtext", max=600),
    F("items", "list", minItems=5, maxItems=12, of=[
        F("kind", "select", required=True, options=["news", "repo"]), txt("title", 140, True),
        F("url", "url", required=True), txt("source", 60, True), F("note", "longtext", required=True, max=240),
        F("topics", "topicRefs"), F("linkedTitleIds", "titleRefs"), F("repoStars", "number", min=0, max=10000000),
        txt("repoLanguage", 40), txt("repoLicense", 40)]),
], extra=_weekly_extra, title_key="title")

CONTENT_TYPES = ["club", "topic", "article", "podcast", "event", "titleContent", "reel", "roadmap", "weeklyIssue", "settings", "loanRules"]
SPECS: dict[str, ContentSpec] = {
    "club": club, "topic": topic, "article": article, "podcast": podcast, "event": event,
    "titleContent": title_content, "reel": reel, "roadmap": roadmap, "weeklyIssue": weekly_issue, "settings": settings, "loanRules": loan_rules,
}


def describe_specs() -> dict:
    from .validate import describe_spec

    return {t: describe_spec(SPECS[t]) for t in CONTENT_TYPES}
