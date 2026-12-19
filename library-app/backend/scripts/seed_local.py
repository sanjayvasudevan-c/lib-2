"""Idempotent local database seed loader.

Usage (from library-app/backend):
    python scripts/seed_local.py

Seeds:
  - Sample accounts (one per role: student, admin, editor, club_owner)
  - Shelf config from seed/shelf-config.json
  - Topics, CMS fixtures, and seed/content/* into `documents`
  - Catalog titles, physical copies, and availability from ../data/books.json (or Excel register)
  - Demo loans in every state (active, overdue, return_pending, returned) + requests, notifications, reviews
  - Initial catalog/hub/reels/roadmaps packs under PACKS_DIR
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
APP_DIR = BACKEND_DIR.parent
REPO_DIR = APP_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.auth_security import hash_password
from app.db.base import get_engine, get_session_factory
from app.db.models import (
    ActiveRequest,
    Availability,
    Book,
    BookCustody,
    BookRequest,
    BookRequestVoter,
    BorrowLock,
    Loan,
    Notification,
    Review,
    Shelf,
    Title,
    User,
    UserStats,
)
from app.db.sql_store import SqlStore
from app.packs.disk_storage import DiskPackStorage

SAMPLE_PASSWORD = os.environ.get("SEED_PASSWORD", "DemoPass123!")


def _sample_users(domain: str) -> list[dict]:
    return [
        {"uid": "demo-student", "email": f"student@{domain}", "role": "student", "club_id": None, "name": "Priya Student", "department": "CSE"},
        {"uid": "demo-admin", "email": f"admin@{domain}", "role": "admin", "club_id": None, "name": "Arun Admin", "department": "Library"},
        {"uid": "demo-editor", "email": f"editor@{domain}", "role": "editor", "club_id": None, "name": "Meera Editor", "department": "ECE"},
        {"uid": "demo-club-owner", "email": f"clubowner@{domain}", "role": "club_owner", "club_id": "coding-club", "name": "Karthik Club Lead", "department": "CSE"},
    ]


def seed_users(session, domain: str) -> int:
    count = 0
    for u in _sample_users(domain):
        existing = session.get(User, u["uid"])
        if existing is None:
            session.add(
                User(
                    uid=u["uid"],
                    email=u["email"].lower(),
                    password_hash=hash_password(SAMPLE_PASSWORD),
                    role=u["role"],
                    club_id=u["club_id"],
                    email_verified=True,
                    name=u["name"],
                    department=u["department"],
                )
            )
            count += 1
        else:
            existing.role = u["role"]
            existing.club_id = u["club_id"]
            existing.email_verified = True
    return count


def seed_shelves_and_config(session, store: SqlStore) -> int:
    shelf_path = APP_DIR / "seed" / "shelf-config.json"
    if not shelf_path.exists():
        return 0
    cfg = json.loads(shelf_path.read_text("utf-8"))
    store.set("config", "shelves", cfg)
    store.set("config", "rules", {"maxRenewals": 1, "renewalDays": 14, "loanDays": 14, "maxActiveLoans": 5})
    store.set("config", "ambient", {"loops": []})
    shelves = cfg.get("shelves", [])
    n = 0
    for s in shelves:
        sid = str(s.get("id") or s.get("shelfId") or "")
        if not sid:
            continue
        row = session.get(Shelf, sid)
        if row is None:
            session.add(Shelf(id=sid, data=s))
            n += 1
        else:
            row.data = s
    return n


def seed_catalog(session, limit: int = 500) -> tuple[int, int]:
    """Load catalog from data/books.json into titles, books, and availability."""
    books_json = REPO_DIR / "data" / "books.json"
    if not books_json.exists():
        return 0, 0
    raw = json.loads(books_json.read_text("utf-8"))
    items = raw if isinstance(raw, list) else raw.get("books", [])
    if limit:
        items = items[:limit]

    titles_seen: dict[str, dict] = {}
    avail_map: dict[str, dict] = {}
    book_count = 0

    for idx, b in enumerate(items, start=1):
        copy_id = str(b.get("id") or b.get("copyId") or f"COPY-{idx:05d}")
        title_id = str(b.get("titleId") or b.get("title_id") or f"T-{idx:05d}")
        title_name = str(b.get("title") or "Untitled")
        authors = str(b.get("author") or b.get("authors") or "")
        dept = str(b.get("department") or b.get("category") or "General")
        shelf_id = str(b.get("shelfId") or b.get("rack") or "A1")
        acc_no = str(b.get("accNo") or b.get("isbn") or copy_id)
        status = str(b.get("status") or "available")
        rtype = str(b.get("resourceType") or "issuable")

        if title_id not in titles_seen:
            titles_seen[title_id] = {
                "id": title_id,
                "title": title_name,
                "authors": authors,
                "department": dept,
                "call_no": str(b.get("callNo") or ""),
                "publisher": str(b.get("publisher") or ""),
                "edition": str(b.get("edition") or ""),
                "isbn": str(b.get("isbn") or ""),
                "category": str(b.get("category") or dept),
                "data": b,
            }
        existing_book = session.get(Book, copy_id)
        if existing_book is None:
            session.add(
                Book(
                    id=copy_id,
                    title_id=title_id,
                    acc_no=acc_no,
                    department=dept,
                    shelf_id=shelf_id,
                    bay=str(b.get("bay") or "1"),
                    row=str(b.get("row") or "1"),
                    status=status,
                    resource_type=rtype,
                    title=title_name,
                    author=authors,
                    data=b,
                )
            )
            book_count += 1

        av = avail_map.setdefault(title_id, {"titleId": title_id, "total": 0, "available": 0, "byDept": {}})
        av["total"] += 1
        if status == "available" and rtype != "reference":
            av["available"] += 1
        d = av["byDept"].setdefault(dept, {"total": 0, "available": 0})
        d["total"] += 1
        if status == "available" and rtype != "reference":
            d["available"] += 1

    title_count = 0
    for tid, tdata in titles_seen.items():
        if session.get(Title, tid) is None:
            session.add(Title(**tdata))
            title_count += 1
    for tid, av in avail_map.items():
        row = session.get(Availability, tid)
        if row is None:
            session.add(Availability(id=tid, data=av))
        else:
            row.data = av
    return title_count, book_count


def seed_documents(store: SqlStore) -> int:
    """Load sample CMS clubs, posts, reels, roadmaps, weekly issues, and topics."""
    now = datetime.now(timezone.utc).isoformat()
    n = 0

    topics_dir = APP_DIR / "seed" / "topics"
    if topics_dir.exists():
        for p in sorted(topics_dir.glob("*.json")):
            data = json.loads(p.read_text("utf-8"))
            items = data if isinstance(data, list) else data.get("topics", [])
            for item in items[:100]:
                tid = str(item.get("id") or item.get("slug") or "")
                if tid and store.get("topics", tid) is None:
                    store.set("topics", tid, {**item, "status": item.get("status", "published"), "version": 1, "updatedAt": now})
                    n += 1

    # Seed sample club matching demo-club-owner
    if store.get("clubs", "coding-club") is None:
        store.set(
            "clubs",
            "coding-club",
            {
                "id": "coding-club",
                "name": "CIT Coding Club",
                "tagline": "Build, ship, and learn together.",
                "description": "Weekly problem-solving, open source sprints, and engineering talks.",
                "status": "published",
                "version": 1,
                "updatedAt": now,
                "publishedAt": now,
            },
        )
        n += 1

    if store.get("posts", "welcome-article") is None:
        store.set(
            "posts",
            "welcome-article",
            {
                "id": "welcome-article",
                "clubId": "coding-club",
                "kind": "article",
                "title": "Welcome to Library Navigator",
                "summary": "How to locate books, scan QR labels, and explore study roadmaps.",
                "body": "Library Navigator runs locally with FastAPI and PostgreSQL.",
                "status": "published",
                "version": 1,
                "updatedAt": now,
                "publishedAt": now,
            },
        )
        n += 1

    if store.get("weeklyIssues", "2026-W51") is None:
        store.set(
            "weeklyIssues",
            "2026-W51",
            {
                "id": "2026-W51",
                "title": "Tech Weekly — Issue 51",
                "items": [],
                "status": "published",
                "version": 1,
                "updatedAt": now,
                "publishedAt": now,
            },
        )
        n += 1

    if store.get("roadmaps", "devops-basics") is None:
        store.set(
            "roadmaps",
            "devops-basics",
            {
                "id": "devops-basics",
                "title": "DevOps Foundations",
                "level": "Beginner",
                "weeks": 6,
                "sample": True,
                "stages": [
                    {"id": "s1", "title": "Linux & Shell", "titleIds": []},
                    {"id": "s2", "title": "Containers & CI", "titleIds": []},
                ],
                "status": "published",
                "version": 1,
                "updatedAt": now,
                "publishedAt": now,
            },
        )
        n += 1

    if store.get("reels", "reel-demo-1") is None:
        store.set(
            "reels",
            "reel-demo-1",
            {
                "id": "reel-demo-1",
                "type": "concept",
                "title": "Why Indexing Speeds Up Queries",
                "body": "A B-tree index turns O(n) scans into O(log n) lookups.",
                "status": "published",
                "version": 1,
                "updatedAt": now,
                "publishedAt": now,
            },
        )
        n += 1

    return n


def seed_demo_lending(session) -> None:
    now = datetime.now(timezone.utc)
    demo_books = session.query(Book).limit(6).all()
    if len(demo_books) < 4:
        return

    loans = [
        ("loan-active-1", demo_books[0], "active", now + timedelta(days=10), None, 0),
        ("loan-overdue-1", demo_books[1], "active", now - timedelta(days=3), None, 0),
        ("loan-return-pending-1", demo_books[2], "return_pending", now + timedelta(days=5), None, 0),
        ("loan-returned-1", demo_books[3], "returned", now - timedelta(days=5), now - timedelta(days=6), 1),
    ]
    for lid, book, status, due, returned, renewals in loans:
        if session.get(Loan, lid) is None:
            session.add(
                Loan(
                    id=lid,
                    student_uid="demo-student",
                    book_id=book.id,
                    title_id=book.title_id,
                    status=status,
                    issued_at=now - timedelta(days=4),
                    due_at=due,
                    returned_at=returned,
                    renewals=renewals,
                    data={"bookTitle": book.title, "bookId": book.id, "titleId": book.title_id, "dueAt": due.isoformat()},
                )
            )
            if status in ("active", "return_pending"):
                book.status = "borrowed" if status == "active" else "return_pending"
                if session.get(BookCustody, book.id) is None:
                    session.add(BookCustody(book_id=book.id, uid="demo-student", loan_id=lid))

    if len(demo_books) >= 5 and session.get(ActiveRequest, "req-demo-1") is None:
        b = demo_books[4]
        session.add(
            ActiveRequest(
                id="req-demo-1",
                student_uid="demo-student",
                book_id=b.id,
                type="borrow",
                status="pending",
                data={"bookTitle": b.title, "bookId": b.id},
            )
        )
        if session.get(BorrowLock, b.id) is None:
            session.add(BorrowLock(book_id=b.id, student_uid="demo-student", request_id="req-demo-1"))

    if session.get(Notification, "notif-demo-1") is None:
        session.add(
            Notification(
                id="notif-demo-1",
                uid="demo-student",
                kind="due_soon",
                title="Book due soon",
                body=f"'{demo_books[0].title}' is due in 10 days.",
                data={"loanId": "loan-active-1"},
            )
        )

    if session.get(BookRequest, "designing-data-intensive-apps") is None:
        session.add(
            BookRequest(
                id="designing-data-intensive-apps",
                title="Designing Data-Intensive Applications",
                norm_title="designing data intensive applications",
                author="Martin Kleppmann",
                topic="databases",
                status="open",
                vote_count=1,
                owner_uid="demo-student",
            )
        )
        session.add(BookRequestVoter(request_id="designing-data-intensive-apps", user_uid="demo-student"))

    if session.get(Review, (demo_books[0].title_id, "demo-student")) is None:
        session.add(
            Review(
                title_id=demo_books[0].title_id,
                user_uid="demo-student",
                rating=5,
                comment="Great reference for semester exams.",
                status="visible",
            )
        )

    if session.get(UserStats, "demo-student") is None:
        session.add(
            UserStats(
                user_uid="demo-student",
                data={"xp": 120, "level": 2, "streak": 3, "badges": ["first_borrow"]},
            )
        )


def seed_packs(session, store: SqlStore) -> None:
    storage = DiskPackStorage()
    titles = [{"id": t.id, "title": t.title, "authors": t.authors, "department": t.department, "callNo": t.call_no} for t in session.query(Title).limit(500).all()]
    storage.put_pack("catalog.json", json.dumps(titles).encode("utf-8"), content_type="application/json")
    hub = {"clubs": store.list("clubs"), "posts": store.list("posts")}
    storage.put_pack("hub.json", json.dumps(hub).encode("utf-8"), content_type="application/json")
    storage.put_pack("reels.json", json.dumps(store.list("reels")).encode("utf-8"), content_type="application/json")
    storage.put_pack("roadmaps.json", json.dumps(store.list("roadmaps")).encode("utf-8"), content_type="application/json")
    storage.put_pack("weekly.json", json.dumps(store.list("weeklyIssues")).encode("utf-8"), content_type="application/json")


def main() -> None:
    domain = os.environ.get("COLLEGE_DOMAIN", "cit.edu.in").strip().lower() or "cit.edu.in"
    sf = get_session_factory()
    store = SqlStore(sf)

    with sf() as session:
        with session.begin():
            u_n = seed_users(session, domain)
            s_n = seed_shelves_and_config(session, store)
            t_n, b_n = seed_catalog(session)
            seed_demo_lending(session)
    d_n = seed_documents(store)
    with sf() as session:
        seed_packs(session, store)
    print(f"Seed complete (domain={domain}): +{u_n} users, +{s_n} shelves, +{t_n} titles, +{b_n} books, +{d_n} docs.")
    print(f"Demo accounts password: {SAMPLE_PASSWORD}")
    for u in _sample_users(domain):
        print(f"  - {u['role']:10s} : {u['email']}")


if __name__ == "__main__":
    main()
