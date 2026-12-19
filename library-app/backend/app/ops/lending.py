"""Borrow and return: each action is one store transaction over the copy, its lock, custody, the loan and availability.
Document shapes are the ones the app already uses (`ActiveRequest`, `StudentLoan`, custody, availability by department)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from app.ops.core import OpsRules, format_due, ist_today

REFERENCE = "reference"


class LendingError(Exception):
    def __init__(self, code: str, status: int = 409) -> None:
        super().__init__(code)
        self.code, self.status = code, status


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12].upper()}"


def adjust_availability(tx, book: dict, delta: int, due: str | None = None) -> None:
    """On-shelf count of the copy's title (and the back-on date once none is left). Reference copies are not tracked."""
    dept, tid = book.get("availDept"), book.get("titleId")
    if not dept or not tid or book.get("resourceType") == REFERENCE:
        return
    data = tx.get("availability", dept) or {}
    counts, back = dict(data.get("counts") or {}), dict(data.get("backOn") or {})
    counts[tid] = max(0, int(counts.get(tid, 0)) + delta)
    earlier = back.pop(tid, None)
    if counts[tid] == 0 and due:
        back[tid] = min(earlier, due) if earlier else due
    tx.set("availability", dept, {"counts": counts, "backOn": back})


def _audit(tx, actor: str, action: str, target: str, now: datetime, summary: str = "") -> None:
    tx.set("auditLog", uuid.uuid4().hex, {"actorUid": actor, "action": action, "target": target, "summary": summary,
                                          "at": now.isoformat()})


def _request(tx, request_id: str) -> dict:
    req = tx.get("activeRequests", request_id)
    if req is None:
        raise LendingError("request_not_found", 404)
    if req.get("status") != "pending":
        raise LendingError("request_not_pending")
    return req


def _new_request(kind: str, book_id: str, src: dict, uid: str, who: str, now: datetime) -> dict:
    return {"id": _id("REQ"), "type": kind, "bookId": book_id, "bookTitle": src.get("title") or src.get("bookTitle"),
            "bookAuthor": src.get("author") or src.get("bookAuthor"), "category": src.get("category"),
            "shelfId": src.get("shelfId"), "studentId": uid, "studentUid": uid, "studentName": who,
            "requestDate": ist_today(now).isoformat(), "status": "pending", "createdAt": now.isoformat()}


def student_label(user: dict | None, fallback: str) -> str:
    name = (user or {}).get("name") or fallback
    dept = (user or {}).get("department")
    return f"{name} ({dept})" if dept else name


def request_borrow(store, uid: str, who: str, book_id: str, now: datetime) -> dict:
    """The `borrowLocks/{copy}` document is the atomic "someone already asked" guard."""
    def body(tx):
        book = tx.get("books", book_id)
        if book is None:
            raise LendingError("book_not_found", 404)
        if book.get("resourceType") == REFERENCE:
            raise LendingError("reference_copy_not_borrowable")
        if book.get("status") != "on_shelf":
            raise LendingError("book_not_available")
        lock = tx.get("borrowLocks", book_id)
        if lock is not None:
            if lock.get("studentUid") != uid:
                raise LendingError("book_locked")
            mine = tx.get("activeRequests", lock.get("requestId", ""))
            if mine and mine.get("status") == "pending":
                return mine
        req = _new_request("borrow", book_id, book, uid, who, now)
        tx.set("activeRequests", req["id"], req)
        tx.set("borrowLocks", book_id, {"requestId": req["id"], "studentUid": uid, "createdAt": req["requestDate"]})
        return req

    return store.transaction(body)


def request_return(store, uid: str, who: str, loan_id: str, now: datetime) -> dict:
    def body(tx):
        loan = tx.get("loans", loan_id)
        if loan is None:
            raise LendingError("loan_not_found", 404)
        if loan.get("studentUid") != uid:
            raise LendingError("not_your_loan", 403)
        if loan.get("status") != "active":
            raise LendingError("loan_not_active")
        book_id = loan["bookId"]
        book = tx.get("books", book_id)
        custody = tx.get("bookCustody", book_id) or {}
        if book is None:
            raise LendingError("book_not_found", 404)
        if custody.get("uid") != uid:
            raise LendingError("not_your_loan", 403)
        if book.get("status") != "borrowed":
            raise LendingError("book_not_borrowed")
        req = {**_new_request("return", book_id, loan, uid, who, now), "loanId": loan_id, "dueDate": loan.get("dueDate")}
        tx.set("books", book_id, {"status": "return_pending"}, merge=True)
        tx.set("loans", loan_id, {"status": "return_pending", "updatedAt": now.isoformat()}, merge=True)
        tx.set("activeRequests", req["id"], req)
        return req

    return store.transaction(body)


