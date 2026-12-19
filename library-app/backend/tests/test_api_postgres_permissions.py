"""Integration + permission tests against real PostgreSQL (ported from firestore.rules.tmpl).

Runs against TEST_DATABASE_URL (defaults to library_nav_test on port 5433).
"""
from __future__ import annotations

import os
import tempfile
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.auth_security import hash_password
from app.cms.deps import get_store
from app.db.base import Base, get_db, normalize_database_url
from app.db.models import Book, Loan, User
from app.db.sql_store import SqlStore
from app.packs.disk_storage import DiskPackStorage
from app.settings import Settings, get_settings
from main import create_app

TEST_DB_URL = normalize_database_url(
    os.environ.get(
        "TEST_DATABASE_URL",
        "postgresql+psycopg://library:library_dev_password@127.0.0.1:5433/library_nav_test",
    )
)


@pytest.fixture()
def env():
    engine = create_engine(TEST_DB_URL, pool_pre_ping=True)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    store = SqlStore(sf)

    with tempfile.TemporaryDirectory() as tmpdir:
        storage = DiskPackStorage(tmpdir)
        storage.put_pack("catalog.json", b'[{"id":"T1"}]', content_type="application/json")

        settings = Settings(
            app_env="dev",
            college_domain="cit.edu.in",
            database_url=TEST_DB_URL,
            jwt_secret="test-secret-key-at-least-32-bytes-long",
            internal_job_secret="test-internal-secret",
            packs_dir=tmpdir,
        )
        app = create_app(settings)

        def _override_db():
            s = sf()
            try:
                yield s
            finally:
                s.close()

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_store] = lambda: store
        app.dependency_overrides[get_settings] = lambda: settings

        # Seed users and books
        with sf() as s:
            with s.begin():
                for uid, email, role, club_id in [
                    ("u-student", "s1@cit.edu.in", "student", None),
                    ("u-student2", "s2@cit.edu.in", "student", None),
                    ("u-admin", "admin@cit.edu.in", "admin", None),
                    ("u-editor", "editor@cit.edu.in", "editor", None),
                    ("u-owner", "owner@cit.edu.in", "club_owner", "club-a"),
                ]:
                    s.add(
                        User(
                            uid=uid,
                            email=email,
                            password_hash=hash_password("Pass1234!"),
                            role=role,
                            club_id=club_id,
                            email_verified=True,
                            name=uid,
                        )
                    )
                s.add(Book(id="B-ISSUABLE", title_id="T1", acc_no="101", department="CSE", status="available", resource_type="issuable", title="CLRS"))
                s.add(Book(id="B-REF", title_id="T1", acc_no="102", department="CSE", status="available", resource_type="reference", title="Ref Book"))

        client = TestClient(app)

        def login(email: str, password: str = "Pass1234!") -> dict:
            r = client.post("/v1/auth/login", json={"email": email, "password": password})
            assert r.status_code == 200, r.text
            return r.json()

        def hdr(email: str) -> dict[str, str]:
            return {"Authorization": f"Bearer {login(email)['accessToken']}"}

        yield {"client": client, "sf": sf, "store": store, "login": login, "hdr": hdr}

    Base.metadata.drop_all(engine)
    engine.dispose()


def test_auth_register_verify_login_refresh_reuse_reset(env):
    c = env["client"]
    # Bad domain rejected
    r = c.post("/v1/auth/register", json={"email": "x@gmail.com", "password": "Password1!"})
    assert r.status_code == 403

    # Good register
    r = c.post("/v1/auth/register", json={"email": "new@cit.edu.in", "password": "Password1!", "name": "New Student"})
    assert r.status_code == 201
    token = r.json()["devVerificationToken"]

    # Unverified login rejected
    assert c.post("/v1/auth/login", json={"email": "new@cit.edu.in", "password": "Password1!"}).status_code == 403

    # Verify email
    assert c.post("/v1/auth/verify-email", json={"token": token}).status_code == 200

    # Login succeeds & refresh rotates
    sess = c.post("/v1/auth/login", json={"email": "new@cit.edu.in", "password": "Password1!"}).json()
    assert c.get("/v1/auth/me", headers={"Authorization": f"Bearer {sess['accessToken']}"}).json()["role"] == "student"

    r1 = c.post("/v1/auth/refresh", json={"refreshToken": sess["refreshToken"]})
    assert r1.status_code == 200
    new_refresh = r1.json()["refreshToken"]

    # Reusing old refresh token triggers reuse detection and revokes family
    assert c.post("/v1/auth/refresh", json={"refreshToken": sess["refreshToken"]}).status_code == 401
    assert c.post("/v1/auth/refresh", json={"refreshToken": new_refresh}).status_code == 401

    # Forgot + reset password
    reset_tok = c.post("/v1/auth/forgot-password", json={"email": "new@cit.edu.in"}).json()["devResetToken"]
    assert c.post("/v1/auth/reset-password", json={"token": reset_tok, "newPassword": "NewPassword2!"}).status_code == 200
    assert c.post("/v1/auth/login", json={"email": "new@cit.edu.in", "password": "NewPassword2!"}).status_code == 200


