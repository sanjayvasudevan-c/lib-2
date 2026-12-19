from __future__ import annotations

from datetime import datetime

from app.ops.core import (OpsRules, RenewError, due_reminders, format_due, ist_today, loan_due, overdue_alerts,
                          plan_renewal)
from app.ops.notify import Notifier


def load_rules(store) -> OpsRules:
    return OpsRules.from_doc(store.get("config", "rules"))


def renew_loan(store, notifier: Notifier, uid: str, loan_id: str, now: datetime) -> dict:
    """Renew once, inside one store transaction (two simultaneous renewals: one wins). Raises RenewError."""
    today = ist_today(now)

    def body(tx) -> tuple[dict, dict]:
        loan = tx.get("loans", loan_id)
        if loan is None:
            raise RenewError("not_found")
        rules = OpsRules.from_doc(tx.get("config", "rules"))
        book_id = loan.get("bookId")
        pending = [
            r for r in tx.list("activeRequests", where=[("bookId", "==", book_id), ("status", "==", "pending")])
            if r.get("type") == "borrow" and r.get("studentUid") != uid
        ]
        book = (tx.get("books", book_id) if book_id else None) or {}
        dept, tid = book.get("availDept"), book.get("titleId")
        av = (tx.get("availability", dept) if dept and tid else None) or {}
        old_due = loan_due(loan)
        patch = {**plan_renewal(loan, uid, today, rules, bool(pending)), "updatedAt": now.isoformat()}
        tx.set("loans", loan_id, patch, merge=True)
        if book_id:
            tx.set("books", book_id, {"unavailableUntil": patch["dueDate"]}, merge=True)
        if loan.get("requestId"):
            tx.set("activeRequests", loan["requestId"], {"dueDate": patch["dueDate"]}, merge=True)
        if old_due and (av.get("backOn") or {}).get(tid) == old_due.isoformat():
            tx.set("availability", dept, {"backOn": {**av["backOn"], tid: patch["dueAt"]}}, merge=True)
        tx.set("auditLog", f"renew-{loan_id}-{patch['renewals']}", {
            "actorUid": uid, "action": "loan.renew", "target": loan_id, "at": now.isoformat(),
            "before": {"dueAt": old_due.isoformat() if old_due else None}, "after": {"dueAt": patch["dueAt"]},
        })
        return loan, patch

    loan, patch = store.transaction(body)
    notifier.send(uid, "renewed", "Loan renewed", f"\"{loan.get('bookTitle', 'Your book')}\" is now due {patch['dueDate']}.", loan_id, False)
    return {"dueAt": patch["dueAt"], "dueDate": patch["dueDate"], "renewals": patch["renewals"]}


def publish_due_step(cms) -> dict:
    """Scheduled CMS publishing, shared by the morning and nightly jobs. Never raises: reminders and stats must still run."""
    if cms is None:
        return {"skipped": "storage_not_configured"}
    try:
        done = cms.publish_due(actor="scheduler")
    except Exception as exc:  # noqa: BLE001 - a publishing fault must not block the rest of the job
        return {"error": type(exc).__name__}
    return {"published": [o.id for o in done if o.ok], "failed": [o.id for o in done if not o.ok]}


def run_morning(store, notifier: Notifier, now: datetime) -> dict:
    """Due reminders and overdue alerts. Each loan is flagged after its notice, so a rerun sends nothing new."""
    rules, today = load_rules(store), ist_today(now)
    loans = store.list("loans", where=[("status", "==", "active")])
    sent_due = sent_over = 0
    for loan in due_reminders(loans, today, rules):
        uid = loan.get("studentUid")
        if not uid:
            continue
        due = loan_due(loan)
        notifier.send(uid, "due_soon", "Book due soon", f"\"{loan.get('bookTitle', 'Your book')}\" is due {format_due(due)}.", loan["loanId"], True)
        store.set("loans", loan["loanId"], {"reminderSentAt": now.isoformat()}, merge=True)
        sent_due += 1
    for loan, email in overdue_alerts(loans, today, rules):
        uid = loan.get("studentUid")
        if not uid:
            continue
        days = (today - loan_due(loan)).days
        notifier.send(uid, "overdue", "Book overdue", f"\"{loan.get('bookTitle', 'Your book')}\" is {days} day(s) overdue. Please return it.", loan["loanId"], email)
        store.set("loans", loan["loanId"], {"overdueNotifiedAt": now.isoformat(),
                                            "overdueNotifyCount": int(loan.get("overdueNotifyCount", 0)) + 1}, merge=True)
        sent_over += 1
    return {"dueSoon": sent_due, "overdue": sent_over}


def run_nightly_stats(store, now: datetime) -> dict:
    """Writes userStats/{uid} for every student with loans, and the monthly leaderboard of opted-in students."""
    from collections import defaultdict

    from app.ops.stats import compute_stats, leaderboard

    today = ist_today(now)
    by_uid: dict[str, list[dict]] = defaultdict(list)
    for loan in store.list("loans"):
        if loan.get("studentUid"):
            by_uid[loan["studentUid"]].append(loan)
    board = []
    for uid, loans in by_uid.items():
        stats = compute_stats(loans, today)
        store.set("userStats", uid, {**stats, "updatedAt": now.isoformat()})
        prefs = store.get(f"users/{uid}/private", "prefs") or {}
        if prefs.get("leaderboardOptIn") is True and stats["monthReturned"] > 0:
            user = store.get("users", uid) or {}
            board.append({"name": user.get("name") or "Reader", "dept": user.get("department") or "",
                          "count": stats["monthReturned"], "xp": stats["xp"]})
    period = f"month-{today.strftime('%Y-%m')}"
    store.set("leaderboards", period, {"entries": leaderboard(board), "updatedAt": now.isoformat()})
    return {"students": len(by_uid), "leaderboardEntries": len(board)}
