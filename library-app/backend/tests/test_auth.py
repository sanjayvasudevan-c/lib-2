import pytest
from fastapi import Depends

import app.auth as auth_mod
from app.auth import CurrentUser, email_in_domain, require_admin
from main import create_app
from fastapi.testclient import TestClient
from tests.conftest import JOB_SECRET, fake_auth, make_settings

GOOD = {"uid": "u1", "email": "a@college.edu", "email_verified": True}


def patch_token(monkeypatch, result=None, exc=None):
    """The token verifies to `result`; the account record says the same."""
    def fake(token, secret):
        if exc is not None:
            raise exc
        return dict(result)

    monkeypatch.setattr(auth_mod, "verify_token", fake)
    monkeypatch.setattr(auth_mod, "load_account", lambda url, uid: dict(result) if result else None)


def bearer(t="tok"):
    return {"Authorization": f"Bearer {t}"}


def test_health_open(client):
    assert client.get("/health").status_code == 200


def test_me_without_header_is_401(client):
    assert client.get("/v1/me").status_code == 401


@pytest.mark.parametrize("header", ["Bearer", "Bearer ", "Token x", "Basic abc", "Bearer a b", ""])
def test_malformed_authorization_is_401(client, monkeypatch, header):
    patch_token(monkeypatch, GOOD)
    assert client.get("/v1/me", headers={"Authorization": header}).status_code == 401


def test_lowercase_scheme_is_accepted(client, monkeypatch):
    patch_token(monkeypatch, GOOD)
    assert client.get("/v1/me", headers={"Authorization": "bearer x"}).status_code == 200


@pytest.mark.parametrize("exc", [ValueError("garbage"), RuntimeError("boom"), KeyError("uid")])
def test_verification_failures_are_401_never_500(client, monkeypatch, exc):
    patch_token(monkeypatch, exc=exc)
    r = client.get("/v1/me", headers=bearer())
    assert r.status_code == 401
    assert "boom" not in r.text


def test_unverified_email_is_403(client, monkeypatch):
    patch_token(monkeypatch, {**GOOD, "email_verified": False})
    r = client.get("/v1/me", headers=bearer())
    assert r.status_code == 403
    assert r.json()["detail"] == "email_not_verified"


def test_missing_email_verified_claim_is_403(client, monkeypatch):
    patch_token(monkeypatch, {"uid": "u1", "email": "a@college.edu"})
    assert client.get("/v1/me", headers=bearer()).status_code == 403


@pytest.mark.parametrize(
    "email,expected",
    [
        ("a@college.edu", True),
        ("A@COLLEGE.EDU", True),
        ("a@college.edu.evil.com", False),
        ("a@evilcollege.edu", False),
        ("a@sub.college.edu", False),
        ("college.edu", False),
        ("a@b@college.edu", True),  # rpartition('@'): only the last part is the domain
        ("", False),
    ],
)
def test_email_in_domain(email, expected):
    assert email_in_domain(email, "college.edu") is expected


def test_empty_domain_setting_denies_everyone():
    assert email_in_domain("a@college.edu", "") is False


@pytest.mark.parametrize("email", ["x@college.edu.evil.com", "x@evilcollege.edu", None])
def test_off_domain_user_is_403(client, monkeypatch, email):
    patch_token(monkeypatch, {"uid": "u", "email": email, "email_verified": True})
    assert client.get("/v1/me", headers=bearer()).status_code == 403


def test_role_defaults_to_student(client, monkeypatch):
    patch_token(monkeypatch, GOOD)
    assert client.get("/v1/me", headers=bearer()).json() == {
        "uid": "u1", "email": "a@college.edu", "role": "student"
    }


def test_admin_role_claim(client, monkeypatch):
    patch_token(monkeypatch, {**GOOD, "role": "admin"})
    assert client.get("/v1/me", headers=bearer()).json()["role"] == "admin"


@pytest.mark.parametrize("claim", ["Admin", "superuser", True, None, ["admin"]])
def test_non_exact_role_claim_is_student(client, monkeypatch, claim):
    patch_token(monkeypatch, {**GOOD, "role": claim})
    assert client.get("/v1/me", headers=bearer()).json()["role"] == "student"


def test_require_admin(monkeypatch):
    app = create_app(make_settings())

    @app.get("/v1/admin-only")
    def admin_only(user: CurrentUser = Depends(require_admin)):
        return {"ok": True}

    c = TestClient(app)
    patch_token(monkeypatch, GOOD)
    assert c.get("/v1/admin-only", headers=bearer()).status_code == 403
    patch_token(monkeypatch, {**GOOD, "role": "admin"})
    assert c.get("/v1/admin-only", headers=bearer()).status_code == 200


# ---- /internal (shared secret) ----


def test_internal_requires_the_secret(client):
    assert client.post("/internal/ping").status_code == 403
    assert client.post("/internal/ping", headers={"X-Internal-Secret": "wrong"}).status_code == 403


def test_internal_correct_secret_is_200(client):
    r = client.post("/internal/ping", headers={"X-Internal-Secret": JOB_SECRET})
    assert r.status_code == 200 and r.json() == {"ok": True}


def test_internal_rejects_a_user_token(client, monkeypatch):
    fake_auth(monkeypatch, {**GOOD, "role": "admin"})
    assert client.post("/internal/ping", headers=bearer()).status_code == 403


def test_editor_and_club_owner_claims(client, monkeypatch):
    patch_token(monkeypatch, {**GOOD, "role": "editor"})
    assert client.get("/v1/me", headers=bearer()).json()["role"] == "editor"
    patch_token(monkeypatch, {**GOOD, "role": "club_owner", "clubId": "c1"})
    body = client.get("/v1/me", headers=bearer()).json()
    assert body["role"] == "club_owner" and body["clubId"] == "c1"


def test_club_owner_without_club_is_student_and_stray_club_ignored(client, monkeypatch):
    patch_token(monkeypatch, {**GOOD, "role": "club_owner"})
    assert client.get("/v1/me", headers=bearer()).json()["role"] == "student"
    patch_token(monkeypatch, {**GOOD, "role": "editor", "clubId": "c1"})
    assert "clubId" not in client.get("/v1/me", headers=bearer()).json()


def test_require_roles_dependency():
    from fastapi import HTTPException

    from app.auth import CurrentUser, require_roles

    dep = require_roles("admin", "editor")
    assert dep(CurrentUser("u", "a@b", "editor")).role == "editor"
    with pytest.raises(HTTPException) as e:
        dep(CurrentUser("u", "a@b", "club_owner", "c1"))
    assert e.value.status_code == 403 and e.value.detail == "role_required"