def test_unauth_and_role_guards(env):
    c = env["client"]
    assert c.get("/v1/catalog/books").status_code == 401
    assert c.get("/v1/admin/audit-log", headers=env["hdr"]("s1@cit.edu.in")).status_code == 403
    assert c.get("/v1/cms/reels", headers=env["hdr"]("s1@cit.edu.in")).status_code == 403
    assert c.post("/internal/ping").status_code == 403
    assert c.post("/internal/ping", headers={"X-Internal-Secret": "test-internal-secret"}).status_code == 200


def test_lending_transactions_and_custody_privacy(env):
    c = env["client"]
    s1 = env["hdr"]("s1@cit.edu.in")
    s2 = env["hdr"]("s2@cit.edu.in")
    adm = env["hdr"]("admin@cit.edu.in")

    # Reference copy rejected
    assert c.post("/v1/lending/request", json={"bookId": "B-REF", "type": "borrow"}, headers=s1).status_code == 409

    # Student 1 borrows issuable copy; duplicate blocked
    r = c.post("/v1/lending/request", json={"bookId": "B-ISSUABLE", "type": "borrow"}, headers=s1)
    assert r.status_code == 201
    req_id = r.json()["id"]
    assert c.post("/v1/lending/request", json={"bookId": "B-ISSUABLE", "type": "borrow"}, headers=s2).status_code == 409

    # Admin approves
    app_r = c.post(f"/v1/lending/requests/{req_id}/approve", headers=adm)
    assert app_r.status_code == 200
    loan_id = app_r.json()["loan"]["id"]

    # Custody is admin-only
    assert c.get("/v1/lending/custody/B-ISSUABLE", headers=s1).status_code == 403
    assert c.get("/v1/lending/custody/B-ISSUABLE", headers=adm).json()["uid"] == "u-student"

    # Student 2 cannot see or renew student 1's loan
    assert len(c.get("/v1/lending/loans", headers=s2).json()) == 0
    assert c.post(f"/v1/lending/loans/{loan_id}/renew", headers=s2).status_code == 403

    # Student 1 renews once; second renewal blocked
    assert c.post(f"/v1/lending/loans/{loan_id}/renew", headers=s1).status_code == 200
    assert c.post(f"/v1/lending/loans/{loan_id}/renew", headers=s1).status_code == 409

    # Return flow
    ret_r = c.post("/v1/lending/request", json={"bookId": "B-ISSUABLE", "type": "return"}, headers=s1)
    assert ret_r.status_code == 201
    assert c.post(f"/v1/lending/requests/{ret_r.json()['id']}/approve", headers=adm).status_code == 200
    assert c.get("/v1/catalog/books/B-ISSUABLE", headers=s1).json()["status"] == "available"


def test_overdue_renew_blocked(env):
    c = env["client"]
    with env["sf"]() as s:
        with s.begin():
            s.add(
                Loan(
                    id="loan-late",
                    student_uid="u-student",
                    book_id="B-ISSUABLE",
                    title_id="T1",
                    status="active",
                    due_at=datetime.now(timezone.utc) - timedelta(days=2),
                    renewals=0,
                    data={},
                )
            )
    assert c.post("/v1/lending/loans/loan-late/renew", headers=env["hdr"]("s1@cit.edu.in")).status_code == 409


def test_cms_scoping_book_requests_and_packs(env):
    c = env["client"]
    ed = env["hdr"]("editor@cit.edu.in")
    owner = env["hdr"]("owner@cit.edu.in")
    s1 = env["hdr"]("s1@cit.edu.in")
    s2 = env["hdr"]("s2@cit.edu.in")

    # Editor can create draft, cannot create published
    assert c.post("/v1/cms/reels", json={"title": "Draft", "status": "published"}, headers=ed).status_code == 403
    d = c.post("/v1/cms/reels", json={"title": "Draft"}, headers=ed)
    assert d.status_code == 201
    rid = d.json()["id"]
    assert c.put(f"/v1/cms/reels/{rid}", json={"status": "published"}, headers=ed).status_code == 403

    # Club owner scoped to club-a only
    assert c.post("/v1/cms/posts", json={"clubId": "club-b", "title": "Oops"}, headers=owner).status_code == 403
    assert c.post("/v1/cms/posts", json={"clubId": "club-a", "title": "Mine"}, headers=owner).status_code == 201

    # Book requests: anonymous to students & duplicate vote blocked
    br = c.post("/v1/book-requests", json={"title": "Clean Code"}, headers=s1)
    assert br.status_code == 201
    body = br.json()
    assert "owner_uid" not in body and "ownerUid" not in body
    assert c.post(f"/v1/book-requests/{body['id']}/vote", headers=s1).status_code == 409
    assert c.post(f"/v1/book-requests/{body['id']}/vote", headers=s2).json()["voteCount"] == 2

    # Packs manifest + download + traversal blocked
    assert "catalog.json" in c.get("/v1/packs/manifest", headers=s1).json()["packs"]
    pr = c.get("/v1/packs/catalog.json", headers=s1)
    assert pr.status_code == 200 and "etag" in {k.lower() for k in pr.headers}
    assert c.get("/v1/packs/..%2Fsecret.txt", headers=s1).status_code in (400, 404)
