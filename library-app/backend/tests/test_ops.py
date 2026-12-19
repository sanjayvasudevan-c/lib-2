from datetime import date, datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.cms.deps import get_store
from app.cms.store import MemoryStore
from app.ops.core import OpsRules, RenewError, due_reminders, loan_due, overdue_alerts, plan_renewal
from app.ops.deps import get_notifier, get_now
from app.ops.notify import StoreNotifier
from app.ops.service import renew_loan, run_morning
from main import create_app
from tests.conftest import SA, make_settings, fake_auth, JOB_SECRET

NOW = datetime(2026, 12, 12, 4, 0, tzinfo=timezone.utc)  # 09:30 IST on 12 Dec
TODAY = date(2026, 12, 12)
R = OpsRules()


def loan(**o):
    base = {"loanId": "L1", "studentUid": "u1", "status": "active", "bookId": "LIB1:ACC-1", "bookTitle": "C Book",
            "dueAt": "2026-12-20", "renewals": 0, "requestId": "REQ-1"}
    return {**base, **o}


def test_loan_due_reads_both_formats():
    assert loan_due({"dueAt": "2026-12-20"}) == date(2026, 12, 20)
    assert loan_due({"dueDate": "Dec 10, 2026"}) == date(2026, 12, 10)
    assert loan_due({}) is None


@pytest.mark.parametrize("over,code", [
    ({"studentUid": "other"}, "not_your_loan"), ({"status": "return_pending"}, "not_active"),
    ({"renewals": 1}, "already_renewed"), ({"dueAt": "2026-12-11"}, "overdue"), ({"dueAt": None, "dueDate": "x"}, "no_due_date"),
])
def test_renewal_refusals(over, code):
    with pytest.raises(RenewError) as e:
        plan_renewal(loan(**over), "u1", TODAY, R, False)
    assert e.value.code == code


def test_renewal_other_requester_and_ok():
    with pytest.raises(RenewError) as e:
        plan_renewal(loan(), "u1", TODAY, R, True)
    assert e.value.code == "requested_by_other"
    p = plan_renewal(loan(), "u1", TODAY, R, False)
    assert p["dueAt"] == "2027-01-03" and p["dueDate"] == "Jan 03, 2027" and p["renewals"] == 1


def test_due_today_can_renew():
    assert plan_renewal(loan(dueAt="2026-12-12"), "u1", TODAY, R, False)["dueAt"] == "2026-12-26"


def test_reminder_selection():
    ls = [loan(loanId="a", dueAt="2026-12-13"), loan(loanId="b", dueAt="2026-12-14"), loan(loanId="c", dueAt="2026-12-13", reminderSentAt="x"),
          loan(loanId="d", dueAt="2026-12-12"), loan(loanId="e", dueAt="2026-12-13", status="return_pending")]
    assert [l["loanId"] for l in due_reminders(ls, TODAY, R)] == ["a", "d"]


def test_overdue_cadence():
    first = overdue_alerts([loan(dueAt="2026-12-10")], TODAY, R)
    assert [(l["loanId"], e) for l, e in first] == [("L1", True)]
    soon = loan(dueAt="2026-12-01", overdueNotifiedAt="2026-12-10T00:00:00+00:00", overdueNotifyCount=1)
    assert overdue_alerts([soon], TODAY, R) == []
    later = loan(dueAt="2026-12-01", overdueNotifiedAt="2026-12-09T00:00:00+00:00", overdueNotifyCount=1)
    assert [(l["loanId"], e) for l, e in overdue_alerts([later], TODAY, R)] == [("L1", False)]
    assert overdue_alerts([loan(dueAt="2026-12-01", overdueNotifyCount=5)], TODAY, R) == []


class Rec:
    def __init__(self): self.sent = []
    def send(self, *a): self.sent.append(a)


