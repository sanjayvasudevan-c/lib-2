"""The allow/deny cases of the former Firestore and Storage security rules, against the API on PostgreSQL."""
import threading

import pytest
from fastapi.testclient import TestClient

from app.auth_security import create_access_token, hash_password
from app.cms.deps import get_pack_storage, get_store
from app.db.base import get_db
from app.db.models import User
from app.packs.publisher import MemoryPackStorage
from main import create_app
from tests.conftest import TEST_DB_URL, make_settings

PASSWORD = "Password123!"
# uid: (role, clubId)
PEOPLE = {"s1": ("student", None), "s2": ("student", None), "adm": ("admin", None), "ed": ("editor", None),
          "own": ("club_owner", "club-a")}


class Env:
    def __init__(self, app, store, sf, settings, storage):
        self.app, self.store, self.sf, self.settings, self.storage = app, store, sf, settings, storage
        self.c = TestClient(app)

    def h(self, uid: str) -> dict:
        role, club = PEOPLE[uid]
        token = create_access_token(uid=uid, email=f"{uid}@college.edu", role=role, club_id=club,
                                    secret=self.settings.jwt_secret)
        return {"Authorization": f"Bearer {token}"}

    def call(self, who, method, path, **kw):
        return self.c.request(method, path, headers=self.h(who) if who else {}, **kw)


@pytest.fixture
def env(db):
    sf, store = db
    settings = make_settings(database_url=TEST_DB_URL)
    app = create_app(settings)

    def session():
        with sf() as s:
            yield s

    storage = MemoryPackStorage()
    app.dependency_overrides[get_db] = session
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_pack_storage] = lambda: storage
    password_hash = hash_password(PASSWORD)
    with sf() as s, s.begin():
        for uid, (role, club) in PEOPLE.items():
            s.add(User(uid=uid, email=f"{uid}@college.edu", password_hash=password_hash, role=role, club_id=club,
                       email_verified=True, name=uid.upper()))
    for book_id, extra in (("LIB1:ACC-1", {}), ("LIB1:ACC-2", {"resourceType": "reference"}), ("LIB1:ACC-3", {})):
        store.set("books", book_id, {"accNo": int(book_id[-1]), "titleId": "T1", "title": "C Book", "availDept": "cse",
                                     "status": "on_shelf", "resourceType": "issuable", **extra})
    store.set("availability", "cse", {"counts": {"T1": 2}, "backOn": {}})
    for club in ("club-a", "club-b"):
        store.set("clubs", club, {"slug": club, "name": club, "status": "published", "version": 1})
    return Env(app, store, sf, settings, storage)


def borrow(env, who, book="LIB1:ACC-1"):
    return env.call(who, "POST", "/v1/lending/request", json={"bookId": book})


def loan_for(env, who="s1", book="LIB1:ACC-1") -> str:
    rid = borrow(env, who, book).json()["id"]
    return env.call("adm", "POST", f"/v1/lending/requests/{rid}/approve").json()["loan"]["loanId"]


# ---- identity ----

PROTECTED = ["/v1/me", "/v1/users/me", "/v1/catalog/books", "/v1/lending/loans", "/v1/notifications", "/v1/read-later",
             "/v1/config/rules", "/v1/packs/manifest", "/v1/cms/clubs", "/v1/admin/audit-log", "/v1/requests"]


@pytest.mark.parametrize("path", PROTECTED)
def test_no_token_or_a_bad_token_is_denied(env, path):
    assert env.c.get(path).status_code == 401
    assert env.c.get(path, headers={"Authorization": "Bearer not-a-token"}).status_code == 401
    forged = create_access_token(uid="adm", email="adm@college.edu", role="admin", club_id=None, secret="x" * 40)
    assert env.c.get(path, headers={"Authorization": f"Bearer {forged}"}).status_code == 401


