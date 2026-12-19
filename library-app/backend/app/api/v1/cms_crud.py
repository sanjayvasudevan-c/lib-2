"""Draft editing of CMS documents, with the access rules the security rules had. Publishing is the server's job
(/v1/admin/content): nothing here changes status or version."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.api.v1.common import fail
from app.auth import CurrentUser, require_content_team
from app.cms.deps import get_store
from app.cms.registry import COLLECTIONS
from app.ops.deps import get_now

router = APIRouter()
OWNER_CLUB_KEYS = {"tagline", "description", "logoUrl", "links", "contactEmail", "updatedAt", "updatedBy"}
# Server-owned keys: a client write carries them over unchanged.
SYSTEM_KEYS = ("status", "version", "isMock", "kind", "importedFrom", "importedAt", "createdAt", "createdBy",
               "publishedAt", "publishedBy", "unpublishedAt", "archivedAt", "scheduleError")
NATURAL_KEYS = {"clubs": "slug", "topics": "slug", "roadmaps": "slug", "titleContent": "titleId", "weeklyIssues": "week"}
PAGE = 50


def _check(collection: str, user: CurrentUser, *, club: str | None = None, write: str | None = None) -> None:
    """`club` is the owning club of the document touched (clubs: its id; posts: clubId)."""
    if collection not in COLLECTIONS:
        raise fail(404, "unknown_collection")
    if collection == "clubs":
        if user.role == "admin":
            return
        if user.role == "editor" and write is None:
            return
        if user.role == "club_owner" and write in (None, "update") and club == user.club_id:
            return
        raise fail(403, "admin_required" if write else "forbidden")
    if user.role in ("admin", "editor"):
        return
    if collection == "posts" and club == user.club_id:
        return
    raise fail(403, "forbidden")


def _club_of(collection: str, doc_id: str, doc: dict) -> str | None:
    return doc_id if collection == "clubs" else doc.get("clubId")


def _scope(collection: str, user: CurrentUser, kind: str | None, club: str | None, status: str | None) -> list:
    if collection not in COLLECTIONS:
        raise fail(404, "unknown_collection")
    if user.role == "club_owner":
        if collection != "posts":
            raise fail(403, "forbidden")
        club = club or user.club_id
    _check(collection, user, club=club)
    return [(f, "==", v) for f, v in (("kind", kind), ("clubId", club), ("status", status)) if v]


def _existing(store, collection: str, doc_id: str) -> dict:
    doc = store.get(collection, doc_id) if collection in COLLECTIONS else None
    if doc is None:
        raise fail(404, "not_found")
    return doc


@router.get("/cms/{collection}")
def list_page(collection: str, kind: str | None = None, clubId: str | None = None, status: str | None = None,
              after: str | None = None, limit: int = Query(default=PAGE, ge=1, le=PAGE),
              user: CurrentUser = Depends(require_content_team), store=Depends(get_store)):
    """Newest first; `next` is the `after` cursor `updatedAt|id`."""
    rows = store.list(collection, where=_scope(collection, user, kind, clubId, status))
    rows.sort(key=lambda d: (str(d.get("updatedAt") or ""), d["id"]), reverse=True)
    if after:
        stamp, _, last = after.rpartition("|")
        rows = [d for d in rows if (str(d.get("updatedAt") or ""), d["id"]) < (stamp, last)]
    items = rows[:limit]
    more = len(rows) > limit
    return {"items": items, "next": f"{items[-1].get('updatedAt') or ''}|{items[-1]['id']}" if more else None}


@router.get("/cms/{collection}/counts")
def counts(collection: str, kind: str | None = None, clubId: str | None = None,
           user: CurrentUser = Depends(require_content_team), store=Depends(get_store)):
    rows = store.list(collection, where=_scope(collection, user, kind, clubId, None))
    return {s: sum(1 for d in rows if d.get("status") == s) for s in ("draft", "published", "needs_review")}


@router.get("/cms/{collection}/ids")
def ids(collection: str, user: CurrentUser = Depends(require_content_team), store=Depends(get_store)):
    """Ids only, for reference checks and suggestions (topics, clubs)."""
    if collection not in ("topics", "clubs"):
        raise fail(404, "unknown_collection")
    return store.list_ids(collection)


@router.get("/cms/{collection}/{doc_id}")
def get_doc(collection: str, doc_id: str, user: CurrentUser = Depends(require_content_team), store=Depends(get_store)):
    doc = _existing(store, collection, doc_id)
    _check(collection, user, club=_club_of(collection, doc_id, doc))
    return {**doc, "id": doc_id}


@router.post("/cms/{collection}", status_code=201)
def create(collection: str, body: dict[str, Any], user: CurrentUser = Depends(require_content_team),
           store=Depends(get_store), now: datetime = Depends(get_now)):
    """Never overwrites: an existing id is 409."""
    if collection not in COLLECTIONS:
        raise fail(404, "unknown_collection")
    natural = body.get(NATURAL_KEYS.get(collection, "id"))
    doc_id = str(body.get("id") or natural or uuid.uuid4().hex[:20])
    if "/" in doc_id or len(doc_id) > 150:
        raise fail(422, "invalid_id")
    _check(collection, user, club=_club_of(collection, doc_id, body), write="create")
    if body.get("status", "draft") != "draft":
        raise fail(403, "draft_only")
    stamp = now.isoformat()
    doc = {k: v for k, v in body.items() if k != "id" and (k == "kind" or k not in SYSTEM_KEYS)}
    doc.update(status="draft", version=0, isMock=False, createdAt=stamp, createdBy=user.uid, updatedAt=stamp, updatedBy=user.uid)

    def write(tx):
        if tx.get(collection, doc_id) is not None:
            raise fail(409, "already_exists")
        tx.set(collection, doc_id, doc)
        return {**doc, "id": doc_id}

    return store.transaction(write)


@router.put("/cms/{collection}/{doc_id}")
def update(collection: str, doc_id: str, body: dict[str, Any], user: CurrentUser = Depends(require_content_team),
           store=Depends(get_store), now: datetime = Depends(get_now)):
    """Replaces the content of a document; server-owned keys are kept."""
    if collection not in COLLECTIONS:
        raise fail(404, "unknown_collection")

    def write(tx):
        old = tx.get(collection, doc_id)
        if old is None:
            raise fail(404, "not_found")
        _check(collection, user, club=_club_of(collection, doc_id, old), write="update")
        for key in ("status", "version"):
            if key in body and body[key] != old.get(key, 0 if key == "version" else None):
                raise fail(403, f"{key}_change_forbidden")
        stamp = {"updatedAt": now.isoformat(), "updatedBy": user.uid}
        doc = {**{k: v for k, v in body.items() if k != "id" and k not in SYSTEM_KEYS},
               **{k: old[k] for k in SYSTEM_KEYS if k in old}, **stamp}
        if user.role == "club_owner":
            if collection == "posts" and doc.get("clubId") != old.get("clubId"):
                raise fail(403, "club_id_immutable")
            if collection == "clubs":
                changed = {k for k in set(old) | set(doc) if old.get(k) != doc.get(k)}
                if not changed <= OWNER_CLUB_KEYS:
                    raise fail(403, "admin_required")
        tx.set(collection, doc_id, doc)
        return {**doc, "id": doc_id}

    return store.transaction(write)


@router.delete("/cms/{collection}/{doc_id}")
def delete(collection: str, doc_id: str, user: CurrentUser = Depends(require_content_team), store=Depends(get_store)):
    def remove(tx):
        old = tx.get(collection, doc_id) if collection in COLLECTIONS else None
        if old is None:
            raise fail(404, "not_found")
        _check(collection, user, club=_club_of(collection, doc_id, old), write="delete")
        if old.get("status") not in ("draft", "needs_review"):
            raise fail(403, "cannot_delete_published")
        tx.delete(collection, doc_id)
        return {"ok": True}

    return store.transaction(remove)
