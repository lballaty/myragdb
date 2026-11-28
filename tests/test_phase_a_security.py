# File: /Users/liborballaty/LocalProjects/GitHubProjectsDocuments/myragdb/tests/test_phase_a_security.py
# Description: Security, CORS, bearer auth, and loud-failure tests for MyRAGDB Phase A
# Author: Libor Ballaty <libor@arionetworks.com>
# Created: 2026-11-28

import pytest
from fastapi.testclient import TestClient
from myragdb.api.server import app
from myragdb.config import Settings


@pytest.fixture
def client():
    return TestClient(app)


def test_missing_meilisearch_master_key_fails_loudly(monkeypatch):
    """require_meilisearch_master_key must fail loudly when MEILISEARCH_MASTER_KEY is unset."""
    monkeypatch.delenv("MEILISEARCH_MASTER_KEY", raising=False)
    s = Settings()
    with pytest.raises(RuntimeError, match="MEILISEARCH_MASTER_KEY"):
        s.require_meilisearch_master_key()


def test_cors_blocks_wildcard_and_allows_localhost(client):
    """CORS must allow http://localhost:3003 and reject arbitrary external origins."""
    ok = client.options(
        "/health",
        headers={"Origin": "http://localhost:3003", "Access-Control-Request-Method": "GET"},
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3003"

    blocked = client.options(
        "/health",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert blocked.headers.get("access-control-allow-origin") is None


def test_admin_route_rejects_missing_or_invalid_token(client, monkeypatch):
    """Admin/mutating routes must return 401 without valid Bearer token and 503 if server token unset."""
    monkeypatch.setenv("MYRAGDB_API_TOKEN", "secret-phase-a-token")

    no_auth = client.post("/stop-indexing", json={"repository": "all"})
    assert no_auth.status_code == 401

    bad_auth = client.post(
        "/stop-indexing",
        json={"repository": "all"},
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert bad_auth.status_code == 401

    monkeypatch.delenv("MYRAGDB_API_TOKEN", raising=False)
    unconfigured = client.post(
        "/stop-indexing",
        json={"repository": "all"},
        headers={"Authorization": "Bearer secret-phase-a-token"},
    )
    assert unconfigured.status_code == 503


def test_admin_route_accepts_valid_bearer_token(client, monkeypatch):
    """Positive end-to-end call with valid Bearer token succeeds."""
    monkeypatch.setenv("MYRAGDB_API_TOKEN", "secret-phase-a-token")
    res = client.post(
        "/stop-indexing",
        json={"repository": "all"},
        headers={"Authorization": "Bearer secret-phase-a-token"},
    )
    assert res.status_code == 200
    assert res.json().get("status") in ("success", "idle", "stopped")


def test_webui_loads_without_external_cdns(client):
    """Web UI must serve vendored JS locally with zero external CDN script tags."""
    res = client.get("/")
    assert res.status_code == 200
    assert "cdn.jsdelivr.net" not in res.text
    assert "static/js/vendor/chart.umd.min.js" in res.text
    assert "static/js/vendor/marked.min.js" in res.text
    assert client.get("/static/js/vendor/chart.umd.min.js").status_code == 200
    assert client.get("/static/js/vendor/marked.min.js").status_code == 200