def approve(store, actor: str, approver: str, request_id: str, now: datetime) -> dict:
    """Approve a pending borrow (issues the loan) or return (closes it)."""
    def body(tx):
        req = _request(tx, request_id)
        book_id = req["bookId"]
        book = tx.get("books", book_id)
        if book is None:
            raise LendingError("book_not_found", 404)
        if req.get("type") == "borrow":
            return {"ok": True, "loan": _issue(tx, actor, req, book, now)}
        _close(tx, actor, approver, req, book, now)
        return {"ok": True, "bookId": book_id}

    return store.transaction(body)


def _issue(tx, actor: str, req: dict, book: dict, now: datetime) -> dict:
    book_id = req["bookId"]
    if book.get("resourceType") == REFERENCE:
        raise LendingError("reference_copy_not_borrowable")
    if book.get("status") != "on_shelf":
        raise LendingError("book_not_available")
    rules = OpsRules.from_doc(tx.get("config", "rules"))
    today = ist_today(now)
    due = today + timedelta(days=rules.loanDays)
    issued, shown, due_iso = today.isoformat(), format_due(due), due.isoformat()
    loan_id = _id("LOAN")
    custody = tx.get("bookCustody", book_id) or {}
    owner = {"studentId": req.get("studentId"), "studentName": req.get("studentName"), "borrowedDate": issued,
             "dueDate": shown, "loanId": loan_id}
    entry = {k: v for k, v in owner.items()}
    loan = {"loanId": loan_id, "requestId": req["id"], "bookId": book_id, "titleId": book.get("titleId"),
            "bookTitle": req.get("bookTitle"), "bookAuthor": req.get("bookAuthor"), "category": req.get("category"),
            "shelfId": req.get("shelfId"), "studentId": req.get("studentId"), "studentUid": req.get("studentUid"),
            "studentName": req.get("studentName"), "issueDate": issued, "dueDate": shown, "dueAt": due_iso,
            "status": "active", "lateFeePerDay": "$1.00", "renewals": 0, "updatedAt": now.isoformat()}
    tx.set("books", book_id, {"status": "borrowed", "unavailableUntil": shown}, merge=True)
    tx.set("bookCustody", book_id, {"uid": req.get("studentUid"), "currentOwner": owner,
                                    "history": [entry, *(custody.get("history") or [])]})
    tx.set("activeRequests", req["id"], {"status": "approved", "loanId": loan_id, "dueDate": shown}, merge=True)
    tx.set("loans", loan_id, loan)
    tx.delete("borrowLocks", book_id)
    adjust_availability(tx, book, -1, due_iso)
    _audit(tx, actor, "lending.approve", loan_id, now, f"book={book_id}")
    return loan


def _close(tx, actor: str, approver: str, req: dict, book: dict, now: datetime) -> None:
    book_id, loan_id = req["bookId"], req.get("loanId")
    loan = tx.get("loans", loan_id) if loan_id else None
    custody = tx.get("bookCustody", book_id) or {}
    today = ist_today(now).isoformat()
    history = list(custody.get("history") or [])
    closed = {"loanId": loan_id or "", "studentId": req.get("studentId"), "studentName": req.get("studentName"),
              "borrowedDate": (loan or {}).get("issueDate") or today, "dueDate": req.get("dueDate") or "",
              "returnedDate": today, "returnApprovedBy": approver}
    at = next((i for i, h in enumerate(history) if h.get("loanId") == loan_id), None)
    if at is None:
        history.insert(0, closed)
    else:
        history[at] = {**history[at], **closed}
    tx.set("books", book_id, {"status": "on_shelf", "unavailableUntil": None}, merge=True)
    tx.set("bookCustody", book_id, {"uid": None, "currentOwner": None, "history": history})
    if loan is not None:
        tx.set("loans", loan_id, {"status": "returned", "returnedDate": today, "returnApprovedBy": approver,
                                  "updatedAt": now.isoformat()}, merge=True)
    tx.set("activeRequests", req["id"], {"status": "approved"}, merge=True)
    adjust_availability(tx, book, 1)
    _audit(tx, actor, "lending.return", book_id, now)


def decline(store, actor: str, request_id: str, now: datetime) -> dict:
    def body(tx):
        req = _request(tx, request_id)
        book_id = req["bookId"]
        if req.get("type") == "borrow":
            lock = tx.get("borrowLocks", book_id)
            if lock and lock.get("requestId") == request_id:
                tx.delete("borrowLocks", book_id)
        elif req.get("loanId") and tx.get("loans", req["loanId"]):
            tx.set("loans", req["loanId"], {"status": "active", "updatedAt": now.isoformat()}, merge=True)
            tx.set("books", book_id, {"status": "borrowed"}, merge=True)
        tx.set("activeRequests", request_id, {"status": "rejected"}, merge=True)
        _audit(tx, actor, "lending.decline", request_id, now)
        return {"ok": True}

    return store.transaction(body)