def seeded():
    s = MemoryStore()
    s.set("loans", "L1", loan())
    s.set("books", "LIB1:ACC-1", {"titleId": "T1", "availDept": "cse"})
    s.set("activeRequests", "REQ-1", {"type": "borrow", "status": "approved", "dueDate": "Dec 20, 2026"})
    s.set("availability", "cse", {"counts": {"T1": 0}, "backOn": {"T1": "2026-12-20"}})
    return s


def test_renew_updates_everything_once():
    s, n = seeded(), Rec()
    out = renew_loan(s, n, "u1", "L1", NOW)
    assert out["dueAt"] == "2027-01-03"
    assert s.get("loans", "L1")["renewals"] == 1
    assert s.get("books", "LIB1:ACC-1")["unavailableUntil"] == "Jan 03, 2027"
    assert s.get("activeRequests", "REQ-1")["dueDate"] == "Jan 03, 2027"
    assert s.get("availability", "cse")["backOn"]["T1"] == "2027-01-03"
    assert s.get("auditLog", "renew-L1-1")["action"] == "loan.renew"
    assert n.sent[0][1] == "renewed"
    with pytest.raises(RenewError) as e:
        renew_loan(s, n, "u1", "L1", NOW)
    assert e.value.code == "already_renewed"


def test_renew_blocked_by_other_pending_request():
    s = seeded()
    s.set("activeRequests", "REQ-2", {"type": "borrow", "status": "pending", "bookId": "LIB1:ACC-1", "studentUid": "u2"})
    with pytest.raises(RenewError) as e:
        renew_loan(s, Rec(), "u1", "L1", NOW)
    assert e.value.code == "requested_by_other"
    assert s.get("loans", "L1")["renewals"] == 0


def test_renew_missing_loan():
    with pytest.raises(RenewError) as e:
        renew_loan(MemoryStore(), Rec(), "u1", "nope", NOW)
    assert e.value.code == "not_found"


def test_morning_job_is_idempotent():
    s, n = MemoryStore(), Rec()
    s.set("loans", "A", loan(loanId="A", dueAt="2026-12-13"))
    s.set("loans", "B", loan(loanId="B", dueAt="2026-12-05"))
    assert run_morning(s, n, NOW) == {"dueSoon": 1, "overdue": 1}
    assert run_morning(s, n, NOW) == {"dueSoon": 0, "overdue": 0}
    assert [x[1] for x in n.sent] == ["due_soon", "overdue"]
    assert n.sent[1][5] is True  # first overdue notice carries email


def test_notifier_channels_and_failure_isolation():
    s = MemoryStore()
    s.set("users", "u1", {"email": "a@college.edu", "pushTokens": ["ExpoPushToken[x]"]})
    calls = []

    def handler(req: httpx.Request):
        calls.append(str(req.url))
        return httpx.Response(500) if "brevo" in req.url.host else httpx.Response(200, json={})

    n = StoreNotifier(s, lambda: "2026-12-12T04:00:00+00:00", "key", "lib@college.edu", httpx.Client(transport=httpx.MockTransport(handler)))
    n.send("u1", "overdue", "Overdue", "body", "L1", True)
    assert len(s.list("notifications")) == 1
    assert any("exp.host" in c for c in calls) and any("brevo" in c for c in calls)
    assert s.list("mailLog")[0]["status"] == "failed"
    calls.clear()
    n.send("u1", "due_soon", "Due", "b", "L1", False)  # no email requested
    assert not any("brevo" in c for c in calls)


# ---- HTTP wiring ----
GOOD = {"uid": "u1", "email": "a@college.edu", "email_verified": True}


@pytest.fixture
def api(monkeypatch):
    store, rec = seeded(), Rec()
    app = create_app(make_settings())
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_notifier] = lambda: rec
    app.dependency_overrides[get_now] = lambda: NOW
    fake_auth(monkeypatch, GOOD)
    return TestClient(app), store


H = {"Authorization": "Bearer t", "X-Internal-Secret": JOB_SECRET}


