"""The signed-in user's own data: profile, private documents, notifications, read-later, stats, feedback."""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy.orm import Session

from app.api.v1.common import fail
from app.auth import CurrentUser, require_admin, require_user
from app.cms.deps import get_store
from app.db.base import get_db
from app.db.models import User
from app.ops.deps import get_now

router = APIRouter()
PRIVATE_DOCS = ("prefs", "activity", "roadmapProgress")
PRIVATE_DOC_MAX_BYTES = 256 * 1024  # as stored (JSON); roadmapProgress is free-form below its first level


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")  # role, email, uid are never writable here

    name: str | None = Field(default=None, max_length=200)
    department: str | None = Field(default=None, max_length=100)
    pushTokens: list[str] | None = Field(default=None, max_length=5)
    notificationPrefs: dict[str, StrictBool] | None = None


def _profile(row: User) -> dict:
    return {"uid": row.uid, "email": row.email, "role": row.role, "name": row.name, "department": row.department,
            "pushTokens": row.push_tokens, "notificationPrefs": row.notification_prefs,
            **({"clubId": row.club_id} if row.club_id else {})}


def _row(db: Session, uid: str) -> User:
    row = db.get(User, uid)
    if row is None:
        raise fail(404, "user_not_found")
    return row


@router.get("/users/me")
def my_profile(user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    return _profile(_row(db, user.uid))


@router.patch("/users/me")
def update_my_profile(body: ProfileUpdate, user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    row = _row(db, user.uid)
    if body.name is not None:
        row.name = body.name.strip()
    if body.department is not None:
        row.department = body.department.strip()
    if body.pushTokens is not None:
        row.push_tokens = body.pushTokens
    if body.notificationPrefs is not None:
        row.notification_prefs = body.notificationPrefs
    db.commit()
    return _profile(row)


def _count(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def _private_ok(doc_id: str, n: dict) -> bool:
    """The shapes the security rules enforced for users/{uid}/private/{doc}."""
    if doc_id == "prefs":
        return set(n) <= {"soundOn", "leaderboardOptIn"} and all(isinstance(v, bool) for v in n.values())
    if doc_id == "activity":
        lists = {"reelsSaved": 200, "learnedIds": 200, "seenIds": 100}
        if not set(n) <= {"week", "reelsLearned", "booksOpened", "sessionsToday", *lists}:
            return False
        today = n.get("sessionsToday", {})
        return (isinstance(n.get("week"), str) and len(n["week"]) <= 10
                and _count(n.get("reelsLearned")) and _count(n.get("booksOpened"))
                and all(isinstance(n.get(k), list) and len(n[k]) <= cap for k, cap in lists.items())
                and isinstance(today, dict) and set(today) <= {"date", "n"})
    roadmaps = n.get("roadmaps")
    return set(n) == {"roadmaps"} and isinstance(roadmaps, dict) and len(roadmaps) <= 40


def _deep_merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = _deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


@router.get("/users/me/private/{doc_id}")
def get_private_doc(doc_id: str, user: CurrentUser = Depends(require_user), store=Depends(get_store)):
    if doc_id not in PRIVATE_DOCS:
        raise fail(404, "not_found")
    return store.get(f"users/{user.uid}/private", doc_id) or {}


@router.put("/users/me/private/{doc_id}")
def put_private_doc(doc_id: str, body: dict[str, Any], merge: bool = False, user: CurrentUser = Depends(require_user),
                    store=Depends(get_store)):
    """Replace the document, or deep-merge into it with `?merge=true`."""
    if doc_id not in PRIVATE_DOCS:
        raise fail(404, "not_found")
    col = f"users/{user.uid}/private"

    def write(tx):
        data = _deep_merge(tx.get(col, doc_id) or {}, body) if merge else body
        if not _private_ok(doc_id, data):
            raise fail(400, "invalid_document")
        if len(json.dumps(data, ensure_ascii=False).encode()) > PRIVATE_DOC_MAX_BYTES:
            raise fail(413, "document_too_large")
        tx.set(col, doc_id, data)
        return data

    return {"ok": True, "data": store.transaction(write)}


# ---- notifications ----

@router.get("/notifications")
def list_notifications(user: CurrentUser = Depends(require_user), store=Depends(get_store)):
    return store.list("notifications", where=[("uid", "==", user.uid)], order_by="-createdAt", limit=30)


@router.patch("/notifications/{notif_id}/read")
def mark_read(notif_id: str, user: CurrentUser = Depends(require_user), store=Depends(get_store),
              now: datetime = Depends(get_now)):
    doc = store.get("notifications", notif_id)
    if doc is None:
        raise fail(404, "not_found")
    if doc.get("uid") != user.uid:
        raise fail(403, "forbidden")
    store.set("notifications", notif_id, {"readAt": now.isoformat()}, merge=True)
    return {"ok": True, "readAt": now.isoformat()}


# ---- read later ----

class ReadLaterBody(BaseModel):
    bookIds: list[str] = Field(max_length=500)


@router.get("/read-later")
def get_read_later(user: CurrentUser = Depends(require_user), store=Depends(get_store)):
    return store.get("readLater", user.uid) or {"studentId": user.uid, "bookIds": []}


@router.put("/read-later")
def put_read_later(body: ReadLaterBody, user: CurrentUser = Depends(require_user), store=Depends(get_store),
                   now: datetime = Depends(get_now)):
    doc = {"studentId": user.uid, "bookIds": list(dict.fromkeys(body.bookIds)), "updatedAt": now.isoformat()}
    store.set("readLater", user.uid, doc)
    return doc


# ---- stats ----

@router.get("/stats/me")
def my_stats(user: CurrentUser = Depends(require_user), store=Depends(get_store)):
    return store.get("userStats", user.uid) or {}


@router.get("/leaderboards/{period}")
def leaderboard(period: str, _: CurrentUser = Depends(require_user), store=Depends(get_store)):
    return store.get("leaderboards", period) or {"entries": []}


# ---- feedback and audit ----

class FeedbackBody(BaseModel):
    model_config = ConfigDict(extra="allow")

    reason: str = Field(max_length=500)


@router.post("/feedback", status_code=201)
def submit_feedback(body: FeedbackBody, user: CurrentUser = Depends(require_user), store=Depends(get_store),
                    now: datetime = Depends(get_now)):
    extra = {k: v[:500] for k, v in (body.model_extra or {}).items()
             if k in ("kind", "bookId", "titleId", "reelId", "page") and isinstance(v, str)}
    fid = uuid.uuid4().hex
    store.set("feedback", fid, {**extra, "reason": body.reason, "uid": user.uid, "createdAt": now.isoformat()})
    return {"ok": True, "id": fid}


@router.get("/admin/feedback")
def list_feedback(_: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    return store.list("feedback", order_by="-createdAt", limit=200)


@router.get("/admin/audit-log")
def list_audit_log(_: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    return store.list("auditLog", order_by="-at", limit=200)