@pytest.mark.parametrize("change", [{"disabled": True}, {"email_verified": False}, {"email": "s1@evil.com"}])
def test_the_account_record_decides_not_the_token(env, change):
    with env.sf() as s, s.begin():
        for k, v in change.items():
            setattr(s.get(User, "s1"), k, v)
    assert env.call("s1", "GET", "/v1/catalog/books").status_code in (401, 403)


@pytest.mark.parametrize("who", ["s1", "ed", "own"])
@pytest.mark.parametrize("method,path,body", [
    ("GET", "/v1/admin/roles", None), ("POST", "/v1/admin/roles", {"uid": "s2", "role": "admin"}),
    ("GET", "/v1/admin/packs", None), ("GET", "/v1/admin/audit-log", None), ("GET", "/v1/admin/feedback", None),
    ("GET", "/v1/admin/review-reports", None), ("GET", "/v1/catalog/titles?ids=T1", None),
    ("POST", "/v1/catalog/books", {"title": "x"}), ("PATCH", "/v1/catalog/books/LIB1:ACC-1", {"title": "x"}),
    ("PUT", "/v1/catalog/books/LIB1:ACC-1/status", {"status": "borrowed"}), ("DELETE", "/v1/catalog/books/LIB1:ACC-1", None),
    ("PUT", "/v1/config/rules", {"loanDays": 99}), ("PUT", "/v1/config/ambient", {}),
    ("POST", "/v1/lending/requests/x/approve", None), ("POST", "/v1/lending/requests/x/decline", None),
    ("GET", "/v1/shelf/reshelve-tasks", None), ("GET", "/v1/shelf/model", None), ("GET", "/v1/shelf/location-events", None),
    ("POST", "/v1/shelf/confirm-placement", {"copyId": "LIB1:ACC-1", "slot": {"shelfId": "a", "bay": 1, "row": 1}, "reason": "move"}),
    ("PATCH", "/v1/titles/T1/reviews/s2/status", {"status": "hidden"}),
])
def test_admin_only_routes(env, who, method, path, body):
    assert env.call(who, method, path, json=body).status_code == 403
    assert env.store.get("books", "LIB1:ACC-1")["title"] == "C Book"


# ---- own data ----

def test_profile_cannot_self_promote(env):
    assert env.call("s1", "PATCH", "/v1/users/me", json={"role": "admin"}).status_code == 422
    assert env.call("s1", "PATCH", "/v1/users/me", json={"email": "x@college.edu"}).status_code == 422
    r = env.call("s1", "PATCH", "/v1/users/me", json={"name": "New", "department": "CSE"})
    assert r.json()["name"] == "New" and r.json()["role"] == "student"


def test_private_docs_and_read_later_belong_to_their_owner(env):
    assert env.call("s1", "PUT", "/v1/users/me/private/prefs", json={"soundOn": True}).status_code == 200
    assert env.call("s1", "PUT", "/v1/users/me/private/prefs", json={"role": "admin"}).status_code == 400
    assert env.call("s1", "PUT", "/v1/users/me/private/secrets", json={}).status_code == 404
    env.call("s1", "PUT", "/v1/read-later", json={"bookIds": ["LIB1:ACC-1"]})
    for other in ("s2", "adm"):
        assert env.call(other, "GET", "/v1/users/me/private/prefs").json() == {}
        assert env.call(other, "GET", "/v1/read-later").json()["bookIds"] == []


def test_notifications_are_read_and_marked_by_their_owner_only(env):
    env.store.set("notifications", "n1", {"uid": "s1", "title": "Due", "createdAt": "2026-12-01"})
    assert env.call("s2", "GET", "/v1/notifications").json() == []
    assert env.call("s2", "PATCH", "/v1/notifications/n1/read").status_code == 403
    assert env.call("adm", "PATCH", "/v1/notifications/n1/read").status_code == 403
    assert env.call("s1", "PATCH", "/v1/notifications/n1/read").status_code == 200


