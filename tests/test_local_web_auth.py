import argparse

import pytest
from fastapi.testclient import TestClient

from api import server
from scripts.start_web_helper import validate_extension_id, validate_origin


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://research.example", "https://research.example"),
        ("https://RESEARCH.example:443/", "https://research.example"),
        ("http://localhost:3000", "http://localhost:3000"),
        ("http://127.0.0.1:3000", "http://127.0.0.1:3000"),
    ],
)
def test_helper_accepts_exact_secure_site_origins(value, expected):
    assert validate_origin(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "http://research.example",
        "https://localhost:3000",
        "https://research.example/path",
        "https://research.example/?query=1",
        "https://user:pass@research.example",
        "https://research.example:invalid",
    ],
)
def test_helper_rejects_unsafe_or_non_origin_urls(value):
    with pytest.raises(argparse.ArgumentTypeError):
        validate_origin(value)


def test_extension_id_validator_accepts_chrome_ids():
    assert validate_extension_id("pbleffkoncocbpcdnnhgpfpicecpdpad") == "pbleffkoncocbpcdnnhgpfpicecpdpad"


@pytest.mark.parametrize("value", ["too-short", "q" * 32, "a" * 31, "a" * 33])
def test_extension_id_validator_rejects_invalid_ids(value):
    with pytest.raises(argparse.ArgumentTypeError):
        validate_extension_id(value)


def test_extension_pair_returns_token_only_to_trusted_extension_and_site(monkeypatch):
    monkeypatch.setattr(server, "LOCAL_API_AUTH_TOKEN", "session-secret")
    monkeypatch.setattr(server, "EXTENSION_ID", "pbleffkoncocbpcdnnhgpfpicecpdpad")
    monkeypatch.setattr(server, "WEB_APP_ORIGIN", "https://research.example")
    monkeypatch.setattr(
        server,
        "_allowed_origins",
        ["https://research.example", "chrome-extension://pbleffkoncocbpcdnnhgpfpicecpdpad"],
    )

    client = TestClient(server.app, base_url="http://127.0.0.1")
    response = client.post(
        "/api/runtime/extension-pair",
        headers={
            "Origin": "chrome-extension://pbleffkoncocbpcdnnhgpfpicecpdpad",
            "X-AI-Research-Site-Origin": "https://research.example",
        },
    )

    assert response.status_code == 200
    assert response.json() == {"token": "session-secret", "expires_with_helper": True}
    assert response.headers["access-control-allow-origin"] == "chrome-extension://pbleffkoncocbpcdnnhgpfpicecpdpad"


def test_extension_pair_rejects_untrusted_extension_or_site(monkeypatch):
    monkeypatch.setattr(server, "LOCAL_API_AUTH_TOKEN", "session-secret")
    monkeypatch.setattr(server, "EXTENSION_ID", "pbleffkoncocbpcdnnhgpfpicecpdpad")
    monkeypatch.setattr(server, "WEB_APP_ORIGIN", "https://research.example")
    monkeypatch.setattr(
        server,
        "_allowed_origins",
        ["https://research.example", "chrome-extension://pbleffkoncocbpcdnnhgpfpicecpdpad"],
    )

    client = TestClient(server.app, base_url="http://127.0.0.1")
    wrong_extension = client.post(
        "/api/runtime/extension-pair",
        headers={
            "Origin": "chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            "X-AI-Research-Site-Origin": "https://research.example",
        },
    )
    wrong_site = client.post(
        "/api/runtime/extension-pair",
        headers={
            "Origin": "chrome-extension://pbleffkoncocbpcdnnhgpfpicecpdpad",
            "X-AI-Research-Site-Origin": "https://attacker.example",
        },
    )

    assert wrong_extension.status_code == 403
    assert wrong_site.status_code == 403


def test_local_helper_liveness_is_available_without_pairing_token(monkeypatch):
    monkeypatch.setattr(server, "LOCAL_API_AUTH_TOKEN", "session-secret")
    monkeypatch.setattr(server, "_allowed_origins", ["https://research.example"])

    client = TestClient(server.app, base_url="http://127.0.0.1")
    response = client.get(
        "/api/runtime/health",
        headers={"Origin": "https://research.example"},
    )

    assert response.status_code == 200
    assert response.json()["auth_required"] is True


