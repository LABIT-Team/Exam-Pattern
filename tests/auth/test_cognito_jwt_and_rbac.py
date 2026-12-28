"""Unit and integration tests for Cognito JWT validation and RBAC authorization."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sys
from pathlib import Path
from typing import Any, Mapping

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_SRC = REPO_ROOT / "backend" / "src"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(BACKEND_SRC))

from common.errors import AccessDeniedError  # noqa: E402
from services.publishing import publish_question, student_visible_questions  # noqa: E402

from infra.auth import (  # noqa: E402
    AuthorizationError,
    CognitoAuthConfig,
    CognitoJwtValidator,
    CryptoBackendUnavailableError,
    InvalidIssuerError,
    InvalidSignatureError,
    InvalidTokenError,
    InvalidTokenTypeError,
    JwksClient,
    TokenExpiredError,
    authorize_action,
    build_actor_from_claims,
    extract_bearer_token,
    require_groups,
    resolve_primary_role,
)

# Synthetic non-real identifiers for unit tests only.
TEST_REGION = "us-east-1"
TEST_POOL_ID = "us-east-1_TESTPOOL1"
TEST_CLIENT_ID = "test-public-client-id"
TEST_ISSUER = f"https://cognito-idp.{TEST_REGION}.amazonaws.com/{TEST_POOL_ID}"
NOW = 1_700_000_000.0
TEST_SECRET_BY_KID = {
    "kid-current": b"unit-test-signing-key-current",
    "kid-rotated": b"unit-test-signing-key-rotated",
}


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _make_jwt(
    claims: Mapping[str, Any],
    *,
    kid: str = "kid-current",
    alg: str = "RS256",
    signing_key: bytes = TEST_SECRET_BY_KID["kid-current"],
) -> str:
    """Build a synthetic JWT signed with a test-only HMAC helper."""
    header = {"alg": alg, "typ": "JWT"}
    if kid is not None:
        header["kid"] = kid
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(signing_key, signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def _test_double_verifier(
    signing_input: bytes,
    signature: bytes,
    jwk: Mapping[str, Any],
) -> bool:
    """TEST DOUBLE ONLY — production verifies RS256 via `cryptography`."""
    secret = TEST_SECRET_BY_KID.get(str(jwk.get("kid")))
    if secret is None:
        return False
    expected = hmac.new(secret, signing_input, hashlib.sha256).digest()
    return hmac.compare_digest(expected, signature)


def _base_access_claims(**overrides: Any) -> dict[str, Any]:
    claims: dict[str, Any] = {
        "sub": "student-001",
        "iss": TEST_ISSUER,
        "client_id": TEST_CLIENT_ID,
        "token_use": "access",
        "username": "student@example.com",
        "cognito:groups": ["Student"],
        "iat": int(NOW - 60),
        "exp": int(NOW + 3600),
    }
    claims.update(overrides)
    return claims


def _base_id_claims(**overrides: Any) -> dict[str, Any]:
    claims: dict[str, Any] = {
        "sub": "instructor-001",
        "iss": TEST_ISSUER,
        "aud": TEST_CLIENT_ID,
        "token_use": "id",
        "cognito:username": "instructor@example.com",
        "cognito:groups": ["Instructor"],
        "iat": int(NOW - 60),
        "exp": int(NOW + 3600),
    }
    claims.update(overrides)
    return claims


class FakeClock:
    def __init__(self, current: float) -> None:
        self.current = current

    def __call__(self) -> float:
        return self.current


@pytest.fixture
def config() -> CognitoAuthConfig:
    return CognitoAuthConfig(
        region=TEST_REGION,
        user_pool_id=TEST_POOL_ID,
        client_id=TEST_CLIENT_ID,
    )


@pytest.fixture
def validator_and_events(config: CognitoAuthConfig):
    clock = FakeClock(NOW)
    fetch_calls: list[str] = []
    available_keys: list[dict[str, Any]] = [
        {"kid": "kid-current", "kty": "RSA", "use": "sig", "alg": "RS256"}
    ]
    failures: list[tuple[str, str]] = []

    def fetcher(url: str) -> dict[str, Any]:
        fetch_calls.append(url)
        return {"keys": list(available_keys)}

    jwks_client = JwksClient(
        config.jwks_url or "",
        fetcher=fetcher,
        cache_ttl_seconds=3600,
        min_refresh_interval_seconds=60,
        clock=clock,
    )
    validator = CognitoJwtValidator(
        config,
        jwks_client=jwks_client,
        signature_verifier=_test_double_verifier,
        clock=clock,
        failure_hook=lambda code, reason: failures.append((code, reason)),
    )
    return validator, clock, fetch_calls, available_keys, failures


def test_valid_access_token(validator_and_events):
    validator, _, fetch_calls, _, failures = validator_and_events
    token = _make_jwt(_base_access_claims())

    claims = validator.validate_token(token, expected_token_use="access")

    assert claims["sub"] == "student-001"
    assert claims["cognito:groups"] == ["Student"]
    assert len(fetch_calls) == 1
    assert failures == []


def test_valid_id_token(validator_and_events):
    validator, _, _, _, failures = validator_and_events
    token = _make_jwt(_base_id_claims())

    claims = validator.validate_token(token, expected_token_use="id")

    assert claims["sub"] == "instructor-001"
    assert claims["aud"] == TEST_CLIENT_ID
    assert failures == []


def test_invalid_signature_rejected(validator_and_events):
    validator, _, _, _, failures = validator_and_events
    token = _make_jwt(_base_access_claims(), signing_key=b"wrong-signing-key")

    with pytest.raises(InvalidSignatureError):
        validator.validate_token(token, expected_token_use="access")

    assert failures[-1] == ("invalid_signature", "invalid_signature")
    # Ensure raw JWT never leaked into failure hook.
    assert token not in failures[-1][1]


def test_tampered_payload_rejected(validator_and_events):
    validator, _, _, _, _ = validator_and_events
    token = _make_jwt(_base_access_claims(sub="student-001", **{"cognito:groups": ["Student"]}))
    header_b64, _, sig_b64 = token.split(".")
    tampered_payload = _b64url_encode(
        json.dumps(_base_access_claims(**{"cognito:groups": ["Admin"]})).encode("utf-8")
    )
    tampered_token = f"{header_b64}.{tampered_payload}.{sig_b64}"

    with pytest.raises(InvalidSignatureError):
        validator.validate_token(tampered_token, expected_token_use="access")


@pytest.mark.parametrize(
    "bad_token",
    [
        "",
        "not-a-jwt",
        "only.two",
        "a.b.c.d",
        "!!!.@@@.###",
        _b64url_encode(b"[]") + "." + _b64url_encode(b"{}") + ".abc",
    ],
)
def test_malformed_tokens_rejected(validator_and_events, bad_token: str):
    validator, _, _, _, _ = validator_and_events
    with pytest.raises(InvalidTokenError):
        validator.validate_token(bad_token)


@pytest.mark.parametrize("bad_alg", ["none", "HS256", "RS512"])
def test_disallowed_algorithms_rejected(validator_and_events, bad_alg: str):
    validator, _, _, _, _ = validator_and_events
    token = _make_jwt(_base_access_claims(), alg=bad_alg)
    with pytest.raises(InvalidTokenError, match="Unsupported JWT algorithm"):
        validator.validate_token(token)


def test_expired_token_rejected(validator_and_events):
    validator, _, _, _, failures = validator_and_events
    token = _make_jwt(_base_access_claims(exp=int(NOW - 1)))

    with pytest.raises(TokenExpiredError):
        validator.validate_token(token)

    assert failures[-1][0] == "token_expired"


def test_not_yet_valid_nbf_token_rejected(validator_and_events):
    validator, _, _, _, _ = validator_and_events
    token = _make_jwt(_base_access_claims(nbf=int(NOW + 120)))

    with pytest.raises(TokenExpiredError, match="not yet valid"):
        validator.validate_token(token)


def test_wrong_issuer_rejected(validator_and_events):
    validator, _, _, _, failures = validator_and_events
    token = _make_jwt(
        _base_access_claims(iss="https://cognito-idp.eu-west-1.amazonaws.com/eu-west-1_OTHER")
    )

    with pytest.raises(InvalidIssuerError):
        validator.validate_token(token)

    assert failures[-1][0] == "invalid_issuer"


def test_wrong_token_type_rejected(validator_and_events):
    validator, _, _, _, failures = validator_and_events
    id_token = _make_jwt(_base_id_claims())
    access_token = _make_jwt(_base_access_claims())

    with pytest.raises(InvalidTokenTypeError):
        validator.validate_token(id_token, expected_token_use="access")
    assert failures[-1][0] == "invalid_token_type"

    with pytest.raises(InvalidTokenTypeError):
        validator.validate_token(access_token, expected_token_use="id")


def test_wrong_client_id_and_audience_rejected(validator_and_events):
    validator, _, _, _, _ = validator_and_events
    bad_access = _make_jwt(_base_access_claims(client_id="other-client"))
    bad_id = _make_jwt(_base_id_claims(aud="other-client"))

    with pytest.raises(InvalidTokenError, match="client_id mismatch"):
        validator.validate_token(bad_access, expected_token_use="access")

    with pytest.raises(InvalidTokenError, match="audience"):
        validator.validate_token(bad_id, expected_token_use="id")


def test_jwks_key_rotation_and_rate_limiting(validator_and_events):
    validator, clock, fetch_calls, available_keys, _ = validator_and_events
    # Prime cache with current key.
    validator.validate_token(_make_jwt(_base_access_claims(), kid="kid-current"))
    assert len(fetch_calls) == 1

    # Rotate key immediately: rate limit prevents immediate forced fetch.
    available_keys.append({"kid": "kid-rotated", "kty": "RSA", "use": "sig", "alg": "RS256"})
    rotated_token = _make_jwt(
        _base_access_claims(),
        kid="kid-rotated",
        signing_key=TEST_SECRET_BY_KID["kid-rotated"],
    )
    with pytest.raises(InvalidTokenError, match="kid"):
        validator.validate_token(rotated_token)
    assert len(fetch_calls) == 1

    # After min refresh interval passes, forced refresh discovers rotated key.
    clock.current += 61
    claims = validator.validate_token(rotated_token)
    assert claims["sub"] == "student-001"
    assert len(fetch_calls) == 2


def test_default_verifier_fails_closed_without_cryptography(config: CognitoAuthConfig):
    try:
        import cryptography  # noqa: F401
    except ImportError:
        jwks_client = JwksClient(
            config.jwks_url or "",
            fetcher=lambda _: {"keys": [{"kid": "kid-current", "kty": "RSA", "n": "AQAB", "e": "AQAB"}]},
            clock=lambda: NOW,
        )
        validator = CognitoJwtValidator(config, jwks_client=jwks_client, clock=lambda: NOW)
        token = _make_jwt(_base_access_claims())
        with pytest.raises(CryptoBackendUnavailableError):
            validator.validate_token(token)
    else:
        pytest.skip("cryptography is installed in this environment")


def test_extract_bearer_token():
    assert extract_bearer_token("Bearer abc.def.ghi") == "abc.def.ghi"
    assert extract_bearer_token("bearer abc.def.ghi") == "abc.def.ghi"
    with pytest.raises(InvalidTokenError):
        extract_bearer_token(None)
    with pytest.raises(InvalidTokenError):
        extract_bearer_token("Basic dXNlcjpwYXNz")
    with pytest.raises(InvalidTokenError):
        extract_bearer_token("Bearer ")


def test_student_cannot_perform_instructor_publish(validator_and_events):
    validator, _, _, _, _ = validator_and_events
    draft_question = {
        "id": "Q001",
        "paper_id": "P001",
        "prompt": "Explain test coverage.",
        "status": "draft",
        "topic_id": "T001",
    }
    student_token = _make_jwt(_base_access_claims(**{"cognito:groups": ["Student"]}))
    claims = validator.validate_token(student_token)

    with pytest.raises(AuthorizationError):
        authorize_action(claims, "publish_question")

    # Even if passed directly into Role 2's service, actor derived from JWT is rejected.
    actor = build_actor_from_claims(claims)
    assert actor["role"] == "student"
    with pytest.raises(AccessDeniedError):
        publish_question(draft_question, actor)

    assert student_visible_questions([draft_question]) == []


def test_spoofed_client_role_is_ignored(validator_and_events):
    validator, _, _, _, _ = validator_and_events
    # Simulate an attacker putting role="admin" inside a custom claim or body.
    student_token = _make_jwt(
        _base_access_claims(role="admin", **{"cognito:groups": ["Student"]})
    )
    claims = validator.validate_token(student_token)
    actor = build_actor_from_claims(claims)

    assert actor["role"] == "student"
    assert actor["groups"] == ["Student"]
    with pytest.raises(AuthorizationError):
        authorize_action(claims, "publish_question")
    with pytest.raises(AuthorizationError):
        authorize_action(claims, "manage_users")


def test_tutor_instructor_admin_permissions_matrix(validator_and_events):
    validator, _, _, _, _ = validator_and_events
    draft_question = {
        "id": "Q002",
        "paper_id": "P001",
        "prompt": "Define cyclomatic complexity.",
        "status": "draft",
        "topic_id": "T002",
    }

    tutor_claims = validator.validate_token(_make_jwt(_base_access_claims(**{"cognito:groups": ["Tutor"]})))
    assert authorize_action(tutor_claims, "review_ai_labels") == ["Tutor"]
    with pytest.raises(AuthorizationError):
        authorize_action(tutor_claims, "publish_question")
    with pytest.raises(AuthorizationError):
        authorize_action(tutor_claims, "manage_users")

    instructor_claims = validator.validate_token(
        _make_jwt(_base_access_claims(sub="instructor-001", **{"cognito:groups": ["Instructor"]}))
    )
    assert authorize_action(instructor_claims, "publish_question") == ["Instructor"]
    published = publish_question(draft_question, build_actor_from_claims(instructor_claims))
    assert published["status"] == "published"
    with pytest.raises(AuthorizationError):
        authorize_action(instructor_claims, "manage_users")

    admin_claims = validator.validate_token(
        _make_jwt(_base_access_claims(sub="admin-001", **{"cognito:groups": ["Admin"]}))
    )
    assert authorize_action(admin_claims, "manage_users") == ["Admin"]
    assert authorize_action(admin_claims, "manage_system_config") == ["Admin"]
    assert resolve_primary_role(["Student", "Instructor"]) == "instructor"
    assert require_groups(admin_claims, ["Admin"]) == ["Admin"]


def test_synthetic_fixtures_match_mock_users():
    fixtures = json.loads((REPO_ROOT / "infra" / "auth" / "test_fixtures.json").read_text(encoding="utf-8"))
    mock_users = json.loads((REPO_ROOT / "mock-data" / "users.json").read_text(encoding="utf-8"))

    fixture_emails = {u["email"] for u in fixtures["users"]}
    mock_emails = {u["email"] for u in mock_users}
    assert fixture_emails == mock_emails
    assert all(email.endswith("@example.com") for email in fixture_emails)
    for user in fixtures["users"]:
        assert "password" not in user
