"""Demo loans in every state for the two sample students, written in the shapes the lending flow itself writes.

Everything carries SAMPLE so `clear_samples` can take it away again. One copy per title, so each loan moves one availability count.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from app.ops.core import format_due
from app.samples.content import SeedError

SAMPLE = {"isSample": True, "sampleSet": "console"}
STUDENTS = (
    {"uid": "uid-stu-9921", "studentId": "STU-9921", "name": "Raghu"},
    {"uid": "uid-stu-9922", "studentId": "STU-9922", "name": "Ananya Sharma"},
)
STATES = ("pending", "active", "return_pending", "returned", "overdue", "renewed")
# (student index, state, due offset in days from today, renewals)
MATRIX = (
    (0, "active", 1, 0),       # due tomorrow: the morning job sends a due-soon notice
    (0, "overdue", -6, 0),     # the morning job sends an overdue notice
    (0, "renewed", 14, 1),     # already renewed once: a second renew is refused
    (0, "return_pending", 3, 0),
    (1, "pending", None, 0),
    (1, "returned", -10, 0),
    (1, "active", 9, 0),
)
PREFERRED_TITLES = ("T1326", "T1203", "T0934", "T4046", "T4134", "T3388", "T3568", "T1551")


def preferred_books(store) -> list[dict]:
    """First issuable on-shelf copy of each preferred title (a query per title, not a scan of the whole collection)."""
    out = []
    for tid in PREFERRED_TITLES:
        copies = [b for b in store.list("books", where=[("titleId", "==", tid)])
                  if b.get("status") == "on_shelf" and b.get("resourceType", "issuable") == "issuable"]
        copies.sort(key=lambda b: (b.get("accNo") or 0, b["id"]))
        if copies:
            out.append({k: v for k, v in copies[0].items()})
    return out


def plan_sample_loans(books: list[dict], today: date, students=STUDENTS) -> list[dict]:
    """Pure and deterministic. `books`: candidate copies, one per title. Raises SeedError if there are too few titles."""
    if len({b["titleId"] for b in books}) < len(MATRIX):
        raise SeedError(f"need {len(MATRIX)} titles with an on-shelf copy, found {len({b['titleId'] for b in books})}")
    plan = []
    for n, ((si, state, off, renewals), book) in enumerate(zip(MATRIX, books), start=1):
        s = students[si]
        due = today + timedelta(days=off) if off is not None else None
        plan.append({"n": n, "state": state, "student": s, "book": book, "due": due, "renewals": renewals,
                     "loanId": f"SAMPLE-LOAN-{n}", "requestId": f"SAMPLE-REQ-{n}",
                     "issued": (due - timedelta(days=14 * (renewals + 1))) if due else today})
    return plan


def _loan_doc(p: dict) -> dict:
    b, s = p["book"], p["student"]
    status = {"overdue": "active", "renewed": "active"}.get(p["state"], p["state"])
    doc = {"loanId": p["loanId"], "requestId": p["requestId"], "bookId": b["id"], "bookTitle": b["title"],
           "bookAuthor": b.get("author", ""), "category": b.get("category", ""), "shelfId": b.get("shelfId", ""),
           "studentId": s["studentId"], "studentUid": s["uid"], "studentName": s["name"],
           "issueDate": p["issued"].isoformat(), "dueDate": format_due(p["due"]), "dueAt": p["due"].isoformat(),
           "status": status, "lateFeePerDay": "$1.00", "renewals": p["renewals"],
           "titleId": b.get("titleId"), "updatedAt": datetime.combine(p["issued"], time(0, 0), tzinfo=timezone.utc).isoformat(),
           **SAMPLE}
    if p["state"] == "returned":
        doc.update(returnedDate=(p["due"] + timedelta(days=-2)).isoformat(), returnApprovedBy="Sample librarian")
    return doc


def apply_sample_loans(store, plan: list[dict], now: datetime) -> dict:
    """Idempotent: a loan id that already exists is left alone (no second availability decrement)."""
    created = unchanged = 0
    avail: dict[str, dict] = {}
    ops: list[tuple] = []
    for p in plan:
        b, s = p["book"], p["student"]
        today = now.date().isoformat()
        if p["state"] == "pending":
            if store.get("activeRequests", p["requestId"]):
                unchanged += 1
                continue
            req = {"id": p["requestId"], "type": "borrow", "bookId": b["id"], "bookTitle": b["title"], "bookAuthor": b.get("author", ""),
                   "category": b.get("category", ""), "shelfId": b.get("shelfId", ""), "studentId": s["studentId"], "studentUid": s["uid"],
                   "studentName": s["name"], "requestDate": today, "status": "pending", **SAMPLE}
            ops += [("activeRequests", p["requestId"], req, False),
                    ("borrowLocks", b["id"], {"requestId": p["requestId"], "studentUid": s["uid"], "createdAt": today, **SAMPLE}, False)]
            created += 1
            continue
        if store.get("loans", p["loanId"]):
            unchanged += 1
            continue
        loan = _loan_doc(p)
        ops.append(("loans", p["loanId"], loan, False))
        entry = {"loanId": p["loanId"], "studentId": s["studentId"], "studentName": s["name"],
                 "borrowedDate": loan["issueDate"], "dueDate": loan["dueDate"]}
        held = p["state"] != "returned"
        if p["state"] == "returned":
            entry.update(returnedDate=loan["returnedDate"], returnApprovedBy="Sample librarian")
        owner = {"studentId": s["studentId"], "studentName": s["name"], "borrowedDate": loan["issueDate"],
                 "dueDate": loan["dueDate"], "loanId": p["loanId"]}
        ops.append(("bookCustody", b["id"], {"uid": s["uid"] if held else None, "currentOwner": owner if held else None,
                                             "history": [entry], **SAMPLE}, False))
        req = {"id": p["requestId"], "type": "borrow", "bookId": b["id"], "bookTitle": b["title"], "studentId": s["studentId"],
               "studentUid": s["uid"], "studentName": s["name"], "requestDate": loan["issueDate"], "status": "approved",
               "loanId": p["loanId"], "dueDate": loan["dueDate"], **SAMPLE}
        ops.append(("activeRequests", p["requestId"], req, False))
        if p["state"] == "return_pending":
            rid = f"SAMPLE-RET-{p['n']}"
            ops.append(("activeRequests", rid, {**req, "id": rid, "type": "return", "status": "pending", "requestDate": today}, False))
        if held:
            ops.append(("books", b["id"], {"status": p["state"] if p["state"] == "return_pending" else "borrowed",
                                           "unavailableUntil": loan["dueDate"]}, True))
            dept, tid = b.get("availDept"), b["titleId"]
            if dept:
                doc = avail.setdefault(dept, store.get("availability", dept) or {"counts": {}, "backOn": {}})
                doc.setdefault("counts", {})[tid] = max(0, doc["counts"].get(tid, 0) - 1)
                if doc["counts"][tid] == 0:
                    doc.setdefault("backOn", {})[tid] = loan["dueAt"]
        created += 1
    ops += [("availability", d, {"counts": v["counts"], "backOn": v.get("backOn", {})}, True) for d, v in avail.items()]
    store.commit(ops)
    return {"created": created, "unchanged": unchanged}


def ensure_sample_loans(store, now: datetime, students=STUDENTS, books: list[dict] | None = None) -> dict:
    """The loader step: skips everything when the sample loans already exist (their copies are no longer on the shelf)."""
    existing = {l["id"] for l in store.list("loans", where=[("isSample", "==", True)])}
    existing |= {r["id"] for r in store.list("activeRequests", where=[("isSample", "==", True)]) if r.get("status") == "pending" and r.get("type") == "borrow"}
    if len(existing) >= len(MATRIX):
        return {"created": 0, "unchanged": len(existing)}
    plan = plan_sample_loans(books if books is not None else preferred_books(store), now.date(), students)
    return apply_sample_loans(store, plan, now)
