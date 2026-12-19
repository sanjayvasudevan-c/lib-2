"""One review per student per title (`reviews/{titleKey}__{uid}`), helpful votes and reports."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.api.v1.common import fail
from app.auth import CurrentUser, require_admin, require_user
from app.cms.deps import get_store
from app.ops.deps import get_now

router = APIRouter()


class ReviewBody(BaseModel):
    rating: int = Field(ge=1, le=5, strict=True)
    comment: str = Field(default="", max_length=1000)


class StatusBody(BaseModel):
    status: Literal["visible", "hidden"]


class ReportBody(BaseModel):
    reason: str = Field(default="", max_length=500)


def _key(title_id: str, uid: str) -> str:
    return f"{title_id}__{uid}"


def _get(tx, title_id: str, uid: str) -> dict:
    doc = tx.get("reviews", _key(title_id, uid))
    if doc is None:
        raise fail(404, "review_not_found")
    return doc


@router.get("/titles/{title_id}/reviews")
def list_reviews(title_id: str, limit: int = Query(default=50, ge=1, le=50), _: CurrentUser = Depends(require_user),
                 store=Depends(get_store)):
    rows = store.list("reviews", where=[("titleId", "==", title_id), ("status", "==", "visible")], order_by="-createdAt")
    return rows[:limit]


@router.get("/titles/{title_id}/reviews/me")
def my_review(title_id: str, user: CurrentUser = Depends(require_user), store=Depends(get_store)):
    return store.get("reviews", _key(title_id, user.uid))


@router.get("/reviews/mine")
def my_reviews(user: CurrentUser = Depends(require_user), store=Depends(get_store)):
    return store.list("reviews", where=[("uid", "==", user.uid)], order_by="-createdAt", limit=100)


@router.put("/titles/{title_id}/reviews/me")
def upsert_review(title_id: str, body: ReviewBody, user: CurrentUser = Depends(require_user), store=Depends(get_store),
                  now: datetime = Depends(get_now)):
    name = (store.get("users", user.uid) or {}).get("name") or "Student"

    def write(tx):
        old = tx.get("reviews", _key(title_id, user.uid))
        base = old or {"uid": user.uid, "titleId": title_id, "studentId": user.uid, "status": "visible",
                       "helpfulCount": 0, "reportCount": 0, "createdAt": now.isoformat()}
        doc = {**base, "studentName": name, "rating": body.rating, "comment": body.comment.strip(),
               "updatedAt": now.isoformat()}
        tx.set("reviews", _key(title_id, user.uid), doc)
        return doc

    return store.transaction(write)


@router.delete("/titles/{title_id}/reviews/me")
def delete_review(title_id: str, user: CurrentUser = Depends(require_user), store=Depends(get_store)):
    store.delete("reviews", _key(title_id, user.uid))
    return {"ok": True}


@router.patch("/titles/{title_id}/reviews/{review_uid}/status")
def moderate(title_id: str, review_uid: str, body: StatusBody, _: CurrentUser = Depends(require_admin),
             store=Depends(get_store)):
    def write(tx):
        _get(tx, title_id, review_uid)
        tx.set("reviews", _key(title_id, review_uid), {"status": body.status}, merge=True)
        return {"ok": True, "status": body.status}

    return store.transaction(write)


@router.post("/titles/{title_id}/reviews/{review_uid}/vote")
def toggle_vote(title_id: str, review_uid: str, user: CurrentUser = Depends(require_user), store=Depends(get_store)):
    if review_uid == user.uid:
        raise fail(403, "cannot_vote_own_review")

    def write(tx):
        review = _get(tx, title_id, review_uid)
        vid = f"{_key(title_id, review_uid)}__{user.uid}"
        voted = tx.get("reviewVotes", vid) is not None
        count = max(0, int(review.get("helpfulCount", 0)) + (-1 if voted else 1))
        if voted:
            tx.delete("reviewVotes", vid)
        else:
            tx.set("reviewVotes", vid, {"voterUid": user.uid})
        tx.set("reviews", _key(title_id, review_uid), {"helpfulCount": count}, merge=True)
        return {"ok": True, "helpfulCount": count, "voted": not voted}

    return store.transaction(write)


@router.post("/titles/{title_id}/reviews/{review_uid}/report")
def report(title_id: str, review_uid: str, body: ReportBody, user: CurrentUser = Depends(require_user),
           store=Depends(get_store), now: datetime = Depends(get_now)):
    def write(tx):
        review = _get(tx, title_id, review_uid)
        rid = f"{_key(title_id, review_uid)}__{user.uid}"
        if tx.get("reviewReports", rid) is None:
            tx.set("reviewReports", rid, {"titleId": title_id, "reviewUid": review_uid, "reporterUid": user.uid,
                                          "reason": body.reason, "createdAt": now.isoformat()})
            tx.set("reviews", _key(title_id, review_uid), {"reportCount": int(review.get("reportCount", 0)) + 1}, merge=True)
        return {"ok": True}

    return store.transaction(write)


@router.get("/admin/review-reports")
def list_reports(_: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    return store.list("reviewReports", order_by="-createdAt", limit=200)
