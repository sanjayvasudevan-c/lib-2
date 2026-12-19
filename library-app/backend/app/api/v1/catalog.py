"""Copies, availability, shelves, titles and config. Readable by any signed-in user, written by admins; borrower
identity (`bookCustody`) is joined in for admins only."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.v1.common import csv_ids, fail
from app.api.v1.shelf_routes import SlotBody, placement_error
from app.auth import CurrentUser, require_admin, require_user
from app.catalog.model import copy_id as make_copy_id
from app.cms.deps import get_store
from app.ops.deps import get_now
from app.ops.lending import adjust_availability
from app.shelf import confirm as placement

router = APIRouter()
PAGE_MAX = 50
CONFIG_DOCS = ("app", "rules", "shelfRules", "ambient")
META_DOCS = ("manifest", "accession")
BORROWER_KEYS = ("currentOwner", "history")


def _public(book_id: str, doc: dict) -> dict:
    return {**{k: v for k, v in doc.items() if k not in BORROWER_KEYS}, "id": book_id}


def _view(store, books: list[dict], user: CurrentUser) -> list[dict]:
    out = [_public(b["id"], b) for b in books]
    if user.role != "admin":
        return out
    off = [b["id"] for b in out if b.get("status") != "on_shelf"]
    custody = store.get_many("bookCustody", off)
    for b in out:
        held = custody.get(b["id"]) or {}
        b["currentOwner"], b["history"] = held.get("currentOwner"), held.get("history") or []
    return out


@router.get("/catalog/books")
def books_page(shelfId: str | None = None, department: str | None = None, titleIds: str | None = None,
               accFrom: int | None = None, accTo: int | None = None, after: int | None = None,
               limit: int = Query(default=PAGE_MAX, ge=1, le=PAGE_MAX),
               user: CurrentUser = Depends(require_user), store=Depends(get_store)):
    """A page ordered by accNo; `next` is the accNo to pass as `after`."""
    where: list = []
    if shelfId:
        where.append(("shelfId", "==", shelfId))
    if department:
        where.append(("department", "==", department))
    if titleIds is not None:
        ids = csv_ids(titleIds, 30)
        if not ids:
            return {"items": [], "next": None}
        where.append(("titleId", "in", ids))
    lower = max(x for x in (accFrom, None if after is None else after + 1, 0) if x is not None)
    where.append(("accNo", ">=", lower))
    if accTo is not None:
        where.append(("accNo", "<=", accTo))
    rows = store.list("books", where=where, order_by="accNo", limit=limit + 1)
    items = _view(store, rows[:limit], user)
    return {"items": items, "next": items[-1]["accNo"] if len(rows) > limit else None}


@router.get("/catalog/books/by-ids")
def books_by_ids(ids: str, user: CurrentUser = Depends(require_user), store=Depends(get_store)):
    wanted = csv_ids(ids)
    found = store.get_many("books", wanted)
    return _view(store, [{**found[i], "id": i} for i in wanted if i in found], user)


@router.get("/catalog/counts")
def book_counts(_: CurrentUser = Depends(require_user), store=Depends(get_store)):
    return {"borrowed": len(store.list("books", where=[("status", "==", "borrowed")])),
            "returnPending": len(store.list("books", where=[("status", "==", "return_pending")]))}


@router.get("/catalog/books/{copy_id}")
def get_book(copy_id: str, user: CurrentUser = Depends(require_user), store=Depends(get_store)):
    doc = store.get("books", copy_id)
    if doc is None:
        raise fail(404, "book_not_found")
    return _view(store, [{**doc, "id": copy_id}], user)[0]


class Placement(BaseModel):
    slot: SlotBody
    suggestion: dict[str, Any] | None = None
    note: str | None = Field(default=None, max_length=500)


class BookFields(BaseModel):
    model_config = ConfigDict(extra="forbid")  # status, ids and accession numbers are never set from here

    title: str | None = Field(default=None, min_length=1, max_length=500)
    author: str | None = Field(default=None, max_length=500)
    category: str | None = Field(default=None, max_length=100)
    shelfId: str | None = Field(default=None, max_length=40)
    row: int | None = Field(default=None, ge=1, le=100)
    description: str | None = Field(default=None, max_length=2000)


class BookInput(BookFields):
    title: str = Field(min_length=1, max_length=500)
    bay: int | None = None
    placement: Placement | None = None


@router.post("/catalog/books", status_code=201)
def add_book(body: BookInput, user: CurrentUser = Depends(require_admin), store=Depends(get_store),
             now: datetime = Depends(get_now)):
    """New copy with the next accession number; with `placement` it is created and placed in one transaction."""
    def create(tx):
        counter = tx.get("meta", "accession") or {}
        acc = int(counter.get("next") or 0)
        if not acc:
            acc = max((b.get("accNo") or 0 for b in tx.list("books")), default=0) + 1
        cid = make_copy_id(acc)
        if tx.get("books", cid) is not None:
            raise fail(409, "book_already_exists")
        doc = {"id": cid, "accNo": acc, "title": body.title, "author": body.author or "", "category": body.category or "",
               "shelfId": body.shelfId, "row": body.row or 1, "status": "on_shelf", "resourceType": "issuable",
               "loc": None, "description": body.description or ""}
        tx.set("meta", "accession", {"next": acc + 1})
        if body.placement is None:
            tx.set("books", cid, doc)
            return doc
        p = body.placement
        placed = placement.confirm(tx, user.uid, cid, p.slot.model_dump(), "add", now, suggestion=p.suggestion,
                                   note=p.note, new_copy=doc)
        slot = placed["slot"]
        return {**doc, "shelfId": slot["shelfId"], "row": slot["row"], "loc": {**slot, "source": placed["source"]}}

    try:
        return store.transaction(create)
    except placement.PlacementError as exc:
        raise placement_error(exc)


@router.patch("/catalog/books/{copy_id}")
def update_book(copy_id: str, body: BookFields, _: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    def write(tx):
        doc = tx.get("books", copy_id)
        if doc is None:
            raise fail(404, "book_not_found")
        patch = body.model_dump(exclude_none=True)
        tx.set("books", copy_id, patch, merge=True)
        return _public(copy_id, {**doc, **patch})

    return store.transaction(write)


class BookStatusBody(BaseModel):
    status: Literal["on_shelf", "borrowed", "return_pending"]
    unavailableUntil: str | None = None
    currentOwner: dict[str, Any] | None = None
    historyEntry: dict[str, Any] | None = None


@router.put("/catalog/books/{copy_id}/status")
def set_book_status(copy_id: str, body: BookStatusBody, _: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    """Desk correction of a copy's status; custody history and availability follow in the same transaction."""
    def write(tx):
        doc = tx.get("books", copy_id)
        if doc is None:
            raise fail(404, "book_not_found")
        custody = tx.get("bookCustody", copy_id) or {}
        history = list(custody.get("history") or [])
        entry = body.historyEntry
        if entry:
            at = next((i for i, h in enumerate(history) if h.get("loanId") == entry.get("loanId")), None)
            if at is None:
                history.insert(0, entry)
            else:
                history[at] = {**history[at], **entry}
        owner = body.currentOwner if "currentOwner" in body.model_fields_set else custody.get("currentOwner")
        was, now_on = doc.get("status") == "on_shelf", body.status == "on_shelf"
        tx.set("books", copy_id, {"status": body.status, "unavailableUntil": body.unavailableUntil}, merge=True)
        tx.set("bookCustody", copy_id, {"uid": None if now_on else custody.get("uid"), "currentOwner": owner, "history": history})
        if was != now_on:
            adjust_availability(tx, doc, 1 if now_on else -1)
        return {**_public(copy_id, doc), "status": body.status, "unavailableUntil": body.unavailableUntil,
                "currentOwner": owner, "history": history}

    return store.transaction(write)


