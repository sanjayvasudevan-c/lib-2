"""With no Brevo key configured, no /v1 route makes an outbound network call."""
import socket
import urllib.request

import pytest
from fastapi.testclient import TestClient

from app.cms.deps import get_pack_storage, get_publisher, get_store
from app.cms.store import MemoryStore
from app.db.base import get_db
from app.packs.publisher import MemoryPackStorage, Publisher
from main import create_app
from tests.conftest import make_settings, fake_auth

@pytest.fixture
def attempts(monkeypatch):
    seen: list[str] = []

    def rec(name):
        def f(*a, **k):
            seen.append(f"{name}:{a[1:2] if name.startswith('socket') else a[:1]}")
            raise OSError("network disabled in test")
        return f

    monkeypatch.setattr(urllib.request, "urlopen", rec("urlopen"))
    real_connect = socket.socket.connect

    def connect(self, address):
        host = address[0] if isinstance(address, tuple) else str(address)
        if host not in ("127.0.0.1", "localhost", "::1", "testserver"):
            seen.append(f"socket:{address}")
            raise OSError("network disabled in test")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    try:
        import httpx

        # the real network transports only: TestClient talks to the app through its own in-process transport
        monkeypatch.setattr(httpx.HTTPTransport, "handle_request", rec("httpx.HTTPTransport"))
        monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", rec("httpx.AsyncHTTPTransport"))
    except ImportError:  # pragma: no cover
        pass
    return seen


def _fill(path: str) -> str:
    import re

    return re.sub(r"\{[^}]+\}", "x1", path)


def test_negative_control_outbound_calls_are_flagged(attempts):
    import httpx

    with pytest.raises(OSError):
        urllib.request.urlopen("https://exp.host/push")
    with pytest.raises(OSError):
        httpx.post("https://api.brevo.com/v3/smtp/email", json={})
    assert len(attempts) == 2


def test_every_v1_route_makes_no_network_call(attempts, monkeypatch):
    store, st = MemoryStore(), MemoryPackStorage()
    app = create_app(make_settings())
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_pack_storage] = lambda: st
    app.dependency_overrides[get_publisher] = lambda: Publisher(store, st)
    fake_auth(monkeypatch, {"uid": "a1", "email": "admin@college.edu", "email_verified": True, "role": "admin"})
    app.dependency_overrides[get_db] = lambda: None
    client = TestClient(app, raise_server_exceptions=False)
    hdr = {"Authorization": "Bearer t"}
    paths = {p: ms for p, ms in app.openapi()["paths"].items() if p.startswith("/v1")}
    assert len(paths) >= 10
    for path, methods in paths.items():
        for method in methods:
            client.request(method.upper(), _fill(path), headers=hdr, json={})
    assert attempts == []