def test_feedback_is_capped_and_not_readable_by_students(env):
    assert env.call("s1", "POST", "/v1/feedback", json={"reason": "x" * 501}).status_code == 422
    assert env.call("s1", "POST", "/v1/feedback", json={"reason": "typo", "uid": "s2"}).status_code == 201
    assert env.store.list("feedback")[0]["uid"] == "s1"


# ---- catalog and lending ----

def test_students_read_books_without_borrower_identity(env):
    loan_for(env, "s1")
    book = env.call("s2", "GET", "/v1/catalog/books/LIB1:ACC-1").json()
    assert book["status"] == "borrowed" and "currentOwner" not in book and "history" not in book
    assert env.call("adm", "GET", "/v1/catalog/books/LIB1:ACC-1").json()["currentOwner"]["studentId"] == "s1"
    assert env.call("s2", "GET", "/v1/catalog/custody/LIB1:ACC-1").status_code == 403
    assert env.call("s1", "GET", "/v1/catalog/custody/LIB1:ACC-1").status_code == 200


def test_borrow_guards(env):
    assert borrow(env, "s1", "LIB1:ACC-2").json()["detail"] == "reference_copy_not_borrowable"
    first = borrow(env, "s1")
    assert first.status_code == 201 and first.json()["studentUid"] == "s1"
    assert borrow(env, "s2").json()["detail"] == "book_locked"
    assert borrow(env, "s1").json()["id"] == first.json()["id"]


def test_requests_and_loans_are_private(env):
    loan_id = loan_for(env, "s1")
    for path in ("/v1/lending/loans", "/v1/lending/loans?studentUid=s1", "/v1/lending/requests"):
        assert env.call("s2", "GET", path).json() == []
    assert [l["loanId"] for l in env.call("adm", "GET", "/v1/lending/loans?studentUid=s1").json()] == [loan_id]
    assert env.call("s2", "POST", f"/v1/lending/loans/{loan_id}/return-request").status_code == 403
    assert env.call("s2", "POST", f"/v1/loans/{loan_id}/renew").status_code == 403
    assert env.call("s1", "POST", f"/v1/lending/loans/{loan_id}/return-request").status_code == 201


def test_return_cycle_restores_availability(env):
    loan_id = loan_for(env)
    assert env.store.get("availability", "cse")["counts"]["T1"] == 1
    rid = env.call("s1", "POST", f"/v1/lending/loans/{loan_id}/return-request").json()["id"]
    assert env.call("adm", "POST", f"/v1/lending/requests/{rid}/approve").status_code == 200
    assert env.store.get("availability", "cse")["counts"]["T1"] == 2
    assert env.store.get("books", "LIB1:ACC-1")["status"] == "on_shelf"
    assert env.store.get("loans", loan_id)["status"] == "returned"
    assert env.call("adm", "POST", f"/v1/lending/requests/{rid}/approve").status_code == 409


def test_renewal_is_refused_while_another_student_waits(env):
    loan_id = loan_for(env)
    env.store.set("activeRequests", "R2", {"bookId": "LIB1:ACC-1", "status": "pending", "type": "borrow", "studentUid": "s2"})
    assert env.call("s1", "POST", f"/v1/loans/{loan_id}/renew").json()["detail"] == "requested_by_other"


def test_two_students_borrowing_at_once_get_one_request(env):
    for n in range(8):
        book = f"C{n}"
        env.store.set("books", book, {"status": "on_shelf", "titleId": "T9", "title": "t"})
        codes, start = [], threading.Barrier(2)

        def go(who):
            start.wait()
            codes.append(borrow(env, who, book).status_code)

        threads = [threading.Thread(target=go, args=(w,)) for w in ("s1", "s2")]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert sorted(codes) == [201, 409]
        assert len(env.store.list("activeRequests", where=[("bookId", "==", book)])) == 1


# ---- reviews ----