def test_local_helper_rejects_missing_or_invalid_token(monkeypatch):
    monkeypatch.setattr(server, "LOCAL_API_AUTH_TOKEN", "session-secret")
    monkeypatch.setattr(server, "_allowed_origins", ["https://research.example"])

    client = TestClient(server.app, base_url="http://127.0.0.1")
    response = client.get(
        "/api/not-a-real-route",
        headers={"Origin": "https://research.example"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Local helper token is missing or invalid."
    assert response.headers["access-control-allow-origin"] == "https://research.example"


def test_local_helper_rejects_unapproved_origins(monkeypatch):
    monkeypatch.setattr(server, "LOCAL_API_AUTH_TOKEN", "session-secret")
    monkeypatch.setattr(server, "_allowed_origins", ["https://research.example"])

    client = TestClient(server.app, base_url="http://127.0.0.1")
    response = client.get(
        "/api/not-a-real-route",
        headers={
            "Origin": "https://untrusted.example",
            "X-Local-Auth": "session-secret",
        },
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "This website origin is not approved for the local helper."


def test_local_helper_rejects_dns_rebinding_host(monkeypatch):
    monkeypatch.setattr(server, "LOCAL_API_AUTH_TOKEN", "session-secret")
    monkeypatch.setattr(server, "_allowed_origins", ["https://research.example"])

    client = TestClient(server.app, base_url="http://127.0.0.1")
    response = client.get(
        "/api/not-a-real-route",
        headers={
            "Host": "attacker.example",
            "Origin": "https://research.example",
            "X-Local-Auth": "session-secret",
        },
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "The local helper accepts loopback requests only."


def test_local_helper_accepts_valid_pairing_token_and_origin(monkeypatch):
    monkeypatch.setattr(server, "LOCAL_API_AUTH_TOKEN", "session-secret")
    monkeypatch.setattr(server, "_allowed_origins", ["https://research.example"])

    client = TestClient(server.app, base_url="http://127.0.0.1")
    response = client.get(
        "/api/not-a-real-route",
        headers={
            "Origin": "https://research.example",
            "X-Local-Auth": "session-secret",
        },
    )

    # The protected request passes the guard and reaches FastAPI's 404 handler.
    assert response.status_code == 404


def test_local_helper_allows_cors_preflight_for_pairing_header(monkeypatch):
    monkeypatch.setattr(server, "LOCAL_API_AUTH_TOKEN", "session-secret")
    monkeypatch.setattr(server, "_allowed_origins", ["http://localhost:3000"])

    client = TestClient(server.app, base_url="http://127.0.0.1")
    response = client.options(
        "/api/research/run",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-local-auth",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "x-local-auth" in response.headers["access-control-allow-headers"].lower()



def test_local_connector_pairs_directly_with_the_approved_website(monkeypatch):
    monkeypatch.setattr(server, "LOCAL_API_AUTH_TOKEN", "session-secret")
    monkeypatch.setattr(server, "WEB_APP_ORIGIN", "https://research.example")
    monkeypatch.setattr(server, "_allowed_origins", ["https://research.example"])

    client = TestClient(server.app, base_url="http://127.0.0.1")
    response = client.post(
        "/api/runtime/pair",
        headers={"Origin": "https://research.example"},
        json={},
    )

    assert response.status_code == 200
    assert response.json() == {"token": "session-secret", "expires_with_helper": True}


def test_local_connector_pair_rejects_unapproved_website(monkeypatch):
    monkeypatch.setattr(server, "LOCAL_API_AUTH_TOKEN", "session-secret")
    monkeypatch.setattr(server, "WEB_APP_ORIGIN", "https://research.example")
    monkeypatch.setattr(server, "_allowed_origins", ["https://research.example"])

    client = TestClient(server.app, base_url="http://127.0.0.1")
    response = client.post(
        "/api/runtime/pair",
        headers={"Origin": "https://attacker.example"},
        json={},
    )

    assert response.status_code == 403


def test_local_connector_pair_rejects_non_loopback_host(monkeypatch):
    monkeypatch.setattr(server, "LOCAL_API_AUTH_TOKEN", "session-secret")
    monkeypatch.setattr(server, "WEB_APP_ORIGIN", "https://research.example")
    monkeypatch.setattr(server, "_allowed_origins", ["https://research.example"])

    client = TestClient(server.app, base_url="http://127.0.0.1")
    response = client.post(
        "/api/runtime/pair",
        headers={
            "Host": "attacker.example",
            "Origin": "https://research.example",
        },
        json={},
    )

    assert response.status_code == 403


def test_local_helper_allows_private_network_preflight_for_approved_origin():
    client = TestClient(server.app, base_url="http://127.0.0.1")
    response = client.options(
        "/api/runtime/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Private-Network": "true",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert response.headers["access-control-allow-private-network"] == "true"


def test_local_helper_rejects_private_network_preflight_from_unapproved_origin():
    client = TestClient(server.app, base_url="http://127.0.0.1")
    response = client.options(
        "/api/runtime/health",
        headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Private-Network": "true",
        },
    )

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers
