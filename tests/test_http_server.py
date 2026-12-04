"""HTTP server shape: ScaleKit OAuth + local email allowlist, fails closed, CORS closed."""

import pytest

import champro_mcp.server_http as srv


def test_avb_email_allowlist(monkeypatch):
    monkeypatch.setattr(srv, "ALLOWED_EMAIL_DOMAINS", {"allvolleyball.com"})
    monkeypatch.setattr(srv, "ALLOWED_EMAILS", {"guest@gmail.com"})
    assert srv.email_allowed("andrew@allvolleyball.com")
    assert srv.email_allowed("Andrew@AllVolleyball.com")
    assert srv.email_allowed("guest@gmail.com")
    assert not srv.email_allowed("someone@gmail.com")
    assert not srv.email_allowed("x@allvolleyball.com.evil.com")
    assert not srv.email_allowed(None)
    assert not srv.email_allowed("")


def test_refuses_oauth_without_an_allowlist(monkeypatch):
    monkeypatch.setattr(srv, "SCALEKIT_ENVIRONMENT_URL", "https://x.scalekit.dev")
    monkeypatch.setattr(srv, "SCALEKIT_RESOURCE_ID", "res_1")
    monkeypatch.setattr(srv, "SERVER_URL", "https://x.example")
    monkeypatch.setattr(srv, "ALLOWED_EMAIL_DOMAINS", set())
    monkeypatch.setattr(srv, "ALLOWED_EMAILS", set())
    with pytest.raises(RuntimeError, match="ALLOWED_EMAIL"):
        srv.create_auth_provider()


@pytest.fixture
def fake_uvicorn(monkeypatch):
    """Capture uvicorn.run instead of binding a port."""
    calls = []
    monkeypatch.setattr("uvicorn.run", lambda *a, **kw: calls.append((a, kw)))
    monkeypatch.setenv("CHAMPRO_API_KEY", "dummy-key")
    return calls


def test_main_refuses_to_start_without_api_key(monkeypatch, fake_uvicorn):
    monkeypatch.delenv("CHAMPRO_API_KEY", raising=False)
    monkeypatch.setattr(srv, "auth_provider", object())
    with pytest.raises(RuntimeError, match="CHAMPRO_API_KEY"):
        srv.main()
    assert fake_uvicorn == []




def test_main_refuses_to_start_without_oauth(monkeypatch, fake_uvicorn):
    monkeypatch.setattr(srv, "auth_provider", None)
    monkeypatch.delenv("MCP_ALLOW_NO_AUTH", raising=False)

    with pytest.raises(RuntimeError, match="SCALEKIT"):
        srv.main()

    assert fake_uvicorn == [], "server must not start without OAuth"


def test_main_starts_without_oauth_only_with_explicit_opt_out(monkeypatch, fake_uvicorn):
    monkeypatch.setattr(srv, "auth_provider", None)
    monkeypatch.setenv("MCP_ALLOW_NO_AUTH", "1")

    srv.main()

    assert len(fake_uvicorn) == 1


def test_main_starts_with_oauth(monkeypatch, fake_uvicorn):
    monkeypatch.setattr(srv, "auth_provider", object())
    monkeypatch.delenv("MCP_ALLOW_NO_AUTH", raising=False)

    srv.main()

    assert len(fake_uvicorn) == 1


# --- CORS: closed by default, explicit allowlist, never credentials -----------

from starlette.testclient import TestClient  # noqa: E402



def _preflight(app, *origins):
    """Send a CORS preflight per origin; returns the responses in order.

    One TestClient for all requests: the context manager runs the app lifespan
    (FastMCP needs it when no CORS middleware answers first), and FastMCP's
    session manager can only be started once per app.
    """
    with TestClient(app) as client:
        return [
            client.options(
                "/mcp",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "authorization,content-type",
                },
            )
            for origin in origins
        ]


def test_cors_denies_cross_origin_by_default(monkeypatch):
    monkeypatch.delenv("CORS_ALLOW_ORIGINS", raising=False)
    (resp,) = _preflight(srv.create_app(), "https://evil.example")
    assert "access-control-allow-origin" not in resp.headers


def test_cors_allows_only_listed_origins(monkeypatch):
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "http://localhost:6274, https://inspector.example")
    ok, evil = _preflight(srv.create_app(), "http://localhost:6274", "https://evil.example")

    assert ok.headers.get("access-control-allow-origin") == "http://localhost:6274"
    assert "access-control-allow-origin" not in evil.headers


def test_cors_never_allows_credentials(monkeypatch):
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", "http://localhost:6274")
    (resp,) = _preflight(srv.create_app(), "http://localhost:6274")
    assert "access-control-allow-credentials" not in resp.headers