def test_reviews(env):
    path = "/v1/titles/T1/reviews"
    assert env.call("s1", "PUT", f"{path}/me", json={"rating": 6}).status_code == 422
    assert env.call("s1", "PUT", f"{path}/me", json={"rating": 5, "comment": "x" * 1001}).status_code == 422
    r = env.call("s1", "PUT", f"{path}/me", json={"rating": 5, "helpfulCount": 99, "status": "hidden"})
    assert r.json()["helpfulCount"] == 0 and r.json()["status"] == "visible"
    assert env.call("s1", "POST", f"{path}/s1/vote").status_code == 403
    assert env.call("s2", "POST", f"{path}/s1/vote").json()["helpfulCount"] == 1
    assert env.call("s2", "POST", f"{path}/s1/vote").json()["helpfulCount"] == 0
    env.call("adm", "PATCH", f"{path}/s1/status", json={"status": "hidden"})
    assert env.call("s2", "GET", path).json() == []
    assert env.call("s2", "GET", "/v1/reviews/mine").json() == []
    assert env.call("s1", "GET", "/v1/reviews/mine").json()[0]["status"] == "hidden"
    edited = env.call("s1", "PUT", f"{path}/me", json={"rating": 4})
    assert edited.json()["status"] == "hidden"  # editing does not unhide
    assert env.call("s1", "DELETE", f"{path}/me").status_code == 200


# ---- CMS ----

@pytest.mark.parametrize("collection", ["clubs", "posts", "topics", "roadmaps", "reels", "weeklyIssues", "titleContent"])
def test_students_never_read_or_write_cms(env, collection):
    assert env.call("s1", "GET", f"/v1/cms/{collection}").status_code == 403
    assert env.call("s1", "POST", f"/v1/cms/{collection}", json={"id": "x"}).status_code == 403


@pytest.mark.parametrize("collection", ["requestVoters", "requestOwners", "users", "bookCustody", "loans", "userRoadmaps"])
def test_server_only_collections_are_not_served_as_cms(env, collection):
    assert env.call("adm", "GET", f"/v1/cms/{collection}").status_code == 404


@pytest.mark.parametrize("who", ["adm", "ed"])
def test_staff_edit_drafts_but_never_publish(env, who):
    r = env.call(who, "POST", "/v1/cms/posts", json={"id": "p1", "clubId": "club-a", "title": "a"})
    assert r.status_code == 201 and r.json()["status"] == "draft" and r.json()["version"] == 0
    assert env.call(who, "POST", "/v1/cms/posts", json={"id": "p1", "title": "other"}).status_code == 409
    assert env.store.get("posts", "p1")["title"] == "a"
    assert env.call(who, "PUT", "/v1/cms/posts/p1", json={"title": "b", "status": "published"}).status_code == 403
    assert env.call(who, "PUT", "/v1/cms/posts/p1", json={"title": "b", "version": 7}).status_code == 403
    assert env.call(who, "PUT", "/v1/cms/posts/p1", json={"title": "b", "clubId": "club-a"}).status_code == 200
    env.store.set("posts", "p1", {"status": "published"}, merge=True)
    assert env.call(who, "DELETE", "/v1/cms/posts/p1").status_code == 403


def test_only_admins_write_clubs(env):
    assert env.call("ed", "GET", "/v1/cms/clubs/club-a").status_code == 200
    assert env.call("ed", "POST", "/v1/cms/clubs", json={"slug": "new"}).status_code == 403
    assert env.call("ed", "PUT", "/v1/cms/clubs/club-a", json={"name": "x"}).status_code == 403
    assert env.call("ed", "DELETE", "/v1/cms/clubs/club-a").status_code == 403


def test_club_owner_edits_only_profile_keys_of_their_club(env):
    club = env.call("own", "GET", "/v1/cms/clubs/club-a").json()
    assert env.call("own", "PUT", "/v1/cms/clubs/club-a", json={**club, "tagline": "hi"}).status_code == 200
    assert env.call("own", "PUT", "/v1/cms/clubs/club-a", json={**club, "name": "renamed"}).status_code == 403
    assert env.call("own", "PUT", "/v1/cms/clubs/club-b", json={"tagline": "hi"}).status_code == 403
    assert env.call("own", "DELETE", "/v1/cms/clubs/club-a").status_code == 403