def test_renew_endpoint(api):
    c, _ = api
    assert c.post("/v1/loans/L1/renew").status_code == 401
    r = c.post("/v1/loans/L1/renew", headers=H)
    assert r.status_code == 200 and r.json()["dueAt"] == "2027-01-03"
    assert c.post("/v1/loans/L1/renew", headers=H).json() == {"detail": "already_renewed"}
    assert c.post("/v1/loans/zzz/renew", headers=H).status_code == 404


def test_renew_other_students_loan_is_403(api, monkeypatch):
    c, _ = api
    fake_auth(monkeypatch, {**GOOD, "uid": "u2"})
    assert c.post("/v1/loans/L1/renew", headers=H).status_code == 403


def test_morning_endpoint_needs_scheduler(api, monkeypatch):
    c, _ = api
    assert c.post("/internal/jobs/morning").status_code == 403
    assert c.post("/internal/jobs/morning", headers=H).status_code == 200
    assert c.post("/internal/jobs/morning", headers={**H, "X-Internal-Secret": "wrong"}).status_code == 403


def test_dead_push_tokens_are_pruned():
    s = MemoryStore()
    s.set("users", "u1", {"pushTokens": ["good", "dead"]})

    def handler(req: httpx.Request):
        return httpx.Response(200, json={"data": [{"status": "ok"}, {"status": "error", "details": {"error": "DeviceNotRegistered"}}]})

    n = StoreNotifier(s, lambda: "2026-12-12T04:00:00+00:00", "", "", httpx.Client(transport=httpx.MockTransport(handler)))
    n.send("u1", "due_soon", "t", "b", "L1", False)
    assert s.get("users", "u1")["pushTokens"] == ["good"]


# ---- renew is one store transaction ----
def test_memory_transaction_applies_all_or_nothing():
    s = MemoryStore()
    s.set("a", "x", {"v": 1})

    def ok(tx):
        assert tx.get("a", "x") == {"v": 1}
        tx.set("a", "x", {"w": 2}, merge=True)
        tx.set("a", "y", {"v": 3})
        return "done"

    assert s.transaction(ok) == "done"
    assert s.get("a", "x") == {"v": 1, "w": 2} and s.get("a", "y") == {"v": 3}

    def boom(tx):
        tx.set("a", "z", {"v": 9})
        raise RuntimeError("no")

    with pytest.raises(RuntimeError):
        s.transaction(boom)
    assert s.get("a", "z") is None


def test_renew_failure_writes_nothing():
    s, n = seeded(), Rec()
    s.set("loans", "L1", loan(renewals=1))
    before = s.writes
    with pytest.raises(RenewError):
        renew_loan(s, n, "u1", "L1", NOW)
    assert s.writes == before and n.sent == []


def test_rules_doc_out_of_range_values_fall_back_to_defaults():
    r = OpsRules.from_doc({"loanDays": 0, "renewalDays": 400, "maxRenewals": 9, "reminderLeadDays": 3, "overdueMaxNotices": -1})
    assert (r.loanDays, r.renewalDays, r.maxRenewals) == (14, 14, 1)
    assert r.reminderLeadDays == 3 and r.overdueMaxNotices == 5


@pytest.mark.parametrize("prefs,push,email", [(None, True, True), ({"push": False}, False, True),
                                              ({"email": False}, True, False), ({"push": False, "email": False}, False, False)])
def test_notifier_honours_notification_prefs(prefs, push, email):
    s, calls = MemoryStore(), []
    s.set("users", "u1", {"email": "a@college.edu", "pushTokens": ["ExponentPushToken[a]"], **({"notificationPrefs": prefs} if prefs else {})})

    def handler(req):
        calls.append(req.url.host)
        return httpx.Response(200, json={"data": []})

    n = StoreNotifier(s, lambda: "2026-12-12T04:00:00+00:00", "key", "lib@college.edu", httpx.Client(transport=httpx.MockTransport(handler)))
    n.send("u1", "overdue", "Overdue", "body", "L1", True)
    assert len(s.list("notifications")) == 1  # the in-app notice is never switched off
    assert ("exp.host" in calls) is push and ("api.brevo.com" in calls) is email
