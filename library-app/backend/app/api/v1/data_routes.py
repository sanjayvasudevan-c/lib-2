"""REST API routes replacing direct client-side Firestore reads and writes.

Every route enforces the same access rules as the former `firestore.rules.tmpl`:
- Own data only for users, private docs, loans, read later, notifications
- Admin-only for books/titles mutations, lending approvals/returns, shelf ops, auditLog
- Draft-only CMS creates and status/version-locked edits for editors & club owners
- Club owners scoped strictly to their own clubId
- Reference copies cannot be borrowed
- One renewal max, refused if overdue or borrow-locked
- Borrower identity (`bookCustody`) is admin-only
- Book requests never expose requester or voter UIDs to students
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.auth import CurrentUser, require_admin, require_content_team, require_user
from app.cms.deps import get_store
from app.db.base import get_db
from app.db.models import (
    ActiveRequest,
    AuditLog,
    Availability,
    Book,
    BookCustody,
    BookRequest,
    BookRequestVoter,
    BorrowLock,
    Feedback,
    Leaderboard,
    Loan,
    LocationEvent,
    Notification,
    PlacementRun,
    ReadLater,
    ReshelveTask,
    Review,
    ReviewReport,
    ReviewVote,
    Shelf,
    ShelfModel,
    Title,
    User,
    UserPrivateDoc,
    UserStats,
)
from app.settings import Settings, get_settings

router = APIRouter()

CMS_COLLECTIONS = {"titleContent", "topics", "reels", "roadmaps", "weeklyIssues", "clubs", "posts"}
ALLOWED_PRIVATE_DOCS = {"prefs", "activity", "roadmapProgress", "requests"}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _for_update(stmt, db: Session):
    if db.bind and db.bind.dialect.name == "postgresql":
        return stmt.with_for_update()
    return stmt


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.strip().lower()).strip("-")[:100] or str(uuid.uuid4())[:8]


def _book_dict(b: Book) -> dict:
    return {
        "id": b.id,
        "titleId": b.title_id,
        "accNo": b.acc_no,
        "department": b.department,
        "shelfId": b.shelf_id,
        "bay": b.bay,
        "row": b.row,
        "status": b.status,
        "resourceType": b.resource_type,
        "title": b.title,
        "author": b.author,
        **(b.data or {}),
    }


def _loan_dict(l: Loan) -> dict:
    return {
        "id": l.id,
        "studentUid": l.student_uid,
        "bookId": l.book_id,
        "titleId": l.title_id,
        "status": l.status,
        "issuedAt": l.issued_at.isoformat() if l.issued_at else None,
        "dueAt": l.due_at.isoformat() if l.due_at else None,
        "returnedAt": l.returned_at.isoformat() if l.returned_at else None,
        "renewals": l.renewals,
        "updatedAt": l.updated_at.isoformat() if l.updated_at else None,
        **(l.data or {}),
    }


def _req_dict(r: ActiveRequest) -> dict:
    return {
        "id": r.id,
        "studentUid": r.student_uid,
        "bookId": r.book_id,
        "type": r.type,
        "status": r.status,
        "createdAt": r.created_at.isoformat() if r.created_at else None,
        "updatedAt": r.updated_at.isoformat() if r.updated_at else None,
        **(r.data or {}),
    }


def _recompute_title_availability(db: Session, title_id: str) -> None:
    if not title_id:
        return
    books = db.execute(select(Book).where(Book.title_id == title_id)).scalars().all()
    total = len(books)
    available = 0
    by_dept: dict[str, dict[str, int]] = {}
    for b in books:
        d = by_dept.setdefault(b.department or "General", {"total": 0, "available": 0})
        d["total"] += 1
        if b.status == "available" and b.resource_type != "reference":
            available += 1
            d["available"] += 1
    payload = {"titleId": title_id, "total": total, "available": available, "byDept": by_dept}
    row = db.get(Availability, title_id)
    if row is None:
        db.add(Availability(id=title_id, data=payload))
    else:
        row.data = payload
        row.updated_at = _utcnow()


# ---- User Profile & Private Docs ----

class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    department: str | None = Field(default=None, max_length=100)
    pushTokens: list[str] | None = None
    notificationPrefs: dict[str, Any] | None = None


@router.patch("/users/me")
def update_my_profile(body: ProfileUpdate, user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    row = db.get(User, user.uid)
    if row is None:
        raise HTTPException(status_code=404, detail="user_not_found")
    if body.name is not None:
        row.name = body.name.strip()
    if body.department is not None:
        row.department = body.department.strip()
    if body.pushTokens is not None:
        if len(body.pushTokens) > 5:
            raise HTTPException(status_code=400, detail="too_many_push_tokens")
        row.push_tokens = body.pushTokens
    if body.notificationPrefs is not None:
        row.notification_prefs = body.notificationPrefs
    db.commit()
    return {
        "uid": row.uid,
        "email": row.email,
        "role": row.role,
        "name": row.name,
        "department": row.department,
        "pushTokens": row.push_tokens,
        "notificationPrefs": row.notification_prefs,
    }


@router.get("/users/me/private/{doc_id}")
def get_private_doc(doc_id: str, user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    if doc_id not in ALLOWED_PRIVATE_DOCS:
        raise HTTPException(status_code=404, detail="not_found")
    row = db.get(UserPrivateDoc, (user.uid, doc_id))
    return row.data if row else {}


@router.put("/users/me/private/{doc_id}")
def put_private_doc(doc_id: str, body: dict[str, Any], user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    if doc_id not in ALLOWED_PRIVATE_DOCS:
        raise HTTPException(status_code=404, detail="not_found")
    row = db.get(UserPrivateDoc, (user.uid, doc_id))
    if row is None:
        db.add(UserPrivateDoc(user_uid=user.uid, doc_id=doc_id, data=body))
    else:
        row.data = body
        row.updated_at = _utcnow()
    db.commit()
    return {"ok": True, "data": body}


# ---- Catalog, Availability, Shelves, Config ----

@router.get("/catalog/books")
def list_books(
    q: str | None = Query(default=None, max_length=200),
    department: str | None = None,
    shelfId: str | None = None,
    titleId: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    _: CurrentUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    stmt = select(Book)
    if department:
        stmt = stmt.where(Book.department == department)
    if shelfId:
        stmt = stmt.where(Book.shelf_id == shelfId)
    if titleId:
        stmt = stmt.where(Book.title_id == titleId)
    if q:
        pat = f"%{q.strip()}%"
        stmt = stmt.where((Book.title.ilike(pat)) | (Book.author.ilike(pat)) | (Book.acc_no.ilike(pat)))
    rows = db.execute(stmt.order_by(Book.acc_no).limit(limit)).scalars().all()
    return [_book_dict(b) for b in rows]


@router.get("/catalog/books/{copy_id}")
def get_book(copy_id: str, _: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    row = db.get(Book, copy_id)
    if row is None:
        raise HTTPException(status_code=404, detail="book_not_found")
    return _book_dict(row)


@router.post("/catalog/books", status_code=201)
def create_book(body: dict[str, Any], _: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    copy_id = str(body.get("id") or body.get("accNo") or f"COPY-{uuid.uuid4().hex[:8].upper()}")
    if db.get(Book, copy_id) is not None:
        raise HTTPException(status_code=409, detail="book_already_exists")
    title_id = str(body.get("titleId") or f"T-{uuid.uuid4().hex[:6].upper()}")
    row = Book(
        id=copy_id,
        title_id=title_id,
        acc_no=str(body.get("accNo") or copy_id),
        department=str(body.get("department") or "General"),
        shelf_id=str(body.get("shelfId") or "A1"),
        bay=str(body.get("bay") or "1"),
        row=str(body.get("row") or "1"),
        status=str(body.get("status") or "available"),
        resource_type=str(body.get("resourceType") or "issuable"),
        title=str(body.get("title") or "Untitled"),
        author=str(body.get("author") or ""),
        data=body,
    )
    db.add(row)
    _recompute_title_availability(db, title_id)
    db.commit()
    return _book_dict(row)


@router.patch("/catalog/books/{copy_id}")
def update_book(copy_id: str, body: dict[str, Any], _: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.get(Book, copy_id)
    if row is None:
        raise HTTPException(status_code=404, detail="book_not_found")
    for k, attr in (
        ("title", "title"),
        ("author", "author"),
        ("department", "department"),
        ("shelfId", "shelf_id"),
        ("bay", "bay"),
        ("row", "row"),
        ("status", "status"),
        ("resourceType", "resource_type"),
    ):
        if k in body and body[k] is not None:
            setattr(row, attr, str(body[k]))
    row.data = {**(row.data or {}), **body}
    _recompute_title_availability(db, row.title_id)
    db.commit()
    return _book_dict(row)


@router.delete("/catalog/books/{copy_id}")
def delete_book(copy_id: str, _: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.get(Book, copy_id)
    if row is None:
        raise HTTPException(status_code=404, detail="book_not_found")
    tid = row.title_id
    db.delete(row)
    _recompute_title_availability(db, tid)
    db.commit()
    return {"ok": True}


@router.get("/catalog/availability")
def list_availability(
    titleIds: str | None = None,
    _: CurrentUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    stmt = select(Availability)
    if titleIds:
        ids = [i.strip() for i in titleIds.split(",") if i.strip()]
        stmt = stmt.where(Availability.id.in_(ids))
    rows = db.execute(stmt.limit(500)).scalars().all()
    return {r.id: r.data for r in rows}


@router.get("/catalog/shelves")
def list_shelves(_: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    return [r.data for r in db.execute(select(Shelf).order_by(Shelf.id)).scalars().all()]


@router.get("/config/{doc_id}")
def get_config_doc(doc_id: str, _: CurrentUser = Depends(require_user), store=Depends(get_store)):
    return store.get("config", doc_id) or {}


@router.put("/config/{doc_id}")
def put_config_doc(doc_id: str, body: dict[str, Any], _: CurrentUser = Depends(require_admin), store=Depends(get_store)):
    store.set("config", doc_id, body)
    return {"ok": True, "data": body}


# ---- Lending (transactional with SELECT ... FOR UPDATE) ----

class LendingRequestBody(BaseModel):
    bookId: str
    type: Literal["borrow", "return"] = "borrow"


@router.post("/lending/request", status_code=201)
def create_lending_request(
    body: LendingRequestBody,
    user: CurrentUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    book = db.execute(_for_update(select(Book).where(Book.id == body.bookId), db)).scalar_one_or_none()
    if book is None:
        raise HTTPException(status_code=404, detail="book_not_found")

    if body.type == "borrow":
        if book.resource_type == "reference":
            raise HTTPException(status_code=409, detail="reference_copy_not_borrowable")
        if book.status != "available":
            raise HTTPException(status_code=409, detail="book_not_available")
        existing_lock = db.execute(_for_update(select(BorrowLock).where(BorrowLock.book_id == book.id), db)).scalar_one_or_none()
        if existing_lock is not None:
            raise HTTPException(status_code=409, detail="book_locked")
        req_id = f"req-{uuid.uuid4().hex[:12]}"
        req = ActiveRequest(
            id=req_id,
            student_uid=user.uid,
            book_id=book.id,
            type="borrow",
            status="pending",
            data={"bookTitle": book.title, "bookId": book.id, "titleId": book.title_id},
        )
        db.add(req)
        db.add(BorrowLock(book_id=book.id, student_uid=user.uid, request_id=req_id))
        db.commit()
        return _req_dict(req)

    # return request: student must hold the copy in bookCustody
    custody = db.execute(_for_update(select(BookCustody).where(BookCustody.book_id == book.id), db)).scalar_one_or_none()
    if custody is None or custody.uid != user.uid:
        raise HTTPException(status_code=403, detail="not_your_loan")
    if book.status != "borrowed":
        raise HTTPException(status_code=409, detail="book_not_borrowed")
    req_id = f"req-{uuid.uuid4().hex[:12]}"
    book.status = "return_pending"
    if custody.loan_id:
        loan = db.get(Loan, custody.loan_id)
        if loan and loan.status == "active":
            loan.status = "return_pending"
    req = ActiveRequest(
        id=req_id,
        student_uid=user.uid,
        book_id=book.id,
        type="return",
        status="pending",
        data={"bookTitle": book.title, "bookId": book.id, "titleId": book.title_id},
    )
    db.add(req)
    db.commit()
    return _req_dict(req)


@router.get("/lending/requests")
def list_requests(user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    stmt = select(ActiveRequest)
    if user.role != "admin":
        stmt = stmt.where(ActiveRequest.student_uid == user.uid)
    rows = db.execute(stmt.order_by(desc(ActiveRequest.created_at))).scalars().all()
    return [_req_dict(r) for r in rows]


@router.post("/lending/requests/{request_id}/approve")
def approve_request(
    request_id: str,
    admin: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
    store=Depends(get_store),
):
    req = db.execute(_for_update(select(ActiveRequest).where(ActiveRequest.id == request_id), db)).scalar_one_or_none()
    if req is None:
        raise HTTPException(status_code=404, detail="request_not_found")
    if req.status != "pending":
        raise HTTPException(status_code=409, detail="request_not_pending")
    book = db.execute(_for_update(select(Book).where(Book.id == req.book_id), db)).scalar_one_or_none()
    if book is None:
        raise HTTPException(status_code=404, detail="book_not_found")

    now = _utcnow()
    rules = store.get("config", "rules") or {}
    loan_days = int(rules.get("loanDays", 14))

    if req.type == "borrow":
        if book.resource_type == "reference":
            raise HTTPException(status_code=409, detail="reference_copy_not_borrowable")
        loan_id = f"loan-{uuid.uuid4().hex[:12]}"
        due = now + timedelta(days=loan_days)
        loan = Loan(
            id=loan_id,
            student_uid=req.student_uid,
            book_id=book.id,
            title_id=book.title_id,
            status="active",
            issued_at=now,
            due_at=due,
            renewals=0,
            data={"bookTitle": book.title, "bookId": book.id, "titleId": book.title_id, "dueAt": due.isoformat()},
        )
        db.add(loan)
        book.status = "borrowed"
        custody = db.get(BookCustody, book.id)
        if custody is None:
            db.add(BookCustody(book_id=book.id, uid=req.student_uid, loan_id=loan_id))
        else:
            custody.uid = req.student_uid
            custody.loan_id = loan_id
        lock = db.get(BorrowLock, book.id)
        if lock is not None:
            db.delete(lock)
        req.status = "approved"
        _recompute_title_availability(db, book.title_id)
        db.add(AuditLog(id=str(uuid.uuid4()), actor_uid=admin.uid, action="lending.approve", target=loan_id, summary=f"book={book.id}", data={}))
        db.commit()
        return {"ok": True, "loan": _loan_dict(loan)}

    # return approval
    custody = db.get(BookCustody, book.id)
    if custody and custody.loan_id:
        loan = db.get(Loan, custody.loan_id)
        if loan:
            loan.status = "returned"
            loan.returned_at = now
    if custody:
        db.delete(custody)
    book.status = "available"
    req.status = "approved"
    _recompute_title_availability(db, book.title_id)
    db.add(AuditLog(id=str(uuid.uuid4()), actor_uid=admin.uid, action="lending.return", target=book.id, summary="returned", data={}))
    db.commit()
    return {"ok": True, "bookId": book.id}


@router.post("/lending/requests/{request_id}/decline")
def decline_request(request_id: str, admin: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    req = db.execute(_for_update(select(ActiveRequest).where(ActiveRequest.id == request_id), db)).scalar_one_or_none()
    if req is None:
        raise HTTPException(status_code=404, detail="request_not_found")
    if req.status != "pending":
        raise HTTPException(status_code=409, detail="request_not_pending")
    lock = db.get(BorrowLock, req.book_id)
    if lock and lock.student_uid == req.student_uid:
        db.delete(lock)
    req.status = "declined"
    db.add(AuditLog(id=str(uuid.uuid4()), actor_uid=admin.uid, action="lending.decline", target=request_id, summary="", data={}))
    db.commit()
    return {"ok": True}


@router.get("/lending/loans")
def list_loans(user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    stmt = select(Loan)
    if user.role != "admin":
        stmt = stmt.where(Loan.student_uid == user.uid)
    rows = db.execute(stmt.order_by(desc(Loan.updated_at))).scalars().all()
    return [_loan_dict(l) for l in rows]


@router.post("/lending/loans/{loan_id}/renew")
def renew_my_loan(
    loan_id: str,
    user: CurrentUser = Depends(require_user),
    db: Session = Depends(get_db),
    store=Depends(get_store),
):
    loan = db.execute(_for_update(select(Loan).where(Loan.id == loan_id), db)).scalar_one_or_none()
    if loan is None:
        raise HTTPException(status_code=404, detail="loan_not_found")
    if loan.student_uid != user.uid:
        raise HTTPException(status_code=403, detail="not_your_loan")
    if loan.status != "active":
        raise HTTPException(status_code=409, detail="loan_not_active")
    now = _utcnow()
    if loan.due_at and loan.due_at < now:
        raise HTTPException(status_code=409, detail="loan_overdue")
    rules = store.get("config", "rules") or {}
    max_renewals = int(rules.get("maxRenewals", 1))
    renewal_days = int(rules.get("renewalDays", 14))
    if loan.renewals >= max_renewals:
        raise HTTPException(status_code=409, detail="max_renewals_reached")
    lock = db.get(BorrowLock, loan.book_id)
    if lock is not None:
        raise HTTPException(status_code=409, detail="book_reserved")
    base_due = loan.due_at or now
    loan.due_at = base_due + timedelta(days=renewal_days)
    loan.renewals += 1
    loan.data = {**(loan.data or {}), "dueAt": loan.due_at.isoformat()}
    db.commit()
    return _loan_dict(loan)


@router.get("/lending/custody/{copy_id}")
def get_custody(copy_id: str, _: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.get(BookCustody, copy_id)
    if row is None:
        return None
    return {"bookId": row.book_id, "uid": row.uid, "loanId": row.loan_id}


# ---- Notifications & Read Later ----

@router.get("/notifications")
def list_notifications(user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    rows = (
        db.execute(select(Notification).where(Notification.uid == user.uid).order_by(desc(Notification.created_at)).limit(100))
        .scalars()
        .all()
    )
    return [
        {
            "id": n.id,
            "kind": n.kind,
            "title": n.title,
            "body": n.body,
            "data": n.data,
            "readAt": n.read_at.isoformat() if n.read_at else None,
            "createdAt": n.created_at.isoformat() if n.created_at else None,
        }
        for n in rows
    ]


@router.patch("/notifications/{notif_id}/read")
def mark_notification_read(notif_id: str, user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    row = db.get(Notification, notif_id)
    if row is None:
        raise HTTPException(status_code=404, detail="not_found")
    if row.uid != user.uid:
        raise HTTPException(status_code=403, detail="forbidden")
    row.read_at = _utcnow()
    db.commit()
    return {"ok": True, "readAt": row.read_at.isoformat()}


@router.get("/read-later")
def get_read_later(user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    row = db.get(ReadLater, user.uid)
    return row.data if row else {"items": []}


@router.put("/read-later")
def put_read_later(body: dict[str, Any], user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    row = db.get(ReadLater, user.uid)
    if row is None:
        db.add(ReadLater(user_uid=user.uid, data=body))
    else:
        row.data = body
        row.updated_at = _utcnow()
    db.commit()
    return {"ok": True, "data": body}


# ---- Reviews ----

class ReviewBody(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=1000)


class ReviewStatusBody(BaseModel):
    status: Literal["visible", "hidden"]


@router.get("/titles/{title_id}/reviews")
def list_title_reviews(title_id: str, user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Review).where(Review.title_id == title_id)).scalars().all()
    out = []
    for r in rows:
        if r.status == "visible" or r.user_uid == user.uid or user.role == "admin":
            out.append(
                {
                    "titleId": r.title_id,
                    "uid": r.user_uid,
                    "rating": r.rating,
                    "comment": r.comment,
                    "status": r.status,
                    "helpfulCount": r.helpful_count,
                    "reportCount": r.report_count,
                    "updatedAt": r.updated_at.isoformat() if r.updated_at else None,
                }
            )
    return out


@router.get("/reviews/mine")
def list_my_reviews(user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Review).where(Review.user_uid == user.uid)).scalars().all()
    return [
        {
            "titleId": r.title_id,
            "rating": r.rating,
            "comment": r.comment,
            "status": r.status,
            "helpfulCount": r.helpful_count,
            "updatedAt": r.updated_at.isoformat() if r.updated_at else None,
        }
        for r in rows
    ]


@router.put("/titles/{title_id}/reviews/me")
def upsert_review(title_id: str, body: ReviewBody, user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    row = db.get(Review, (title_id, user.uid))
    if row is None:
        row = Review(title_id=title_id, user_uid=user.uid, rating=body.rating, comment=body.comment, status="visible")
        db.add(row)
    else:
        row.rating = body.rating
        row.comment = body.comment
        row.updated_at = _utcnow()
    db.commit()
    return {"ok": True, "titleId": title_id, "rating": row.rating, "comment": row.comment, "status": row.status}


@router.delete("/titles/{title_id}/reviews/me")
def delete_my_review(title_id: str, user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    row = db.get(Review, (title_id, user.uid))
    if row is not None:
        db.delete(row)
        db.commit()
    return {"ok": True}


@router.patch("/titles/{title_id}/reviews/{review_uid}/status")
def moderate_review(
    title_id: str,
    review_uid: str,
    body: ReviewStatusBody,
    _: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    row = db.get(Review, (title_id, review_uid))
    if row is None:
        raise HTTPException(status_code=404, detail="review_not_found")
    row.status = body.status
    db.commit()
    return {"ok": True, "status": row.status}


@router.post("/titles/{title_id}/reviews/{review_uid}/vote")
def toggle_review_vote(title_id: str, review_uid: str, user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    if review_uid == user.uid:
        raise HTTPException(status_code=403, detail="cannot_vote_own_review")
    review = db.get(Review, (title_id, review_uid))
    if review is None:
        raise HTTPException(status_code=404, detail="review_not_found")
    existing = db.get(ReviewVote, (title_id, review_uid, user.uid))
    if existing:
        db.delete(existing)
        review.helpful_count = max(0, review.helpful_count - 1)
    else:
        db.add(ReviewVote(title_id=title_id, review_uid=review_uid, voter_uid=user.uid))
        review.helpful_count += 1
    db.commit()
    return {"ok": True, "helpfulCount": review.helpful_count}


@router.post("/titles/{title_id}/reviews/{review_uid}/report")
def report_review(
    title_id: str,
    review_uid: str,
    body: dict[str, Any],
    user: CurrentUser = Depends(require_user),
    db: Session = Depends(get_db),
):
    review = db.get(Review, (title_id, review_uid))
    if review is None:
        raise HTTPException(status_code=404, detail="review_not_found")
    if db.get(ReviewReport, (title_id, review_uid, user.uid)) is None:
        db.add(ReviewReport(title_id=title_id, review_uid=review_uid, reporter_uid=user.uid, reason=str(body.get("reason", ""))[:500]))
        review.report_count += 1
        db.commit()
    return {"ok": True}


# ---- Book Requests (anonymous requester/voters to students) ----

class BookRequestCreate(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    author: str = Field(default="", max_length=80)
    topic: str = Field(default="", max_length=60)
    roadmapStageRef: str = Field(default="", max_length=80)


class BookRequestStatusBody(BaseModel):
    status: Literal["open", "ordered", "stocked", "declined"]
    adminNote: str = Field(default="", max_length=500)


def _public_request(r: BookRequest, my_uid: str, voted_ids: set[str]) -> dict:
    return {
        "id": r.id,
        "title": r.title,
        "author": r.author,
        "topic": r.topic,
        "roadmapStageRef": r.roadmap_stage_ref,
        "status": r.status,
        "voteCount": r.vote_count,
        "adminNote": r.admin_note,
        "votedByMe": r.id in voted_ids,
        "createdAt": r.created_at.isoformat() if r.created_at else None,
    }


@router.get("/book-requests")
def list_book_requests(user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    rows = db.execute(select(BookRequest).order_by(desc(BookRequest.vote_count))).scalars().all()
    voted = set(
        db.execute(select(BookRequestVoter.request_id).where(BookRequestVoter.user_uid == user.uid)).scalars().all()
    )
    return [_public_request(r, user.uid, voted) for r in rows]


@router.post("/book-requests", status_code=201)
def create_book_request(body: BookRequestCreate, user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    norm = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", body.title.lower())).strip()
    existing = db.execute(_for_update(select(BookRequest).where(BookRequest.norm_title == norm), db)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="duplicate_request")
    rid = _slug(body.title)
    if db.get(BookRequest, rid) is not None:
        rid = f"{rid}-{uuid.uuid4().hex[:6]}"
    row = BookRequest(
        id=rid,
        title=body.title.strip(),
        norm_title=norm,
        author=body.author.strip(),
        topic=body.topic.strip(),
        roadmap_stage_ref=body.roadmapStageRef.strip(),
        status="open",
        vote_count=1,
        owner_uid=user.uid,
    )
    db.add(row)
    db.add(BookRequestVoter(request_id=rid, user_uid=user.uid))
    db.commit()
    return _public_request(row, user.uid, {rid})


@router.post("/book-requests/{request_id}/vote")
def vote_book_request(request_id: str, user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    row = db.execute(_for_update(select(BookRequest).where(BookRequest.id == request_id), db)).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="request_not_found")
    if row.status != "open":
        raise HTTPException(status_code=409, detail="request_closed")
    if db.get(BookRequestVoter, (request_id, user.uid)) is not None:
        raise HTTPException(status_code=409, detail="already_voted")
    db.add(BookRequestVoter(request_id=request_id, user_uid=user.uid))
    row.vote_count += 1
    db.commit()
    return _public_request(row, user.uid, {request_id})


@router.patch("/book-requests/{request_id}/status")
def update_book_request_status(
    request_id: str,
    body: BookRequestStatusBody,
    _: CurrentUser = Depends(require_admin),
    db: Session = Depends(get_db),
):
    row = db.get(BookRequest, request_id)
    if row is None:
        raise HTTPException(status_code=404, detail="request_not_found")
    row.status = body.status
    row.admin_note = body.adminNote
    db.commit()
    return {"ok": True, "id": row.id, "status": row.status, "adminNote": row.admin_note}


# ---- Stats, Leaderboard, Feedback, Audit ----

@router.get("/stats/me")
def get_my_stats(user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    row = db.get(UserStats, user.uid)
    return row.data if row else {"xp": 0, "level": 1, "streak": 0, "badges": []}


@router.get("/leaderboards/{period}")
def get_leaderboard(period: str, _: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    row = db.get(Leaderboard, period)
    return row.data if row else {"period": period, "entries": []}


@router.post("/feedback", status_code=201)
def submit_feedback(body: dict[str, Any], user: CurrentUser = Depends(require_user), db: Session = Depends(get_db)):
    reason = str(body.get("reason", ""))[:500]
    row = Feedback(id=str(uuid.uuid4()), uid=user.uid, reason=reason, data=body)
    db.add(row)
    db.commit()
    return {"ok": True, "id": row.id}


@router.get("/admin/feedback")
def list_feedback(_: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.execute(select(Feedback).order_by(desc(Feedback.created_at)).limit(200)).scalars().all()
    return [{"id": f.id, "uid": f.uid, "reason": f.reason, "createdAt": f.created_at.isoformat()} for f in rows]


@router.get("/admin/audit-log")
def list_audit_log(_: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.execute(select(AuditLog).order_by(desc(AuditLog.at)).limit(200)).scalars().all()
    return [
        {"id": a.id, "actorUid": a.actor_uid, "action": a.action, "target": a.target, "summary": a.summary, "at": a.at.isoformat()}
        for a in rows
    ]


# ---- Shelf Operations (admin-only) ----

@router.get("/shelf/reshelve-tasks")
def list_reshelve_tasks(_: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.execute(select(ReshelveTask).order_by(ReshelveTask.created_at)).scalars().all()
    return [{"id": r.id, "copyId": r.copy_id, "status": r.status, **(r.data or {})} for r in rows]


@router.post("/shelf/reshelve-tasks", status_code=201)
def create_reshelve_task(body: dict[str, Any], _: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    tid = str(body.get("id") or f"rt-{uuid.uuid4().hex[:10]}")
    row = ReshelveTask(id=tid, copy_id=str(body.get("copyId", "")), status="pending", data=body)
    db.add(row)
    db.commit()
    return {"id": row.id, "copyId": row.copy_id, "status": row.status, **body}


@router.patch("/shelf/reshelve-tasks/{task_id}")
def update_reshelve_task(task_id: str, body: dict[str, Any], admin: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.get(ReshelveTask, task_id)
    if row is None:
        raise HTTPException(status_code=404, detail="task_not_found")
    if "status" in body:
        row.status = str(body["status"])
    if row.status == "done":
        row.done_at = _utcnow()
        row.done_by = admin.uid
    row.data = {**(row.data or {}), **body}
    db.commit()
    return {"id": row.id, "copyId": row.copy_id, "status": row.status, **(row.data or {})}


@router.post("/shelf/location-events", status_code=201)
def create_location_event(body: dict[str, Any], admin: CurrentUser = Depends(require_admin), db: Session = Depends(get_db)):
    reason = str(body.get("reason", "move"))
    if reason not in ("seed", "reshelve", "add", "move", "audit"):
        raise HTTPException(status_code=400, detail="invalid_reason")
    eid = str(uuid.uuid4())
    row = LocationEvent(
        id=eid,
        copy_id=str(body.get("copyId", "")),
        title_id=body.get("titleId"),
        actor_uid=admin.uid,
        reason=reason,
        to_slot=body.get("to") or {},
        data=body,
    )
    db.add(row)
    db.commit()
    return {"id": eid, "ok": True}


# ---- Scoped CMS CRUD (draft-only for editors & club_owners) ----

def _check_cms_read(collection: str, user: CurrentUser, doc: dict | None = None) -> None:
    if collection not in CMS_COLLECTIONS:
        raise HTTPException(status_code=404, detail="unknown_collection")
    if user.role in ("admin", "editor"):
        return
    if user.role == "club_owner":
        if collection == "clubs":
            if doc is not None and doc.get("id") != user.club_id:
                raise HTTPException(status_code=403, detail="forbidden")
            return
        if collection == "posts":
            if doc is not None and doc.get("clubId") != user.club_id:
                raise HTTPException(status_code=403, detail="forbidden")
            return
    raise HTTPException(status_code=403, detail="role_required")


@router.get("/cms/{collection}")
def cms_list(collection: str, user: CurrentUser = Depends(require_content_team), store=Depends(get_store)):
    _check_cms_read(collection, user)
    where = [("clubId", "==", user.club_id)] if (user.role == "club_owner" and collection == "posts") else ()
    docs = store.list(collection, where=where)
    if user.role == "club_owner" and collection == "clubs":
        docs = [d for d in docs if d.get("id") == user.club_id]
    return docs


@router.post("/cms/{collection}", status_code=201)
def cms_create(collection: str, body: dict[str, Any], user: CurrentUser = Depends(require_content_team), store=Depends(get_store)):
    _check_cms_read(collection, user)
    if body.get("status", "draft") != "draft":
        raise HTTPException(status_code=403, detail="draft_only")
    if user.role == "club_owner":
        if collection != "posts" or body.get("clubId") != user.club_id:
            raise HTTPException(status_code=403, detail="club_scope_required")
    doc_id = str(body.get("id") or _slug(str(body.get("title") or body.get("name") or uuid.uuid4().hex[:8])))
    payload = {**body, "id": doc_id, "status": "draft", "version": 0, "updatedAt": _utcnow().isoformat()}
    store.set(collection, doc_id, payload)
    return payload


@router.put("/cms/{collection}/{doc_id}")
def cms_update(
    collection: str,
    doc_id: str,
    body: dict[str, Any],
    user: CurrentUser = Depends(require_content_team),
    store=Depends(get_store),
):
    existing = store.get(collection, doc_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="not_found")
    _check_cms_read(collection, user, existing)
    if body.get("status", existing.get("status")) != existing.get("status"):
        raise HTTPException(status_code=403, detail="status_change_forbidden")
    if body.get("version", existing.get("version", 0)) != existing.get("version", 0):
        raise HTTPException(status_code=403, detail="version_change_forbidden")
    if user.role == "club_owner" and collection == "clubs":
        allowed = {"tagline", "description", "logoUrl", "links", "contactEmail", "updatedAt", "updatedBy"}
        body = {k: v for k, v in body.items() if k in allowed}
    merged = {**existing, **body, "id": doc_id, "status": existing.get("status"), "version": existing.get("version", 0), "updatedAt": _utcnow().isoformat()}
    store.set(collection, doc_id, merged)
    return merged


@router.delete("/cms/{collection}/{doc_id}")
def cms_delete(collection: str, doc_id: str, user: CurrentUser = Depends(require_content_team), store=Depends(get_store)):
    existing = store.get(collection, doc_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="not_found")
    _check_cms_read(collection, user, existing)
    if existing.get("status") not in ("draft", "needs_review"):
        raise HTTPException(status_code=403, detail="cannot_delete_published")
    if user.role == "club_owner" and collection == "clubs":
        raise HTTPException(status_code=403, detail="admin_required")
    store.delete(collection, doc_id)
    return {"ok": True}
