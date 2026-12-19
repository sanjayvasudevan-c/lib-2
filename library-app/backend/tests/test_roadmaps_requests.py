"""Book requests, votes, insights: caps, dedupe and abuse cases (memory store)."""
import pytest

from app.cms.deps import get_publisher
from app.roadmaps.service import recompute
from tests.test_roadmaps_service import H, env  # noqa: F401  (env fixture)


def go(env_):
    c, store, state = env_
    recompute(store, c.app.dependency_overrides[get_publisher](), 2026)
    state.update(role="student", uid="s1")
    return c, store, state


def ask(c, title="Kubernetes in Action", **kw):
    return c.post("/v1/requests", headers=H, json={"title": title, **kw})


def test_create_request_counts_the_requesters_own_vote(env):
    c, store, state = go(env)
    r = ask(c, author="Marko Luksa", topic="t-git", roadmapStageRef="devops/s2")
    assert r.status_code == 200 and r.json()["voteCount"] == 1 and r.json()["duplicate"] is False
    doc = store.get("bookRequests", r.json()["id"])
    assert doc["status"] == "open" and doc["voteCount"] == 1
    assert store.get(f"bookRequests/{r.json()['id']}/votes", "s1") is not None


def test_same_title_from_another_student_becomes_a_vote_not_a_second_request(env):
    c, store, state = go(env)
    first = ask(c).json()
    state["uid"] = "s2"
    second = ask(c, title="  kubernetes IN action ").json()
    assert second["duplicate"] is True and second["id"] == first["id"] and second["voteCount"] == 2
    assert len(store.list("bookRequests")) == 1
    again = ask(c, title="Kubernetes in Action").json()      # same student again: no extra vote
    assert again["voteCount"] == 2


def test_vote_once_even_if_the_receipt_doc_is_deleted(env):
    c, store, state = go(env)
    rid = ask(c).json()["id"]
    state["uid"] = "s2"
    assert c.post(f"/v1/requests/{rid}/vote", headers=H).json()["voteCount"] == 2
    r = c.post(f"/v1/requests/{rid}/vote", headers=H)
    assert r.status_code == 409 and r.json()["detail"] == "already_voted"
    store.delete(f"bookRequests/{rid}/votes", "s2")           # a student deleting their own receipt (rules allow it)
    assert c.post(f"/v1/requests/{rid}/vote", headers=H).status_code == 409
    assert store.get("bookRequests", rid)["voteCount"] == 2


def test_vote_on_missing_or_closed_request(env):
    c, store, state = go(env)
    assert c.post("/v1/requests/nope/vote", headers=H).status_code == 404
    rid = ask(c).json()["id"]
    state.update(role="admin", uid="a1")
    assert c.post(f"/v1/admin/requests/{rid}/status", headers=H, json={"status": "ordered", "adminNote": "PO 12"}).status_code == 200
    state.update(role="student", uid="s2")
    r = c.post(f"/v1/requests/{rid}/vote", headers=H)
    assert r.status_code == 409 and r.json()["detail"] == "request_not_open"


@pytest.mark.parametrize("body", [{"title": ""}, {"title": "x"}, {"title": "y" * 121}, {"title": "<b>hi</b>"}, {"title": "ok title", "author": "<"},
                                  {"title": "ok title", "topic": "Not A Slug"}, {"title": "ok title", "roadmapStageRef": "x"}])
def test_request_validation(env, body):
    c, store, state = go(env)
    assert c.post("/v1/requests", headers=H, json=body).status_code == 422
    assert store.list("bookRequests") == []


def test_a_book_the_library_already_holds_is_refused_with_its_id(env):
    c, store, state = go(env)
    r = ask(c, title="Linux in a Nutshell")
    assert r.status_code == 409 and r.json() == {"detail": "already_in_library", "titleId": "B"}


def test_request_spam_is_capped_per_minute_and_per_day_and_by_open_total(env):
    c, store, state = go(env)
    codes = [ask(c, title=f"Book number {i}").status_code for i in range(5)]
    assert codes == [200, 200, 200, 429, 429]
    r = ask(c, title="Another one")
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1
    state["uid"] = "s2"
    assert ask(c, title="Different student").status_code == 200   # other students are not affected
    for i in range(25):
        store.set("bookRequests", f"x{i}", {"title": f"x{i}", "normTitle": f"x{i}", "voteCount": 1, "status": "open"})
        store.set("requestOwners", f"x{i}", {"uid": "s3", "status": "open", "createdAt": f"2026-01-{i + 1:02d}"})
    state["uid"] = "s3"
    r = ask(c, title="One more please")
    assert r.status_code == 409 and r.json()["detail"] == "too_many_open_requests"


