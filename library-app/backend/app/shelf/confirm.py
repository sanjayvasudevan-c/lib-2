"""Confirm where a copy stands: one transaction over the copy, shelf slot counters, the title's location memory, the
reshelve task and an append-only location event (the former client-side Firestore transaction)."""
from __future__ import annotations

import re
import uuid
from datetime import datetime

from app.shelf.config import slot_key

REASONS = ("seed", "reshelve", "add", "move", "audit")
DEFAULT_RULES = {"referencePolicy": "ref_shelf", "referenceShelf": "SH-REF-1", "referenceRow": 1}


class PlacementError(Exception):
    def __init__(self, code: str, status: int = 409) -> None:
        super().__init__(code)
        self.code, self.status = code, status


def full_key(s: dict) -> str:
    return f"{s['shelfId']}:B{s['bay']}:R{s['row']}"


def same_slot(a: dict, b: dict) -> bool:
    return all(a.get(k) == b.get(k) for k in ("shelfId", "bay", "row"))


def _cap(shelf: dict, slot: dict) -> tuple[int, int]:
    e = (shelf.get("slots") or {}).get(slot_key(slot["bay"], slot["row"])) or {}
    return int(e.get("cap", shelf.get("slotCapacity", 0))), int(e.get("used", 0))


def _memory(prev: dict | None, src: dict | None, to: dict, now: str) -> dict:
    counts, current = dict((prev or {}).get("counts") or {}), dict((prev or {}).get("current") or {})
    tk = full_key(to)
    counts[tk] = counts.get(tk, 0) + 1
    top = sorted(counts, key=lambda k: (-counts[k], k))[:5]
    if src:
        fk = full_key(src)
        if fk in current:
            current[fk] -= 1
            if current[fk] <= 0:
                del current[fk]
    current[tk] = current.get(tk, 0) + 1
    home = min(current, key=lambda k: (-current[k], k))
    m = re.match(r"^(.+):B(\d+):R(\d+)$", home)
    return {"home": {"shelfId": m[1], "bay": int(m[2]), "row": int(m[3])},
            "counts": {k: counts[k] for k in sorted(top)}, "current": current, "lastAt": now}


def confirm(tx, actor: str, copy_id: str, slot: dict, reason: str, now: datetime, *, suggestion: dict | None = None,
            task_id: str | None = None, note: str | None = None, new_copy: dict | None = None) -> dict:
    """Raises PlacementError. Idempotent when the reshelve task is already done."""
    if reason not in REASONS:
        raise PlacementError("invalid_reason", 422)
    iso = now.isoformat()
    slot = {"shelfId": slot["shelfId"], "bay": int(slot["bay"]), "row": int(slot["row"])}
    copy = new_copy if new_copy is not None else tx.get("books", copy_id)
    if copy is None:
        raise PlacementError("book_not_found", 404)
    task = tx.get("reshelveTasks", task_id) if task_id else None
    if task_id and task is None:
        raise PlacementError("task_not_found", 404)
    if task and task.get("status") == "done":
        return {"slot": task.get("finalSlot") or slot, "source": "manual", "accepted": False, "eventId": "", "changed": False}

    old = copy.get("loc") or {}
    src = {k: old[k] for k in ("shelfId", "bay", "row")} if old.get("shelfId") else None
    to_shelf = tx.get("shelves", slot["shelfId"])
    if not to_shelf or not (1 <= slot["bay"] <= to_shelf.get("bays", 0) and 1 <= slot["row"] <= to_shelf.get("rows", 0)):
        raise PlacementError("slot_outside_geometry", 422)
    rules = {**DEFAULT_RULES, **(tx.get("config", "shelfRules") or {})}
    if copy.get("resourceType") == "reference":
        ok = slot["shelfId"] == rules["referenceShelf"] or (
            rules["referencePolicy"] == "top_row_same_bay" and slot["row"] == rules["referenceRow"])
        if not ok:
            raise PlacementError("reference_slot", 422)

    changed = src is None or not same_slot(src, slot)
    cap, used = _cap(to_shelf, slot)
    if changed and used >= cap:
        raise PlacementError("slot_full")

    best = (suggestion or {}).get("best")
    hit = bool(best) and same_slot(best["slot"], slot)
    source = "audit" if reason == "audit" else ("suggest" if hit else "override") if best else "manual"
    accepted = hit and reason != "audit"
    loc = {**slot, "confirmedAt": iso, "confirmedBy": actor, "source": source}
    fields = {"loc": loc, "shelfId": slot["shelfId"], "row": slot["row"], "lastSeenAt": iso}
    if new_copy is not None:
        tx.set("books", copy_id, {**copy, **fields})
    else:
        tx.set("books", copy_id, fields, merge=True)

    if changed:
        shelves = {slot["shelfId"]: to_shelf}
        if src and src["shelfId"] != slot["shelfId"]:
            other = tx.get("shelves", src["shelfId"])
            if other:
                shelves[src["shelfId"]] = other
        slots = {sid: dict(s.get("slots") or {}) for sid, s in shelves.items()}

        def bump(where: dict, delta: int) -> None:
            c, u = _cap(shelves[where["shelfId"]], where)
            slots[where["shelfId"]][slot_key(where["bay"], where["row"])] = {"cap": c, "used": max(0, u + delta)}

        bump(slot, 1)
        if src and src["shelfId"] in shelves:
            bump(src, -1)
        for sid in shelves:
            tx.set("shelves", sid, {"slots": slots[sid]}, merge=True)

    tid = copy.get("titleId")
    if tid:
        title = tx.get("titles", tid) or {}
        memory = _memory(title.get("locMemory"), src if changed else slot, slot, iso)
        tx.set("titles", tid, {"locMemory": memory}, merge=True)

    event_id = uuid.uuid4().hex
    event = {"copyId": copy_id, "titleId": tid, "callNo": copy.get("callNo"), "dept": copy.get("department"),
             "from": src, "to": slot, "reason": reason, "accepted": accepted, "actorUid": actor, "at": iso,
             "suggested": {k: best.get(k) for k in ("slot", "rule", "score")} if best else None, "overrideNote": note}
    tx.set("locationEvents", event_id, {k: v for k, v in event.items() if v is not None})
    if task:
        tx.set("reshelveTasks", task_id, {"status": "done", "doneAt": iso, "doneBy": actor, "finalSlot": slot}, merge=True)
    return {"slot": slot, "source": source, "accepted": accepted, "eventId": event_id, "changed": changed}
