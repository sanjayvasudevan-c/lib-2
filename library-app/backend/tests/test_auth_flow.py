"""The whole sign-up to password-reset journey against real routes, tokens and PostgreSQL (nothing faked)."""
import pytest
from fastapi.testclient import TestClient

from app.db.base import get_db
from main import create_app
from tests.conftest import TEST_DB_URL, make_settings

EMAIL, OLD, NEW = "flow@college.edu", "FirstPass123!", "SecondPass456!"


@pytest.fixture
def c(db):
    sf, _ = db
    app = create_app(make_settings(app_env="dev", database_url=TEST_DB_URL))

    def session():
        with sf() as s:
            yield s

    app.dependency_overrides[get_db] = session
    return TestClient(app)


def test_register_verify_login_refresh_reset(c):
    reg = c.post("/v1/auth/register", json={"email": EMAIL, "password": OLD, "name": "Flow"})
    assert reg.status_code == 201
    assert c.post("/v1/auth/login", json={"email": EMAIL, "password": OLD}).json()["detail"] == "email_not_verified"

    token = reg.json()["devVerificationToken"]
    assert c.post("/v1/auth/verify-email", json={"token": token}).status_code == 200
    assert c.post("/v1/auth/verify-email", json={"token": token}).status_code == 400  # single use

    first = c.post("/v1/auth/login", json={"email": EMAIL, "password": OLD}).json()
    me = c.get("/v1/auth/me", headers={"Authorization": f"Bearer {first['accessToken']}"})
    assert me.status_code == 200 and me.json()["role"] == "student"

    second = c.post("/v1/auth/refresh", json={"refreshToken": first["refreshToken"]})
    assert second.status_code == 200
    reuse = c.post("/v1/auth/refresh", json={"refreshToken": first["refreshToken"]})
    assert reuse.status_code == 401 and reuse.json()["detail"] == "refresh_token_reused"
    assert c.post("/v1/auth/refresh", json={"refreshToken": second.json()["refreshToken"]}).status_code == 401

    session = c.post("/v1/auth/login", json={"email": EMAIL, "password": OLD}).json()
    reset = c.post("/v1/auth/forgot-password", json={"email": EMAIL}).json()["devResetToken"]
    assert c.post("/v1/auth/reset-password", json={"token": reset, "newPassword": NEW}).status_code == 200
    assert c.post("/v1/auth/reset-password", json={"token": reset, "newPassword": NEW}).status_code == 400
    assert c.post("/v1/auth/refresh", json={"refreshToken": session["refreshToken"]}).status_code == 401
    assert c.post("/v1/auth/login", json={"email": EMAIL, "password": OLD}).status_code == 401
    ok = c.post("/v1/auth/login", json={"email": EMAIL, "password": NEW})
    assert ok.status_code == 200
    assert c.post("/v1/auth/logout", json={"refreshToken": ok.json()["refreshToken"]}).status_code == 200
    assert c.post("/v1/auth/refresh", json={"refreshToken": ok.json()["refreshToken"]}).status_code == 401
