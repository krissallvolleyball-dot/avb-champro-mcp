"""HTTP transport entry point with ScaleKit OAuth 2.1 authentication."""

from __future__ import annotations

import logging
import os

from dotenv import load_dotenv
from fastmcp.server.auth.providers.jwt import JWTVerifier
from fastmcp.server.auth.providers.scalekit import ScalekitProvider
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from starlette.routing import Mount

from .server import create_mcp_server

load_dotenv()

logger = logging.getLogger("champro_mcp.http_server")

# ScaleKit Configuration. AVB does not run the upstream central
# `scalekit-interceptor` service; the email allowlist is enforced here, on
# every token (see AllowlistJWTVerifier below).
SCALEKIT_ENVIRONMENT_URL = os.getenv("SCALEKIT_ENVIRONMENT_URL")
SCALEKIT_RESOURCE_ID = os.getenv("SCALEKIT_RESOURCE_ID")
SERVER_URL = os.getenv("SERVER_URL")


# AVB: local email allowlist, enforced on every request (fails closed).
ALLOWED_EMAIL_DOMAINS = {
    d.strip().lower().lstrip("@")
    for d in os.getenv("ALLOWED_EMAIL_DOMAINS", "").split(",")
    if d.strip()
}
ALLOWED_EMAILS = {
    e.strip().lower() for e in os.getenv("ALLOWED_EMAILS", "").split(",") if e.strip()
}


def email_allowed(email: str | None) -> bool:
    """True only if the email is explicitly allowed or on an allowed domain."""
    if not isinstance(email, str) or "@" not in email:
        return False
    email = email.strip().lower()
    if email in ALLOWED_EMAILS:
        return True
    return email.rsplit("@", 1)[1] in ALLOWED_EMAIL_DOMAINS


class AllowlistJWTVerifier(JWTVerifier):
    """JWT verification plus an email allowlist check. No email claim = denied."""

    async def verify_token(self, token: str):
        access = await super().verify_token(token)
        if access is None:
            return None
        claims = access.claims or {}
        # ScaleKit MCP tokens carry no "email"; AVB adds it as the custom claim
        # "user_email" (ScaleKit dashboard: expression user.email). Only these
        # two claims count (preferred_username can be user-set in some IdPs).
        email = claims.get("email") or claims.get("user_email")
        if not email_allowed(email):
            logger.warning(
                "Denied token for %r (claim keys: %s)", email, sorted(claims.keys())
            )
            return None
        return access


def create_auth_provider() -> ScalekitProvider | None:
    """Create ScaleKit auth provider if configured."""
    required = [SCALEKIT_ENVIRONMENT_URL, SCALEKIT_RESOURCE_ID, SERVER_URL]
    if not all(required):
        logger.warning(
            "ScaleKit OAuth not configured. Set SCALEKIT_ENVIRONMENT_URL, "
            "SCALEKIT_RESOURCE_ID, and SERVER_URL environment variables."
        )
        return None

    if not (ALLOWED_EMAIL_DOMAINS or ALLOWED_EMAILS):
        raise RuntimeError(
            "Refusing to start: set ALLOWED_EMAIL_DOMAINS and/or ALLOWED_EMAILS."
        )
    env_url = SCALEKIT_ENVIRONMENT_URL.rstrip("/")
    verifier = AllowlistJWTVerifier(
        jwks_uri=f"{env_url}/keys",
        # ScaleKit sets iss to the resource-scoped URL; accept that and the bare
        # environment URL. Exact matches only.
        issuer=[env_url, f"{env_url}/resources/{SCALEKIT_RESOURCE_ID}"],
        algorithm="RS256",
        # ScaleKit may set aud to the resource ID or to the server URL.
        audience=[
            SCALEKIT_RESOURCE_ID,
            SERVER_URL.rstrip("/"),
            SERVER_URL.rstrip("/") + "/",
            SERVER_URL.rstrip("/") + "/mcp",
        ],
    )
    return ScalekitProvider(
        environment_url=SCALEKIT_ENVIRONMENT_URL,
        resource_id=SCALEKIT_RESOURCE_ID,
        base_url=SERVER_URL,
        token_verifier=verifier,
    )


# Create auth provider and MCP server
auth_provider = create_auth_provider()
mcp = create_mcp_server(auth=auth_provider)


def create_app():
    """Create ASGI app with CORS middleware.

    Email-allowlist gating happens in AllowlistJWTVerifier during token
    verification, before any tool runs.
    """
    mcp_app = mcp.http_app()

    app = Starlette(
        routes=[
            Mount("/", app=mcp_app),
        ],
        lifespan=mcp_app.lifespan,
    )

    # CORS is only for browser-based clients (e.g. MCP Inspector). Server-side
    # clients (claude.ai connectors, Atrium) don't use it, so cross-origin
    # access is closed unless origins are listed explicitly. Credentials are
    # never allowed: auth is a bearer token, not a cookie.
    origins = [
        o.strip() for o in os.getenv("CORS_ALLOW_ORIGINS", "").split(",") if o.strip()
    ]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
            allow_headers=[
                "Authorization",
                "Content-Type",
                "Mcp-Session-Id",
                "Mcp-Protocol-Version",
                "Last-Event-ID",
            ],
            expose_headers=["Mcp-Session-Id", "WWW-Authenticate"],
        )

    return app


app = create_app()


def main() -> None:
    """Run MCP server with HTTP transport and ScaleKit OAuth."""
    import uvicorn

    if not (os.getenv("CHAMPRO_API_KEY") or "").strip():
        raise RuntimeError(
            "Missing required environment variable: CHAMPRO_API_KEY "
            "(set it in the Render dashboard, Environment tab)."
        )

    if not auth_provider:
        # Fail closed: an HTTP server without OAuth exposes tools that hold
        # the Champro API key to anyone who can reach the port.
        if os.getenv("MCP_ALLOW_NO_AUTH") != "1":
            raise RuntimeError(
                "Refusing to start the HTTP server without OAuth. Set "
                "SCALEKIT_ENVIRONMENT_URL, SCALEKIT_RESOURCE_ID and SERVER_URL, "
                "or set MCP_ALLOW_NO_AUTH=1 for local testing only."
            )
        logger.warning("Starting server WITHOUT OAuth authentication (MCP_ALLOW_NO_AUTH=1)!")
    else:
        logger.info(f"ScaleKit environment: {SCALEKIT_ENVIRONMENT_URL}")
        logger.info(f"ScaleKit resource ID: {SCALEKIT_RESOURCE_ID}")

    logger.info(
        "Email allowlist: domains=%s emails=%d",
        sorted(ALLOWED_EMAIL_DOMAINS),
        len(ALLOWED_EMAILS),
    )

    port = int(os.getenv("PORT", "3000"))
    host = os.getenv("HOST", "0.0.0.0")

    logger.info(f"Starting AVB Champro MCP Server on {host}:{port}")
    logger.info(f"Server URL: {SERVER_URL}")

    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