def test_club_owner_posts_stay_in_their_club(env):
    assert env.call("own", "POST", "/v1/cms/posts", json={"id": "mine", "clubId": "club-a"}).status_code == 201
    assert env.call("own", "POST", "/v1/cms/posts", json={"id": "theirs", "clubId": "club-b"}).status_code == 403
    assert env.call("own", "PUT", "/v1/cms/posts/mine", json={"clubId": "club-b"}).status_code == 403
    env.store.set("posts", "b1", {"clubId": "club-b", "status": "draft"})
    assert env.call("own", "GET", "/v1/cms/posts/b1").status_code == 403
    assert env.call("own", "DELETE", "/v1/cms/posts/b1").status_code == 403
    assert [p["id"] for p in env.call("own", "GET", "/v1/cms/posts").json()["items"]] == ["mine"]
    assert env.call("own", "GET", "/v1/cms/reels").status_code == 403


# ---- auth hardening ----

def login(env, email, password):
    return env.c.post("/v1/auth/login", json={"email": email, "password": password})


def test_failed_logins_are_counted_and_lock_the_account_bucket(env):
    for _ in range(10):
        assert login(env, "s1@college.edu", "wrong-password").status_code == 401
    assert login(env, "s1@college.edu", PASSWORD).status_code == 429
    assert login(env, "s2@college.edu", PASSWORD).status_code == 200


def test_refresh_rotation_stores_no_token_material(env):
    from app.db.models import RefreshToken

    first = login(env, "s1@college.edu", PASSWORD).json()["refreshToken"]
    second = env.c.post("/v1/auth/refresh", json={"refreshToken": first}).json()["refreshToken"]
    with env.sf() as s:
        replaced = [r.replaced_by for r in s.query(RefreshToken).all() if r.replaced_by]
    assert replaced and not any(first.startswith(x) or second.startswith(x) for x in replaced)
    assert env.c.post("/v1/auth/refresh", json={"refreshToken": first}).status_code == 401
    assert env.c.post("/v1/auth/refresh", json={"refreshToken": second}).status_code == 401  # family revoked


@pytest.mark.parametrize("kw", [{"jwt_secret": ""}, {"internal_job_secret": ""}, {"jwt_secret": "short"},
                                {"jwt_secret": "change-me-to-a-long-random-secret-at-least-32-bytes"}])
def test_refuses_to_start_outside_dev_without_real_secrets(kw):
    with pytest.raises(RuntimeError, match="refusing to start"):
        create_app(make_settings(**kw))


def test_reset_tokens_are_not_returned_outside_dev(env):
    r = env.c.post("/v1/auth/forgot-password", json={"email": "s1@college.edu"})
    assert r.json() == {"ok": True}


# ---- publish, serve, roll back ----

def test_published_packs_are_what_is_served_and_rollback_applies(env):
    env.call("adm", "POST", "/v1/admin/packs/hub/rebuild")
    env.store.set("clubs", "club-c", {"slug": "club-c", "name": "C", "status": "published", "version": 1})
    assert env.call("adm", "POST", "/v1/admin/packs/hub/rebuild").json()["v"] == 2
    assert env.call("s1", "GET", "/v1/packs/manifest").json()["packs"]["hub"]["v"] == 2
    two = env.call("s1", "GET", "/v1/packs/hub").json()
    assert env.call("adm", "POST", "/v1/admin/packs/hub/rollback").status_code == 200
    assert env.call("s1", "GET", "/v1/packs/manifest").json()["packs"]["hub"]["v"] == 1
    assert env.call("s1", "GET", "/v1/packs/hub").json() != two
    assert env.call("s1", "GET", "/v1/packs/nope").status_code == 404