@router.delete("/catalog/books/{copy_id}")
def delete_book(copy_id: str, _: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    def remove(tx):
        doc = tx.get("books", copy_id)
        if doc is None:
            raise fail(404, "book_not_found")
        if doc.get("status") == "on_shelf":
            adjust_availability(tx, doc, -1)
        tx.delete("books", copy_id)
        return {"ok": True}

    return store.transaction(remove)


@router.get("/catalog/custody/{copy_id}")
def get_custody(copy_id: str, user: CurrentUser = Depends(require_user), store=Depends(get_store)):
    """Admin, or the student holding the copy."""
    doc = store.get("bookCustody", copy_id)
    if user.role != "admin" and (doc is None or doc.get("uid") != user.uid):
        raise fail(403, "forbidden")
    return doc


@router.get("/catalog/availability")
def availability(dept: str | None = None, _: CurrentUser = Depends(require_user), store=Depends(get_store)):
    """One department's `{counts, backOn}`, or `{dept: {...}}` for all."""
    if dept:
        return store.get("availability", dept) or {"counts": {}, "backOn": {}}
    return {d.pop("id"): d for d in store.list("availability")}


@router.get("/catalog/shelves")
def shelves(_: CurrentUser = Depends(require_user), store=Depends(get_store)):
    return store.list("shelves", order_by="order")


@router.get("/catalog/titles")
def titles(ids: str, _: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    wanted = csv_ids(ids)
    found = store.get_many("titles", wanted)
    return [{**found[i], "id": i} for i in wanted if i in found]


@router.get("/config/{doc_id}")
def get_config(doc_id: str, _: CurrentUser = Depends(require_user), store=Depends(get_store)):
    if doc_id not in CONFIG_DOCS:
        raise fail(404, "not_found")
    return store.get("config", doc_id) or {}


@router.put("/config/{doc_id}")
def put_config(doc_id: str, body: dict[str, Any], _: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    if doc_id not in CONFIG_DOCS:
        raise fail(404, "not_found")
    store.set("config", doc_id, body)
    return {"ok": True, "data": body}


@router.get("/meta/{doc_id}")
def get_meta(doc_id: str, _: CurrentUser = Depends(require_user), store=Depends(get_store)):
    if doc_id not in META_DOCS:
        raise fail(404, "not_found")
    return store.get("meta", doc_id) or {}
