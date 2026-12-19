"""Book requests: create (rate limited, deduped), vote once, admin status. Server-side so the caps cannot be bypassed."""
from __future__ import annotations

import re
import uuid
from datetime import datetime

from app.cms.audit import audit
from app.roadmaps import ratelimit
from app.roadmaps.custom import CustomStageError
from app.roadmaps.service import cached_corpus

Err = CustomStageError  # (code, http status, **extra): shared by the lane routes
STATUSES = ("open", "ordered", "arrived", "declined")
OWNERS = "requestOwners"  # server-only {uid, status, createdAt} per request: no student-readable doc names the requester
MAX_OPEN_PER_USER = 20
PER_DAY, PER_MINUTE, VOTES_PER_MINUTE = 5, 3, 30
_BAD = re.compile(r"[<>\x00-\x1f\x7f]")
_SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def _text(v, mn, mx, code, required=True):
    if v is None and not required:
        return None
    t = re.sub(r"\s+", " ", v).strip() if isinstance(v, str) else ""
    if not t and not required:
        return None
    if len(t) < mn or len(t) > mx or _BAD.search(t) or not re.search(r"[A-Za-z0-9]", t):
        raise Err(code, 422)
    return t


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _cast_vote(t, request_id: str, uid: str, iso: str) -> int:
    """Inside a transaction: one vote per student, counted from the server-only voter ledger (the student-readable
    votes/{uid} doc is only a receipt; a student who deletes it still cannot vote again). Returns the new count."""
    req = t.get("bookRequests", request_id)
    if req is None:
        raise Err("request_not_found", 404)
    if req.get("status") != "open":
        raise Err("request_not_open", 409)
    ledger = t.get("requestVoters", request_id) or {"uids": {}}
    if uid in ledger["uids"]:
        raise Err("already_voted", 409)
    count = int(req.get("voteCount", 0)) + 1
    t.set("requestVoters", request_id, {"uids": {**ledger["uids"], uid: iso}})
    t.set(f"bookRequests/{request_id}/votes", uid, {"at": iso})
    t.set("bookRequests", request_id, {**req, "voteCount": count})
    return count


def create_request(store, publisher, uid: str, body: dict, now: datetime) -> dict:
    title = _text(body.get("title"), 2, 120, "title_invalid")
    author = _text(body.get("author"), 2, 80, "author_invalid", required=False)
    topic = body.get("topic")
    if topic is not None and not (isinstance(topic, str) and len(topic) <= 60 and _SLUG.match(topic)):
        raise Err("topic_invalid", 422)
    ref = _text(body.get("roadmapStageRef"), 3, 80, "stage_ref_invalid", required=False)
    iso = now.isoformat(timespec="seconds")

    corpus = cached_corpus(publisher) if publisher is not None else None
    key = norm(title)
    if corpus is not None:
        held = next((t for t in corpus.titles.values() if norm(t.title) == key), None)
        if held is not None:
            raise Err("already_in_library", 409, titleId=held.id)
    same = [r for r in store.list("bookRequests", where=[("normTitle", "==", key)]) if r.get("status") == "open"]
    if same:  # the same book was asked for already: count this student's vote on it instead of a second request
        rid = same[0]["id"]
        try:
            ratelimit.hit(store, uid, "request-vote-min", VOTES_PER_MINUTE, 60, now.timestamp())
            count = store.transaction(lambda t: _cast_vote(t, rid, uid, iso))
        except ratelimit.RateLimited as exc:
            raise Err("rate_limited", 429, retryAfter=exc.retry_after) from exc
        except Err as exc:
            if exc.code != "already_voted":
                raise
            count = same[0].get("voteCount", 0)
        return {"id": rid, "duplicate": True, "voteCount": count}

    mine = store.list(OWNERS, where=[("uid", "==", uid), ("status", "==", "open")])  # server-only: students cannot read it
    if len(mine) >= MAX_OPEN_PER_USER:
        raise Err("too_many_open_requests", 409, max=MAX_OPEN_PER_USER)
    try:
        ratelimit.hit(store, uid, "request-min", PER_MINUTE, 60, now.timestamp())
        ratelimit.hit(store, uid, "request-day", PER_DAY, 86400, now.timestamp())
    except ratelimit.RateLimited as exc:
        raise Err("rate_limited", 429, retryAfter=exc.retry_after) from exc
    rid = uuid.uuid4().hex[:12]
    doc = {"title": title, "normTitle": key, "voteCount": 0, "status": "open", "createdAt": iso,
           **({"author": author} if author else {}), **({"topic": topic} if topic else {}),
           **({"roadmapStageRef": ref} if ref else {})}
    store.set(OWNERS, rid, {"uid": uid, "status": "open", "createdAt": iso})  # who asked lives only here
    store.set("bookRequests", rid, doc)
    count = store.transaction(lambda t: _cast_vote(t, rid, uid, iso))  # the requester's own vote
    return {"id": rid, "duplicate": False, "voteCount": count}


def my_requests(store, uid: str, limit: int = 30) -> list[dict]:
    """The caller's own requests (any status), newest first, in the student-readable shape (no requester field)."""
    owned = sorted(store.list(OWNERS, where=[("uid", "==", uid)]), key=lambda o: o.get("createdAt", ""), reverse=True)[:limit]
    docs = store.get_many("bookRequests", [o["id"] for o in owned])
    return [{"id": o["id"], **docs[o["id"]]} for o in owned if o["id"] in docs]


def list_requests(store, uid: str, *, everything: bool = False) -> list[dict]:
    """Highest voted first: the top 30 open ones, or the top 100 of any status for admins."""
    where = [] if everything else [("status", "==", "open")]
    rows = store.list("bookRequests", where=where, order_by="-voteCount", limit=100 if everything else 30)
    voters = store.get_many("requestVoters", [r["id"] for r in rows])
    return [{**r, "votedByMe": uid in (voters.get(r["id"]) or {}).get("uids", {})} for r in rows]


def vote(store, uid: str, request_id: str, now: datetime) -> dict:
    try:
        ratelimit.hit(store, uid, "request-vote-min", VOTES_PER_MINUTE, 60, now.timestamp())
    except ratelimit.RateLimited as exc:
        raise Err("rate_limited", 429, retryAfter=exc.retry_after) from exc
    iso = now.isoformat(timespec="seconds")
    return {"id": request_id, "voteCount": store.transaction(lambda t: _cast_vote(t, request_id, uid, iso))}


def set_status(store, actor: str, request_id: str, status, note, now: datetime) -> dict:
    if status not in STATUSES:
        raise Err("status_invalid", 422)
    note = _text(note, 1, 300, "note_invalid", required=False)
    req = store.get("bookRequests", request_id)
    if req is None:
        raise Err("request_not_found", 404)
    patch = {"status": status, **({"adminNote": note} if note else {})}
    store.set("bookRequests", request_id, patch, merge=True)
    if store.get(OWNERS, request_id) is not None:
        store.set(OWNERS, request_id, {"status": status}, merge=True)
    audit(store, {"actorUid": actor, "action": "request.status", "target": f"bookRequests/{request_id}", "summary": status})
    return {"id": request_id, **patch}
