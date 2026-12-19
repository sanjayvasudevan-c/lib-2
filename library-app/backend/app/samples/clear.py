"""Remove everything tagged as sample (and what was derived from it), restoring the copies the sample loans held."""
from __future__ import annotations

from app.samples.loans import STUDENTS


def _plain(doc: dict) -> dict:
    return {k: v for k, v in doc.items() if k != "id"}


def clear_samples(store, cms=None, actor: str = "samples") -> dict:
    out = {"loans": 0, "requests": 0, "locks": 0, "notifications": 0, "stats": 0, "restoredBooks": 0, "content": 0}
    loans = store.list("loans", where=[("isSample", "==", True)])
    loan_ids = {l["id"] for l in loans}
    uids = sorted({s["uid"] for s in STUDENTS} | {l["studentUid"] for l in loans if l.get("studentUid")})
    avail: dict[str, dict] = {}
    for loan in loans:
        book = store.get("books", loan["bookId"])
        if loan["status"] != "returned" and book and book.get("status") != "on_shelf":
            book = {k: v for k, v in book.items() if k != "unavailableUntil"}
            book["status"] = "on_shelf"
            store.set("books", loan["bookId"], book)
            dept, tid = book.get("availDept"), book.get("titleId")
            if dept and tid:
                doc = avail.setdefault(dept, store.get("availability", dept) or {"counts": {}, "backOn": {}})
                doc.setdefault("counts", {})[tid] = doc["counts"].get(tid, 0) + 1
                doc.get("backOn", {}).pop(tid, None)
            out["restoredBooks"] += 1
        cust = store.get("bookCustody", loan["bookId"])
        if cust and cust.get("isSample"):
            store.set("bookCustody", loan["bookId"], {"uid": None, "currentOwner": None, "history": []})
    for dept, doc in avail.items():
        store.set("availability", dept, doc)
    for loan in loans:
        store.delete("loans", loan["id"])
        out["loans"] += 1
    for r in store.list("activeRequests", where=[("isSample", "==", True)]):
        store.delete("activeRequests", r["id"])
        out["requests"] += 1
    for lock in store.list("borrowLocks", where=[("isSample", "==", True)]):
        store.delete("borrowLocks", lock["id"])
        out["locks"] += 1
    for col, field_, ids in (("notifications", "loanId", loan_ids),):
        for n in store.list(col, where=[("uid", "in", uids)]):
            if n.get(field_) in ids:
                store.delete(col, n["id"])
                out["notifications"] += 1
    for uid in uids:
        if store.get("userStats", uid) is not None and loans:
            store.delete("userStats", uid)
            out["stats"] += 1
    if cms is not None:
        out["content"] = cms.remove_samples(actor)["archived"]
    return out
