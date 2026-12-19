"""Assistant corpus: documents and per-title coverage built from the published packs (the same data students see).

Publishing is ingestion: when the admin publishes richer content (summaries, contents lists, chapter notes) the packs
change, the index rebuilds, and the coverage level of those titles rises. Nothing here reads the database.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

from .text import chunk_words, sanitize, words

COVERAGE = ("catalog_only", "summary", "contents_list", "chapter_notes")
COVERAGE_LABEL = {
    "catalog_only": "Catalog entry only",
    "summary": "Library summary",
    "contents_list": "Contents list",
    "chapter_notes": "Chapter notes",
}
SUMMARY_WORDS = 120
WINDOW, STRIDE = 8, 6
NOTE_WORDS = 150
POST_WORDS = 200
UNTRUSTED_KINDS = ("post", "weekly", "reel")


def coverage_rank(level: str) -> int:
    return COVERAGE.index(level) if level in COVERAGE else 0


@dataclass
class Doc:
    id: str
    kind: str
    title: str
    text: str
    topics: list[str] = field(default_factory=list)
    title_id: str | None = None
    authors: str = ""
    untrusted: bool = False
    meta: dict = field(default_factory=dict)


@dataclass
class TitleRow:
    id: str
    title: str
    authors: str
    year: int | None
    depts: list[str]
    call_no: str | None
    copies: int
    issuable: int
    section: str | None
    topics: list[str]


@dataclass
class Corpus:
    docs: list[Doc] = field(default_factory=list)
    titles: dict[str, TitleRow] = field(default_factory=dict)
    coverage: dict[str, str] = field(default_factory=dict)
    content: dict[str, dict] = field(default_factory=dict)
    chapters: dict[str, list[str]] = field(default_factory=dict)
    notes: dict[str, list[dict]] = field(default_factory=dict)
    topics: dict[str, dict] = field(default_factory=dict)
    roadmaps: list[dict] = field(default_factory=list)
    posts: list[dict] = field(default_factory=list)
    weekly: list[dict] = field(default_factory=list)
    reels: list[dict] = field(default_factory=list)


def _rows(pack) -> list:
    rows = pack.get("rows") if isinstance(pack, dict) else None
    return rows if isinstance(rows, list) else []


def _dicts(pack) -> list[dict]:
    return [r for r in _rows(pack) if isinstance(r, dict)]


def _strs(v) -> list[str]:
    return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []


def _decode_catalog(pack) -> dict[str, TitleRow]:
    if not isinstance(pack, dict):
        return {}
    cols = pack.get("cols") or []
    depts, sections, topics = pack.get("depts") or [], pack.get("sections") or [], pack.get("topics") or []
    ix = {c: i for i, c in enumerate(cols)}
    need = ("id", "title")
    if any(k not in ix for k in need):
        return {}
    out: dict[str, TitleRow] = {}

    def at(row, key, default=None):
        i = ix.get(key)
        return row[i] if i is not None and i < len(row) else default

    for row in _rows(pack):
        if not isinstance(row, list) or len(row) < len(cols):
            continue
        tid, title = at(row, "id"), at(row, "title")
        if not isinstance(tid, str) or not isinstance(title, str):
            continue
        sec = at(row, "sec", -1)
        out[tid] = TitleRow(
            id=tid, title=title, authors=at(row, "authors") or "", year=at(row, "year"),
            depts=[depts[i] for i in at(row, "depts", []) or [] if isinstance(i, int) and 0 <= i < len(depts)],
            call_no=at(row, "callNo"), copies=int(at(row, "copies", 0) or 0), issuable=int(at(row, "issuable", 0) or 0),
            section=sections[sec] if isinstance(sec, int) and 0 <= sec < len(sections) else None,
            topics=[topics[i] for i in at(row, "topics", []) or [] if isinstance(i, int) and 0 <= i < len(topics)],
        )
    return out


def _title_docs(c: Corpus) -> None:
    for t in c.titles.values():
        text = " ".join(x for x in [t.title, t.authors, " ".join(t.depts), t.call_no or "",
                                    " ".join(s.replace("-", " ") for s in t.topics)] if x)
        c.docs.append(Doc(f"title:{t.id}", "title", t.title, text, list(t.topics), t.id, t.authors))


def _content_docs(c: Corpus, packs: Mapping) -> None:
    for r in _dicts(packs.get("content")):
        tid = r.get("titleId")
        if tid not in c.titles or not isinstance(r.get("summary"), str):
            continue
        c.content[tid] = r
        t = c.titles[tid]
        prefix = f"{t.title} by {t.authors}:" if t.authors else f"{t.title}:"
        extra = " ".join(_strs(r.get("keyTopics")) + _strs(r.get("subjectsServed")))
        body = " ".join(x for x in [sanitize(r["summary"], 4000), sanitize(r.get("bestFor"), 600), extra] if x)
        for i, chunk in enumerate(chunk_words(body, SUMMARY_WORDS)):
            c.docs.append(Doc(f"summary:{tid}#{i}", "summary", t.title, f"{prefix} {chunk}", list(t.topics), tid, t.authors,
                              meta={"verification": r.get("verification")}))


def _chapter_docs(c: Corpus, packs: Mapping) -> None:
    for r in _dicts(packs.get("chapters")):
        tid = r.get("titleId")
        if tid not in c.titles:
            continue
        t = c.titles[tid]
        chapters = [sanitize(x, 200) for x in _strs(r.get("chapters"))]
        notes = []
        for n in r.get("chapterNotes") or []:
            if isinstance(n, dict) and isinstance(n.get("title"), str) and isinstance(n.get("summary"), str):
                notes.append({"n": n.get("n"), "title": sanitize(n["title"], 200),
                              "summary": " ".join(words(sanitize(n["summary"], 1100))[:NOTE_WORDS])})
        if chapters:
            c.chapters[tid] = chapters
            c.docs.append(Doc(f"contents:{tid}", "contents", t.title, f"{t.title} contents: " + "; ".join(chapters),
                              list(t.topics), tid, t.authors))
            start = 0
            while start < len(chapters):
                win = chapters[start:start + WINDOW]
                a, b = start + 1, start + len(win)
                c.docs.append(Doc(f"contents:{tid}#{a}-{b}", "contents", t.title, f"{t.title} chapters {a}-{b}: " + "; ".join(win),
                                  list(t.topics), tid, t.authors, meta={"from": a, "to": b}))
                if start + WINDOW >= len(chapters):
                    break
                start += STRIDE
        if notes:
            c.notes[tid] = notes
            for n in notes:
                c.docs.append(Doc(f"chapterNote:{tid}#{n['n']}", "chapterNote", t.title,
                                  f"{t.title}, chapter {n['n']} {n['title']}: {n['summary']}", list(t.topics), tid, t.authors,
                                  meta={"n": n["n"], "chapter": n["title"]}))


def _coverage(c: Corpus) -> None:
    for tid in c.titles:
        if tid in c.notes:
            c.coverage[tid] = "chapter_notes"
        elif tid in c.chapters:
            c.coverage[tid] = "contents_list"
        elif tid in c.content:
            c.coverage[tid] = "summary"
        else:
            c.coverage[tid] = "catalog_only"


def _topic_docs(c: Corpus, packs: Mapping) -> None:
    for r in _dicts(packs.get("topics")):
        slug = r.get("slug")
        if not isinstance(slug, str):
            continue
        c.topics[slug] = r
        name = r.get("name") if isinstance(r.get("name"), str) else slug
        c.docs.append(Doc(f"topic:{slug}", "topic", name, " ".join([name, *_strs(r.get("aliases"))]), [slug]))


def _roadmap_docs(c: Corpus, packs: Mapping) -> None:
    for r in _dicts(packs.get("roadmaps")):
        slug = r.get("slug") or r.get("id")
        if not isinstance(slug, str) or not isinstance(r.get("title"), str):
            continue
        c.roadmaps.append(r)
        stages = [s for s in r.get("stages") or [] if isinstance(s, dict) and isinstance(s.get("title"), str)]
        c.docs.append(Doc(f"roadmap:{slug}", "roadmap", r["title"],
                          " ".join([r["title"], sanitize(r.get("domain"), 60), sanitize(r.get("summary"), 600),
                                    " ".join(s["title"] for s in stages)]), []))
        for s in stages:
            topics = _strs(s.get("topics"))
            text = " ".join([s["title"], sanitize(s.get("description"), 500), " ".join(_strs(s.get("outcomes"))),
                             " ".join(t.replace("-", " ") for t in topics)])
            c.docs.append(Doc(f"stage:{slug}/{s.get('id')}", "stage", f"{r['title']}: {s['title']}", text, topics,
                              meta={"roadmap": slug, "stage": s.get("id")}))


def _post_docs(c: Corpus, packs: Mapping) -> None:
    clubs = {r.get("id"): r for r in _dicts(packs.get("hub")) if r.get("kind") == "club"}
    for r in _dicts(packs.get("hub")):
        if r.get("kind") not in ("article", "podcast", "event") or not isinstance(r.get("id"), str):
            continue
        c.posts.append(r)
        title = sanitize(r.get("title"), 140)
        club = clubs.get(r.get("clubId"), {})
        topics = _strs(r.get("topics"))
        body = r.get("body") if r.get("kind") == "article" else r.get("showNotes")
        parts: list[str] = [sanitize(r.get("excerpt"), 280)]
        if isinstance(body, str) and body.strip():
            for section in body.split("\n#"):
                parts += chunk_words(sanitize(section.lstrip("#"), 20000), POST_WORDS)
        if r.get("kind") == "event":
            parts.append(sanitize(f"{r.get('eventAt', '')} {r.get('venue', '')}", 200))
        for i, chunk in enumerate(p for p in parts if p):
            c.docs.append(Doc(f"post:{r['id']}#{i}", "post", title, f"{title}: {chunk}", topics, untrusted=True,
                              meta={"post": r["id"], "postKind": r.get("kind"), "club": sanitize(club.get("name"), 80)}))


def _weekly_docs(c: Corpus, packs: Mapping) -> None:
    for name in sorted(k for k in packs if isinstance(k, str) and k.startswith("weekly-")):
        for issue in _dicts(packs.get(name)):
            week = issue.get("week") if isinstance(issue.get("week"), str) else name[7:]
            items = [it for it in issue.get("items") or [] if isinstance(it, dict) and isinstance(it.get("title"), str)]
            c.weekly.append({**issue, "week": week, "items": items})
            for i, it in enumerate(items):
                c.docs.append(Doc(f"weekly:{week}#{i}", "weekly", sanitize(it["title"], 140),
                                  sanitize(f"{it['title']}. {it.get('note', '')}", 400), _strs(it.get("topics")),
                                  untrusted=True, meta={"week": week, "i": i}))


def _reel_docs(c: Corpus, packs: Mapping) -> None:
    for r in _dicts(packs.get("reels")):
        if not isinstance(r.get("id"), str) or not isinstance(r.get("headline"), str):
            continue
        c.reels.append(r)
        c.docs.append(Doc(f"reel:{r['id']}", "reel", sanitize(r["headline"], 90),
                          sanitize(f"{r['headline']}. {r.get('body', '')}", 400), _strs(r.get("topics")),
                          r.get("titleId") if r.get("titleId") in c.titles else None, untrusted=True))


def build_corpus(packs: Mapping[str, dict | None]) -> Corpus:
    c = Corpus(titles=_decode_catalog(packs.get("catalog")))
    _title_docs(c)
    _content_docs(c, packs)
    _chapter_docs(c, packs)
    _coverage(c)
    _topic_docs(c, packs)
    _roadmap_docs(c, packs)
    _post_docs(c, packs)
    _weekly_docs(c, packs)
    _reel_docs(c, packs)
    return c
