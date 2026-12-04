"""End-to-end bearer-token checks for the verifier built by `create_auth_provider`.

Tokens are real RS256 JWTs signed with a throwaway key pair. The only test-only
change to the verifier is the key source: it uses the test public key instead
of fetching ScaleKit's JWKS. Every other check (issuer, audience, expiry,
signature, email allowlist) runs exactly as in production.

Background: ScaleKit issues tokens whose `iss` is the resource-scoped URL
(`<env>/resources/<resource_id>`), which the server originally rejected with
"issuer mismatch", so every POST /mcp returned 401 after a successful login.
"""

import pytest
from fastmcp.server.auth.providers.jwt import RSAKeyPair

import champro_mcp.server_http as srv

ENV_URL = "https://avb-test.scalekit.dev"
RESOURCE_ID = "res_123456789"
SERVER_URL = "https://avb-champro-mcp.example.com"
RESOURCE_ISSUER = f"{ENV_URL}/resources/{RESOURCE_ID}"


@pytest.fixture(scope="module")
def keys():
    return RSAKeyPair.generate()


@pytest.fixture
def verifier(monkeypatch, keys):
    monkeypatch.setattr(srv, "SCALEKIT_ENVIRONMENT_URL", ENV_URL)
    monkeypatch.setattr(srv, "SCALEKIT_RESOURCE_ID", RESOURCE_ID)
    monkeypatch.setattr(srv, "SERVER_URL", SERVER_URL)
    monkeypatch.setattr(srv, "ALLOWED_EMAIL_DOMAINS", {"allvolleyball.com"})
    monkeypatch.setattr(srv, "ALLOWED_EMAILS", set())

    v = srv.create_auth_provider().token_verifier
    v.public_key = keys.public_key  # test key instead of ScaleKit's JWKS
    return v


def _token(keys, *, issuer=RESOURCE_ISSUER, audience=RESOURCE_ID,
           email="andrew@allvolleyball.com", expires_in_seconds=3600):
    claims = {"email": email} if email else None
    return keys.create_token(
        issuer=issuer,
        audience=audience,
        additional_claims=claims,
        expires_in_seconds=expires_in_seconds,
    )


# --- Issuer: exactly two accepted values ------------------------------------


def test_verifier_accepts_exactly_two_issuers(verifier):
    assert sorted(verifier.issuer) == sorted([ENV_URL, RESOURCE_ISSUER])


@pytest.mark.asyncio
async def test_resource_scoped_issuer_accepted(verifier, keys):
    """The issuer ScaleKit actually puts in tokens (the production 401 bug)."""
    assert await verifier.verify_token(_token(keys, issuer=RESOURCE_ISSUER)) is not None


@pytest.mark.asyncio
async def test_base_environment_issuer_still_accepted(verifier, keys):
    assert await verifier.verify_token(_token(keys, issuer=ENV_URL)) is not None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "issuer",
    [
        f"{ENV_URL}/resources/res_someone_else",  # another resource, same env
        f"{RESOURCE_ISSUER}/extra",                # longer path
        f"{RESOURCE_ISSUER}/",                     # trailing slash
        f"{ENV_URL}/",                             # trailing slash
        f"{ENV_URL}/resources",                    # truncated
        "https://evil.scalekit.dev/resources/" + RESOURCE_ID,  # other env
        "https://evil.example",
    ],
)
async def test_any_other_issuer_rejected(verifier, keys, issuer):
    assert await verifier.verify_token(_token(keys, issuer=issuer)) is None


# --- Unchanged checks still enforced ----------------------------------------


@pytest.mark.asyncio
async def test_wrong_signature_rejected(verifier):
    other_keys = RSAKeyPair.generate()
    assert await verifier.verify_token(_token(other_keys)) is None


@pytest.mark.asyncio
async def test_wrong_audience_rejected(verifier, keys):
    assert await verifier.verify_token(_token(keys, audience="res_other")) is None


@pytest.mark.asyncio
async def test_expired_token_rejected(verifier, keys):
    assert await verifier.verify_token(_token(keys, expires_in_seconds=-60)) is None


@pytest.mark.asyncio
async def test_email_outside_allowlist_rejected(verifier, keys):
    assert await verifier.verify_token(_token(keys, email="someone@gmail.com")) is None


@pytest.mark.asyncio
async def test_missing_email_rejected(verifier, keys):
    assert await verifier.verify_token(_token(keys, email=None)) is None


# --- ScaleKit custom claim "user_email" (MCP tokens carry no "email") --------


def _token_claims(keys, claims):
    return keys.create_token(
        issuer=RESOURCE_ISSUER, audience=RESOURCE_ID, additional_claims=claims
    )


@pytest.mark.asyncio
async def test_user_email_on_allowed_domain_accepted(verifier, keys):
    token = _token_claims(keys, {"user_email": "Pauline@AllVolleyball.com"})
    assert await verifier.verify_token(token) is not None


@pytest.mark.asyncio
async def test_user_email_outside_allowlist_rejected(verifier, keys):
    token = _token_claims(keys, {"user_email": "someone@gmail.com"})
    assert await verifier.verify_token(token) is None


@pytest.mark.asyncio
async def test_missing_both_email_claims_rejected(verifier, keys):
    assert await verifier.verify_token(_token_claims(keys, {"oid": "org_1"})) is None


@pytest.mark.asyncio
async def test_email_claim_takes_precedence_over_user_email(verifier, keys):
    """'email' is read first: a disallowed 'email' is not rescued by 'user_email'."""
    token = _token_claims(
        keys, {"email": "someone@gmail.com", "user_email": "andrew@allvolleyball.com"}
    )
    assert await verifier.verify_token(token) is None


@pytest.mark.asyncio
async def test_preferred_username_is_ignored(verifier, keys):
    """Only 'email' and 'user_email' count; preferred_username can be user-set."""
    token = _token_claims(keys, {"preferred_username": "andrew@allvolleyball.com"})
    assert await verifier.verify_token(token) is None


@pytest.mark.asyncio
async def test_non_string_user_email_rejected(verifier, keys):
    token = _token_claims(keys, {"user_email": ["andrew@allvolleyball.com"]})
    assert await verifier.verify_token(token) is None


def test_jwks_source_unchanged(monkeypatch):
    monkeypatch.setattr(srv, "SCALEKIT_ENVIRONMENT_URL", ENV_URL + "/")
    monkeypatch.setattr(srv, "SCALEKIT_RESOURCE_ID", RESOURCE_ID)
    monkeypatch.setattr(srv, "SERVER_URL", SERVER_URL)
    monkeypatch.setattr(srv, "ALLOWED_EMAIL_DOMAINS", {"allvolleyball.com"})
    v = srv.create_auth_provider().token_verifier
    assert v.jwks_uri == f"{ENV_URL}/keys"
    assert v.algorithm == "RS256"
    # Trailing slash on the env var must not leak into the accepted issuers.
    assert sorted(v.issuer) == sorted([ENV_URL, RESOURCE_ISSUER])
