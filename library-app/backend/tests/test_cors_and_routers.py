ORIGIN = "https://lib.college.edu"


def preflight(client, origin, method="GET"):
    return client.options(
        "/v1/me",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": "authorization",
        },
    )


def test_allowed_origin_preflight(client):
    r = preflight(client, ORIGIN)
    assert r.headers["access-control-allow-origin"] == ORIGIN
    assert "access-control-allow-credentials" not in r.headers


def test_disallowed_origin_gets_no_allow_origin(client):
    r = preflight(client, "https://evil.com")
    assert "access-control-allow-origin" not in r.headers
    assert "access-control-allow-credentials" not in r.headers


def test_delete_is_allowed_for_the_app_origin_only(client):
    assert "DELETE" in preflight(client, ORIGIN, method="DELETE").headers["access-control-allow-methods"]
    assert "access-control-allow-origin" not in preflight(client, "https://evil.com", method="DELETE").headers


def test_prod_has_no_legacy_crud(client):
    assert client.get("/api/layout").status_code == 404
    assert client.get("/api/books").status_code == 404


def test_dev_allows_local_expo_origins(dev_client):
    r = dev_client.options(
        "/health",
        headers={"Origin": "http://localhost:8081", "Access-Control-Request-Method": "GET"},
    )
    assert r.headers["access-control-allow-origin"] == "http://localhost:8081"
