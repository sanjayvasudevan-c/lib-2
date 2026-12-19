"""Role management: the users table is the authority, and a change applies to tokens already issued."""
import importlib.util
import pathlib

import pytest
from fastapi.testclient import TestClient

from app.auth_security import create_access_token, hash_password
from app.db.base import get_db
from app.db.models import User
from app.cms.deps import get_store
from main import create_app
from tests.conftest import make_settings

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "set_role.py"


@pytest.fixture
def env(db):
    sf, store = db
    settings = make_settings()
    app = create_app(settings)

    def session():
        with sf() as s:
            yield s

    app.dependency_overrides[get_db] = session
    app.dependency_overrides[get_store] = lambda: store
    with sf() as s, s.begin():
        for uid, email, role, verified in (("a1", "admin@college.edu", "admin", True), ("s1", "stu@college.edu", "student", True),
                                           ("x1", "out@evil.com", "student", True)):
            s.add(User(uid=uid, email=email, password_hash=hash_password("Password123!"), role=role, email_verified=verified))
    import app.auth as auth_mod

    original = auth_mod.load_account
    auth_mod.load_account = lambda url, uid: original(str(sf.kw["bind"].url.render_as_string(hide_password=False)), uid)

    def headers(uid="a1", email="admin@college.edu", role="admin"):
        token = create_access_token(uid=uid, email=email, role=role, club_id=None, secret=settings.jwt_secret)
        return {"Authorization": f"Bearer {token}"}

    try:
        yield TestClient(app), sf, store, headers
    finally:
        auth_mod.load_account = original


def role_of(sf, uid):
    with sf() as s:
        u = s.get(User, uid)
        return u.role, u.club_id


def test_requires_an_admin(env):
    c, sf, store, headers = env
    body = {"email": "stu@college.edu", "role": "admin"}
    assert c.post("/v1/admin/roles", json=body).status_code == 401
    assert c.post("/v1/admin/roles", json=body, headers=headers("s1", "stu@college.edu", "student")).status_code == 403
    # a token that claims admin is worth what the account is now
    assert c.post("/v1/admin/roles", json=body, headers=headers("s1", "stu@college.edu", "admin")).status_code == 403


def test_admin_grants_and_audits_and_the_old_token_follows(env):
    c, sf, store, headers = env
    student = headers("s1", "stu@college.edu", "student")
    r = c.post("/v1/admin/roles", json={"email": "stu@college.edu", "role": "club_owner", "clubId": "c1"}, headers=headers())
    assert r.status_code == 200 and r.json()["clubId"] == "c1" and role_of(sf, "s1") == ("club_owner", "c1")
    assert c.get("/v1/me", headers=student).json() == {"uid": "s1", "email": "stu@college.edu", "role": "club_owner", "clubId": "c1"}
    entry = store.list("auditLog")[0]
    assert entry["actorUid"] == "a1" and entry["action"] == "role.set" and entry["target"] == "s1" and "club=c1" in entry["summary"]
    c.post("/v1/admin/roles", json={"uid": "s1", "role": "student"}, headers=headers())
    assert role_of(sf, "s1") == ("student", None)


def test_disabled_account_is_refused_at_once(env):
    c, sf, store, headers = env
    token = headers("s1", "stu@college.edu", "student")
    assert c.get("/v1/me", headers=token).status_code == 200
    with sf() as s, s.begin():
        s.get(User, "s1").disabled = True
    assert c.get("/v1/me", headers=token).status_code == 401


def test_bad_requests(env):
    c, sf, store, headers = env
    post = lambda body: c.post("/v1/admin/roles", json=body, headers=headers())
    assert post({"uid": "a1", "role": "student"}).json()["detail"] == "cannot_change_own_role"
    assert post({"role": "admin"}).status_code == 400
    assert post({"email": "stu@college.edu", "role": "root"}).status_code == 422
    assert post({"email": "stu@college.edu", "role": "club_owner"}).status_code == 400
    assert post({"email": "nobody@college.edu", "role": "admin"}).status_code == 404
    assert post({"email": "out@evil.com", "role": "admin"}).status_code == 400
    assert role_of(sf, "s1") == ("student", None)


def test_set_role_script(env, capsys):
    c, sf, store, _ = env
    spec = importlib.util.spec_from_file_location("set_role", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.main(["--email", "stu@college.edu", "--role", "editor"], sf) == 0
    assert role_of(sf, "s1") == ("editor", None) and "role=editor" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        m.main(["--email", "stu@college.edu", "--role", "club_owner"], sf)
    assert m.main(["--email", "nobody@college.edu", "--role", "admin"], sf) == 1
    assert [a["action"] for a in store.list("auditLog")] == ["role.set"]
