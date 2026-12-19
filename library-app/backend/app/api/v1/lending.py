"""Borrow/return requests and loans. Students see their own; admins see all and decide. Renewal: /v1/loans/{id}/renew."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.api.v1.common import fail
from app.auth import CurrentUser, require_admin, require_user
from app.cms.deps import get_store
from app.ops import lending
from app.ops.deps import get_now

router = APIRouter()
LIST_MAX = 500  # newest first


def _run(fn):
    try:
        return fn()
    except lending.LendingError as exc:
        raise fail(exc.status, exc.code)


class BorrowBody(BaseModel):
    bookId: str


@router.post("/lending/request", status_code=201)
def borrow(body: BorrowBody, user: CurrentUser = Depends(require_user), store=Depends(get_store),
           now: datetime = Depends(get_now)):
    who = lending.student_label(store.get("users", user.uid), user.email)
    return _run(lambda: lending.request_borrow(store, user.uid, who, body.bookId, now))


@router.post("/lending/loans/{loan_id}/return-request", status_code=201)
def return_request(loan_id: str, user: CurrentUser = Depends(require_user), store=Depends(get_store),
                   now: datetime = Depends(get_now)):
    who = lending.student_label(store.get("users", user.uid), user.email)
    return _run(lambda: lending.request_return(store, user.uid, who, loan_id, now))


@router.get("/lending/requests")
def list_requests(status: Literal["pending", "approved", "rejected"] | None = None,
                  type: Literal["borrow", "return"] | None = None, bookId: str | None = None,
                  limit: int = Query(LIST_MAX, ge=1, le=LIST_MAX),
                  user: CurrentUser = Depends(require_user), store=Depends(get_store)):
    where: list = [] if user.role == "admin" else [("studentUid", "==", user.uid)]
    where += [(f, "==", v) for f, v in (("status", status), ("type", type), ("bookId", bookId)) if v]
    return store.list("activeRequests", where=where, order_by="-createdAt", limit=limit)


@router.post("/lending/requests/{request_id}/approve")
def approve(request_id: str, admin: CurrentUser = Depends(require_admin), store=Depends(get_store),
            now: datetime = Depends(get_now)):
    approver = (store.get("users", admin.uid) or {}).get("name") or "Circulation Desk"
    return _run(lambda: lending.approve(store, admin.uid, approver, request_id, now))


@router.post("/lending/requests/{request_id}/decline")
def decline(request_id: str, admin: CurrentUser = Depends(require_admin), store=Depends(get_store),
            now: datetime = Depends(get_now)):
    return _run(lambda: lending.decline(store, admin.uid, request_id, now))


@router.get("/lending/loans")
def list_loans(status: Literal["active", "return_pending", "returned"] | None = None, updatedAfter: str | None = None,
               studentUid: str | None = None, limit: int = Query(LIST_MAX, ge=1, le=LIST_MAX),
               user: CurrentUser = Depends(require_user), store=Depends(get_store)):
    """Own loans (admins: all, or one student's). `updatedAfter` (ISO time) gives the incremental sync."""
    owner = studentUid if user.role == "admin" else user.uid
    where: list = [("studentUid", "==", owner)] if owner else []
    if status:
        where.append(("status", "==", status))
    # With `updatedAfter` the cut is applied after the filter, so an incremental sync is not silently truncated.
    rows = store.list("loans", where=where, order_by="-updatedAt", limit=None if updatedAfter else limit)
    return [r for r in rows if not updatedAfter or str(r.get("updatedAt") or "") > updatedAfter][:limit]
