"""Shelf operations (admin only): reshelve tasks, confirm placement, audits, range suggestions, location events."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.api.v1.common import fail
from app.auth import CurrentUser, require_admin
from app.cms.deps import get_store
from app.ops.deps import get_now
from app.shelf import confirm as placement

router = APIRouter()


class SlotBody(BaseModel):
    shelfId: str
    bay: int = Field(ge=1)
    row: int = Field(ge=1)


def placement_error(exc: placement.PlacementError):
    return fail(exc.status, exc.code)


class ConfirmBody(BaseModel):
    copyId: str
    slot: SlotBody
    reason: Literal["seed", "reshelve", "add", "move", "audit"]
    suggestion: dict[str, Any] | None = None
    taskId: str | None = None
    overrideNote: str | None = Field(default=None, max_length=500)


def _confirm(store, actor: str, now: datetime, copy_id: str, slot: dict, reason: str, **kw) -> dict:
    return store.transaction(lambda tx: placement.confirm(tx, actor, copy_id, slot, reason, now, **kw))


@router.post("/shelf/confirm-placement")
def confirm_placement(body: ConfirmBody, user: CurrentUser = Depends(require_admin), store=Depends(get_store),
                      now: datetime = Depends(get_now)):
    try:
        return _confirm(store, user.uid, now, body.copyId, body.slot.model_dump(), body.reason,
                        suggestion=body.suggestion, task_id=body.taskId, note=body.overrideNote)
    except placement.PlacementError as exc:
        raise placement_error(exc)


class TaskBody(BaseModel):
    id: str | None = Field(default=None, max_length=150)
    copyId: str
    titleId: str | None = None
    title: str | None = None
    suggestion: dict[str, Any] | None = None


class TaskPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["pending", "done", "cancelled"] | None = None
    doneAt: str | None = None
    doneBy: str | None = None
    finalSlot: SlotBody | None = None
    suggestion: dict[str, Any] | None = None


@router.get("/shelf/reshelve-tasks")
def list_tasks(status: str = "pending", _: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    return store.list("reshelveTasks", where=[("status", "==", status)], order_by="createdAt", limit=50)


@router.post("/shelf/reshelve-tasks", status_code=201)
def create_task(body: TaskBody, _: CurrentUser = Depends(require_admin), store=Depends(get_store),
                now: datetime = Depends(get_now)):
    """Creating a task whose id exists returns the existing one."""
    tid = body.id or f"RT-{body.copyId}-{int(now.timestamp() * 1000)}"

    def write(tx):
        old = tx.get("reshelveTasks", tid)
        if old is not None:
            return {**old, "id": tid}
        doc = {**body.model_dump(exclude={"id"}, exclude_none=True), "status": "pending", "createdAt": now.isoformat()}
        tx.set("reshelveTasks", tid, doc)
        return {**doc, "id": tid}

    return store.transaction(write)


@router.patch("/shelf/reshelve-tasks/{task_id}")
def update_task(task_id: str, body: TaskPatch, _: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    patch = body.model_dump(exclude_unset=True)

    def write(tx):
        old = tx.get("reshelveTasks", task_id)
        if old is None:
            raise fail(404, "task_not_found")
        tx.set("reshelveTasks", task_id, patch, merge=True)
        return {**old, **patch, "id": task_id}

    return store.transaction(write)


@router.get("/shelf/slot-books")
def slot_books(shelfId: str, bay: int, row: int, _: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    """The copies the records place in one slot."""
    rows = store.list("books", where=[("shelfId", "==", shelfId), ("row", "==", row)], order_by="accNo")
    want = {"shelfId": shelfId, "bay": bay, "row": row}
    return [b for b in rows if b.get("loc") and placement.same_slot(b["loc"], want)][:50]


class AuditCommitBody(BaseModel):
    slot: SlotBody
    presentIds: list[str] = Field(default_factory=list, max_length=400)
    moveExtras: list[str] = Field(default_factory=list, max_length=100)


@router.post("/shelf/audit/commit")
def commit_audit(body: AuditCommitBody, user: CurrentUser = Depends(require_admin), store=Depends(get_store),
                 now: datetime = Depends(get_now)):
    """Present copies get `lastSeenAt`; the chosen extras are moved into the slot (each in its own transaction)."""
    found = store.get_many("books", body.presentIds)
    store.commit([("books", i, {"lastSeenAt": now.isoformat()}, True) for i in found])
    moved, failed = [], []
    for cid in body.moveExtras:
        try:
            _confirm(store, user.uid, now, cid, body.slot.model_dump(), "audit")
            moved.append(cid)
        except placement.PlacementError as exc:
            failed.append({"id": cid, "reason": exc.code})
    return {"seen": len(found), "moved": moved, "failed": failed}


@router.get("/shelf/model")
def shelf_model(_: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    return store.get("shelfModel", "dept") or {"counts": {}}


@router.get("/shelf/setup-summary")
def setup_summary(_: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    shelves = []
    for d in store.list("shelves", order_by="order"):
        placed = sum(int(v.get("used", 0)) for v in (d.get("slots") or {}).values())
        capacity = d.get("bays", 0) * d.get("rows", 0) * d.get("slotCapacity", 0)
        shelves.append({"id": d["id"], "label": d.get("label", d["id"]), "bays": d.get("bays"), "rows": d.get("rows"),
                        "slotCapacity": d.get("slotCapacity"), "placed": placed, "capacity": capacity,
                        "fillPct": round(placed / capacity * 100, 1) if capacity else 0})
    items = (store.get("shelfModel", "suggestions") or {}).get("items") or []
    runs = store.list("placementRuns", order_by="-createdAt", limit=1)
    return {"shelves": shelves, "suggestions": [s for s in items if s.get("status") == "open"],
            "lastRun": runs[0] if runs else None}


@router.post("/shelf/suggestions/{suggestion_id}/{action}")
def decide_suggestion(suggestion_id: str, action: Literal["apply", "dismiss"], user: CurrentUser = Depends(require_admin),
                      store=Depends(get_store), now: datetime = Depends(get_now)):
    """Apply moves one call range, only while the stored range still matches what was suggested (409 stale_suggestion)."""
    def write(tx):
        doc = tx.get("shelfModel", "suggestions") or {}
        items = doc.get("items") or []
        s = next((i for i in items if i.get("id") == suggestion_id), None)
        if s is None:
            raise fail(404, "suggestion_not_found")
        if action == "apply":
            rules = tx.get("config", "shelfRules") or {}
            ranges = list(rules.get("callRanges") or [])
            at, src, to = s["rangeIndex"], s["from"], s["to"]
            cur = ranges[at] if 0 <= at < len(ranges) else None
            if not cur or any(cur.get(k) != src[v] for k, v in
                              (("shelfId", "shelfId"), ("bay", "bay"), ("from", "fromCall"), ("to", "toCall"))):
                raise fail(409, "stale_suggestion")
            ranges[at] = {**cur, "shelfId": to["shelfId"], "bay": to["bay"]}
            tx.set("config", "shelfRules", {"callRanges": ranges, "v": int(rules.get("v", 0)) + 1}, merge=True)
        status = "applied" if action == "apply" else "dismissed"
        tx.set("shelfModel", "suggestions", {**doc, "items": [{**i, "status": status} if i is s else i for i in items]})
        return {"ok": True, "status": status}

    return store.transaction(write)


class EventBody(BaseModel):
    copyId: str
    to: dict[str, Any]
    reason: Literal["seed", "reshelve", "add", "move", "audit"]
    titleId: str | None = None


@router.get("/shelf/location-events")
def list_events(_: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    return store.list("locationEvents", order_by="-at", limit=200)


@router.post("/shelf/location-events", status_code=201)
def add_event(body: EventBody, user: CurrentUser = Depends(require_admin), store=Depends(get_store),
              now: datetime = Depends(get_now)):
    """Append-only; the actor is always the caller."""
    import uuid

    eid = uuid.uuid4().hex
    store.set("locationEvents", eid, {**body.model_dump(exclude_none=True), "actorUid": user.uid, "at": now.isoformat()})
    return {"id": eid, "ok": True}