def test_admin_status_is_admin_only_validated_and_audited(env):
    c, store, state = go(env)
    rid = ask(c).json()["id"]
    assert c.post(f"/v1/admin/requests/{rid}/status", headers=H, json={"status": "ordered"}).status_code == 403
    state.update(role="editor", uid="e1")
    assert c.post(f"/v1/admin/requests/{rid}/status", headers=H, json={"status": "ordered"}).status_code == 403
    state.update(role="admin", uid="a1")
    assert c.post(f"/v1/admin/requests/{rid}/status", headers=H, json={"status": "bogus"}).status_code == 422
    assert c.post("/v1/admin/requests/nope/status", headers=H, json={"status": "arrived"}).status_code == 404
    r = c.post(f"/v1/admin/requests/{rid}/status", headers=H, json={"status": "arrived", "adminNote": "Shelf CS-3"})
    assert r.status_code == 200 and store.get("bookRequests", rid)["adminNote"] == "Shelf CS-3"
    assert store.get("bookRequests", rid)["title"] == "Kubernetes in Action"          # merge keeps the rest
    assert store.get("requestOwners", rid) == {"uid": "s1", "status": "arrived", "createdAt": store.get("requestOwners", rid)["createdAt"]}
    assert any(a["action"] == "request.status" for a in store.list("auditLog"))


def test_misses_are_aggregated_without_uids_capped_and_rate_limited(env):
    c, store, state = go(env)
    r = c.post("/v1/insights/misses", headers=H, json={"terms": ["Kubernetes!", "kubernetes", "  ", "a"], "notHeld": ["The Rust Book"]})
    assert r.status_code == 200 and r.json()["recorded"] == 2
    state["uid"] = "s2"
    c.post("/v1/insights/misses", headers=H, json={"terms": ["kubernetes", "terraform"]})
    doc = store.list("insights")[0]
    assert doc["misses"] == {"kubernetes": 2, "terraform": 1} and doc["notHeld"] == {"the rust book": 1}
    assert "s1" not in str(doc) and "s2" not in str(doc)
    assert c.post("/v1/insights/misses", headers=H, json={"terms": ["abc"] * 21}).status_code == 422
    codes = [c.post("/v1/insights/misses", headers=H, json={"terms": ["abc"]}).status_code for _ in range(4)]
    assert codes[-1] == 429


def test_admin_insights_summary(env):
    c, store, state = go(env)
    c.post("/v1/insights/misses", headers=H, json={"terms": ["terraform"], "notHeld": ["Rust Book"]})
    ask(c)
    assert c.get("/v1/admin/insights", headers=H).status_code == 403
    state.update(role="admin", uid="a1")
    j = c.get("/v1/admin/insights?weeks=4", headers=H).json()
    assert j["misses"] == [{"term": "terraform", "count": 1}] and j["notHeld"][0]["term"] == "rust book"
    assert j["roadmapGaps"][0] == {"roadmap": "DevOps", "roadmapId": "devops", "stage": "Kubernetes", "stageId": "s2",
                                   "coverage": "none", "topics": ["t-git"]}
    assert j["requests"] == {"total": 1, "byStatus": {"open": 1}}


def test_no_student_readable_doc_names_the_requester_and_mine_is_served_by_the_api(env):
    c, store, state = go(env)
    rid = ask(c).json()["id"]
    ask(c, title="Second book")
    state["uid"] = "s2"
    ask(c, title="kubernetes in action")                      # a vote, not a second request
    ask(c, title="Other student's book")
    assert store.get("requestOwners", rid)["uid"] == "s1"
    for col in ("bookRequests", "leaderboards"):
        assert "s1" not in str(store.list(col)) and "requestedBy" not in str(store.list(col))
    state["uid"] = "s1"
    mine = c.get("/v1/requests/mine", headers=H).json()["requests"]
    assert {m["title"] for m in mine} == {"Kubernetes in Action", "Second book"}
    assert all("requestedBy" not in m and "uid" not in m for m in mine)
    state["uid"] = "s9"
    assert c.get("/v1/requests/mine", headers=H).json() == {"requests": []}
    state["uid"] = "s2"
    assert {m["title"] for m in c.get("/v1/requests/mine", headers=H).json()["requests"]} == {"Other student's book"}


def test_open_cap_drops_when_a_request_is_closed(env):
    c, store, state = go(env)
    rid = ask(c).json()["id"]
    state.update(role="admin", uid="a1")
    c.post(f"/v1/admin/requests/{rid}/status", headers=H, json={"status": "declined"})
    assert store.get("requestOwners", rid)["status"] == "declined"
