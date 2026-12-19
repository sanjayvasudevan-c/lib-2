"""Roadmap recompute: published packs in, stage suggestions and coverage out (written into the roadmap docs)."""
from __future__ import annotations

import gzip
import json
from typing import Any

from app.cms.audit import audit
from app.packs.rebuild import build_named_pack
from app.roadmaps.suggest import Corpus, suggest_stage

PACKS = ("catalog", "content", "chapters", "topics")


def read_pack(publisher, name: str) -> dict | None:
    """The current published pack as a dict, or None when it was never published or cannot be read."""
    entry = publisher.manifest().get("packs", {}).get(name)
    if not entry:
        return None
    try:
        return json.loads(gzip.decompress(publisher.storage.read(name, entry["v"])))
    except Exception:  # noqa: BLE001 - a missing or broken object counts as not published
        return None


def load_corpus(publisher) -> Corpus | None:
    catalog = read_pack(publisher, "catalog")
    if catalog is None:
        return None
    rows = {n: (read_pack(publisher, n) or {}).get("rows", []) for n in ("content", "chapters", "topics")}
    return Corpus.build(catalog, rows["content"], rows["chapters"], rows["topics"])


def _book(corpus: Corpus, tid: str) -> dict:
    t = corpus.titles[tid]
    return {"id": tid, "title": t.title, "authors": t.authors, "year": t.year, "copies": t.copies, "issuable": t.issuable}


def recompute(store, publisher, now_year: int, *, actor: str = "scheduler", corpus: Corpus | None = None) -> dict[str, Any]:
    """Recompute `suggestedTitleIds` and `coverage` of every stage of every roadmap; republish the roadmaps pack when
    anything changed. Idempotent: a second run writes nothing. Returns a per-stage report for the admin screen."""
    corpus = corpus or load_corpus(publisher)
    if corpus is None:
        return {"skipped": "catalog_pack_missing", "roadmaps": []}
    report, changed = [], 0
    for doc in store.list("roadmaps"):
        if doc.get("status") == "archived":
            continue
        stages, out_stages = doc.get("stages") or [], []
        rows = []
        for st in stages:
            res = suggest_stage(st, corpus, now_year)
            out_stages.append({**st, "suggestedTitleIds": res.suggested, "coverage": res.coverage})
            rows.append({"id": st.get("id"), "title": st.get("title"), "coverage": res.coverage,
                         "pinned": [t for t in st.get("pinnedTitleIds") or [] if t in corpus.titles],
                         "suggested": [_book(corpus, t) for t in res.suggested],
                         "freeResources": st.get("freeResources") or []})
        if out_stages != stages:
            store.set("roadmaps", doc["id"], {"stages": out_stages}, merge=True)
            changed += 1
        report.append({"id": doc["id"], "title": doc.get("title"), "status": doc.get("status"), "stages": rows,
                       "gaps": [r["id"] for r in rows if r["coverage"] in ("none", "dated")]})
    published = None
    if changed or publisher.manifest().get("packs", {}).get("roadmaps") is None:
        published = dict(publisher.publish_pack("roadmaps", build_named_pack("roadmaps", store)))
    if changed:
        audit(store, {"actorUid": actor, "action": "roadmaps.recompute", "target": "roadmaps", "summary": f"{changed} roadmap(s)"})
    return {"changed": changed, "pack": published, "roadmaps": report}


def recompute_step(cms, now_year: int) -> dict:
    """Nightly hook: never raises (stats and reminders must still run), skipped without a packs bucket."""
    if cms is None:
        return {"skipped": "storage_not_configured"}
    try:
        out = recompute(cms.store, cms.publisher, now_year)
    except Exception as exc:  # noqa: BLE001
        return {"error": type(exc).__name__}
    return {k: out[k] for k in ("skipped", "changed") if k in out}


def publish_pending_with_suggestions(publisher, store, build, now_year: int, actor: str = "admin-local") -> dict:
    """No nightly job locally: publish what is pending, then recompute stage suggestions from the packs just published.
    A change republishes the roadmaps pack. Never raises from the recompute (the publish result is returned regardless)."""
    published = publisher.publish_pending(build)
    try:
        out = recompute(store, publisher, now_year, actor=actor)
        step = {k: out[k] for k in ("skipped", "changed") if k in out}
    except Exception as exc:  # noqa: BLE001
        step = {"error": type(exc).__name__}
    try:  # the on-device assistant's weights follow the library's content (unchanged inputs publish nothing)
        res = publisher.publish_pack("assistant", build("assistant"))
        assistant = {"changed": bool(res["changed"] if isinstance(res, dict) else res.changed)}
    except Exception as exc:  # noqa: BLE001
        assistant = {"error": type(exc).__name__}
    return {"published": published, "roadmaps": step, "assistant": assistant}


# ---- corpus cache: the index is rebuilt only when a contributing pack version changes ----
_CACHE: dict[str, Any] = {"key": None, "corpus": None}


def cached_corpus(publisher) -> Corpus | None:
    packs = publisher.manifest().get("packs", {})
    key = tuple((n, (packs.get(n) or {}).get("sha256")) for n in PACKS)
    if _CACHE["key"] != key or _CACHE["corpus"] is None:
        corpus = load_corpus(publisher)
        if corpus is None:
            return None
        _CACHE.update(key=key, corpus=corpus)
    return _CACHE["corpus"]


def reset_corpus_cache() -> None:
    _CACHE.update(key=None, corpus=None)
