"""Backend-compatible Amazon Cognito JWT validator and RBAC helper.

Validates Cognito RS256 JWTs against the User Pool JWKS endpoint:
  - JWT structure and strict algorithm allow-list (`RS256` only)
  - Cryptographic signature via `cryptography` (fail-closed if unavailable)
  - Issuer (`iss`)
  - Expiration (`exp`), not-before (`nbf`), and issued-at (`iat`)
  - Token type (`token_use`: `"access"` or `"id"`)
  - Audience (`client_id` for access tokens, `aud` for ID tokens)
  - Key ID (`kid`) lookup with TTL caching and rate-limited key rotation refresh

Authorization decisions are derived exclusively from verified `cognito:groups`
claims. User-supplied roles from request bodies or headers are never trusted.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional, Sequence


ALLOWED_ALGORITHM = "RS256"

# Matches Precedence order defined in infra/template.yaml (highest privilege first).
GROUP_PRECEDENCE: tuple[str, ...] = ("Admin", "Instructor", "Tutor", "Student")

# Application permission matrix aligned with infra/iam/role-matrix.md.
# Cognito groups authorize API actions only; they never grant AWS IAM permissions.
ACTION_PERMISSIONS: dict[str, frozenset[str]] = {
    "view_published_questions": frozenset({"Student", "Tutor", "Instructor", "Admin"}),
    "view_analytics": frozenset({"Student", "Tutor", "Instructor", "Admin"}),
    "view_draft_questions": frozenset({"Tutor", "Instructor", "Admin"}),
    "review_ai_labels": frozenset({"Tutor", "Instructor", "Admin"}),
    "upload_paper": frozenset({"Instructor", "Admin"}),
    "trigger_ai_classification": frozenset({"Instructor", "Admin"}),
    "publish_question": frozenset({"Instructor", "Admin"}),
    "manage_courses": frozenset({"Instructor", "Admin"}),
    "manage_users": frozenset({"Admin"}),
    "manage_system_config": frozenset({"Admin"}),
}

SignatureVerifier = Callable[[bytes, bytes, Mapping[str, Any]], bool]


class TokenValidationError(ValueError):
    """Base error raised when a JWT fails authentication validation."""

    error_code = "invalid_token"


class InvalidTokenError(TokenValidationError):
    """Malformed token, unsupported algorithm, unknown kid, or invalid claims."""

    error_code = "invalid_token"


class InvalidSignatureError(TokenValidationError):
    """JWT cryptographic signature could not be verified."""

    error_code = "invalid_signature"


class TokenExpiredError(TokenValidationError):
    """JWT `exp` claim is in the past (or `nbf` is in the future)."""

    error_code = "token_expired"


class InvalidIssuerError(TokenValidationError):
    """JWT `iss` claim does not match the configured Cognito User Pool."""

    error_code = "invalid_issuer"


class InvalidTokenTypeError(TokenValidationError):
    """JWT `token_use` claim does not match the expected token type."""

    error_code = "invalid_token_type"


class CryptoBackendUnavailableError(TokenValidationError):
    """No cryptographic signature verifier backend is installed.

    Validation always fails closed rather than accepting unverified tokens.
    """

    error_code = "crypto_backend_unavailable"


class AuthorizationError(PermissionError):
    """Authenticated user lacks required Cognito group membership."""


@dataclass(frozen=True)
class CognitoAuthConfig:
    """Configuration for validating JWTs issued by one Cognito User Pool."""

    region: str
    user_pool_id: str
    client_id: str
    issuer: Optional[str] = None
    jwks_url: Optional[str] = None
    jwks_cache_ttl_seconds: int = 3600
    jwks_min_refresh_interval_seconds: int = 60
    leeway_seconds: int = 0

    def __post_init__(self) -> None:
        if not self.region or not self.user_pool_id or not self.client_id:
            raise ValueError("region, user_pool_id, and client_id are required")
        computed_issuer = (
            self.issuer.rstrip("/")
            if self.issuer
            else f"https://cognito-idp.{self.region}.amazonaws.com/{self.user_pool_id}"
        )
        computed_jwks = (
            self.jwks_url
            if self.jwks_url
            else f"{computed_issuer}/.well-known/jwks.json"
        )
        object.__setattr__(self, "issuer", computed_issuer)
        object.__setattr__(self, "jwks_url", computed_jwks)

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "CognitoAuthConfig":
        """Build configuration from environment variables (never hardcoded)."""
        source = env if env is not None else os.environ
        region = source.get("COGNITO_REGION") or source.get("AWS_REGION") or ""
        user_pool_id = source.get("COGNITO_USER_POOL_ID", "")
        client_id = source.get("COGNITO_CLIENT_ID", "")
        issuer = source.get("COGNITO_ISSUER") or None
        jwks_url = source.get("COGNITO_JWKS_URL") or None
        return cls(
            region=region,
            user_pool_id=user_pool_id,
            client_id=client_id,
            issuer=issuer,
            jwks_url=jwks_url,
        )


def _b64url_decode(segment: str) -> bytes:
    if not isinstance(segment, str) or not segment:
        raise InvalidTokenError("JWT segment is missing or empty")
    padding = "=" * (-len(segment) % 4)
    try:
        return base64.urlsafe_b64decode((segment + padding).encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise InvalidTokenError("Invalid base64url encoding in JWT") from exc


def _decode_json_segment(segment: str, label: str) -> dict[str, Any]:
    raw = _b64url_decode(segment)
    try:
        decoded = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidTokenError(f"Invalid JSON in JWT {label}") from exc
    if not isinstance(decoded, dict):
        raise InvalidTokenError(f"JWT {label} must be a JSON object")
    return decoded


def _default_crypto_verify_rs256(
    signing_input: bytes,
    signature: bytes,
    jwk: Mapping[str, Any],
) -> bool:
    """Verify RS256 signature using `cryptography`. Fails closed if missing."""
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding, rsa
    except ImportError as exc:
        raise CryptoBackendUnavailableError(
            "Install `cryptography` (or `PyJWT[crypto]`) to verify Cognito JWT signatures."
        ) from exc

    if jwk.get("kty") != "RSA":
        raise InvalidTokenError("Unsupported JWK key type; expected RSA")
    n_raw = jwk.get("n")
    e_raw = jwk.get("e")
    if not isinstance(n_raw, str) or not isinstance(e_raw, str):
        raise InvalidTokenError("JWK is missing RSA modulus or exponent")

    n = int.from_bytes(_b64url_decode(n_raw), byteorder="big")
    e = int.from_bytes(_b64url_decode(e_raw), byteorder="big")
    public_key = rsa.RSAPublicNumbers(e, n).public_key()
    try:
        public_key.verify(signature, signing_input, padding.PKCS1v15(), hashes.SHA256())
        return True
    except InvalidSignature:
        return False


def _default_fetch_jwks(url: str, timeout_seconds: float = 5.0) -> dict[str, Any]:
    if not url.startswith("https://"):
        raise InvalidTokenError("JWKS URL must use HTTPS")
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise InvalidTokenError("Unable to retrieve Cognito JWKS") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("keys"), list):
        raise InvalidTokenError("Malformed JWKS response from Cognito")
    return payload


class JwksClient:
    """In-memory TTL-cached Cognito JWKS client with rate-limited refresh."""

    def __init__(
        self,
        jwks_url: str,
        *,
        fetcher: Optional[Callable[[str], Mapping[str, Any]]] = None,
        cache_ttl_seconds: int = 3600,
        min_refresh_interval_seconds: int = 60,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.jwks_url = jwks_url
        self._fetcher = fetcher or _default_fetch_jwks
        self._cache_ttl = cache_ttl_seconds
        self._min_refresh_interval = min_refresh_interval_seconds
        self._clock = clock
        self._keys_by_kid: dict[str, dict[str, Any]] = {}
        self._last_fetched_at: float = 0.0

    def _refresh(self, *, force: bool = False) -> None:
        now = self._clock()
        if force and self._last_fetched_at > 0:
            if (now - self._last_fetched_at) < self._min_refresh_interval:
                return
        jwks = self._fetcher(self.jwks_url)
        raw_keys = jwks.get("keys")
        if not isinstance(raw_keys, list):
            raise InvalidTokenError("JWKS document is missing 'keys' list")
        parsed: dict[str, dict[str, Any]] = {}
        for item in raw_keys:
            if isinstance(item, dict) and isinstance(item.get("kid"), str):
                use = item.get("use")
                if use is None or use == "sig":
                    parsed[item["kid"]] = item
        self._keys_by_kid = parsed
        self._last_fetched_at = now

    def get_signing_key(self, kid: str) -> dict[str, Any]:
        now = self._clock()
        cache_expired = (
            self._last_fetched_at == 0.0
            or (now - self._last_fetched_at) >= self._cache_ttl
        )
        if cache_expired:
            self._refresh(force=False)

        key = self._keys_by_kid.get(kid)
        if key is None:
            # Handle Cognito key rotation while rate-limiting forced fetches.
            self._refresh(force=True)
            key = self._keys_by_kid.get(kid)

        if key is None:
            raise InvalidTokenError("Signing key ID (kid) not found in Cognito JWKS")
        return key


def extract_bearer_token(authorization_header: Optional[str]) -> str:
    """Extract raw JWT from an HTTP `Authorization: Bearer <token>` header."""
    if not authorization_header or not isinstance(authorization_header, str):
        raise InvalidTokenError("Missing Authorization header")
    parts = authorization_header.strip().split(" ")
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise InvalidTokenError("Authorization header must use Bearer scheme")
    return parts[1].strip()


class CognitoJwtValidator:
    """Validates Amazon Cognito access and ID tokens with strict fail-closed checks."""

    def __init__(
        self,
        config: CognitoAuthConfig,
        *,
        jwks_client: Optional[JwksClient] = None,
        signature_verifier: Optional[SignatureVerifier] = None,
        clock: Callable[[], float] = time.time,
        failure_hook: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self.config = config
        self._clock = clock
        self._signature_verifier = signature_verifier or _default_crypto_verify_rs256
        self._jwks_client = jwks_client or JwksClient(
            config.jwks_url or "",
            cache_ttl_seconds=config.jwks_cache_ttl_seconds,
            min_refresh_interval_seconds=config.jwks_min_refresh_interval_seconds,
            clock=clock,
        )
        # Optional callback invoked as failure_hook(error_code, reason) — never receives tokens.
        self._failure_hook = failure_hook

    def _fail(self, exc: TokenValidationError, reason: str) -> TokenValidationError:
        if self._failure_hook is not None:
            self._failure_hook(exc.error_code, reason)
        return exc

    def validate_token(
        self,
        token: str,
        *,
        expected_token_use: str = "access",
    ) -> dict[str, Any]:
        """Validate a Cognito JWT and return its verified claims dict."""
        if expected_token_use not in ("access", "id"):
            raise ValueError("expected_token_use must be 'access' or 'id'")

        if not isinstance(token, str) or not token.strip():
            raise self._fail(InvalidTokenError("Token must be a non-empty string"), "empty_token")

        parts = token.strip().split(".")
        if len(parts) != 3:
            raise self._fail(InvalidTokenError("JWT must contain exactly three segments"), "malformed_jwt")

        header_b64, payload_b64, sig_b64 = parts
        try:
            header = _decode_json_segment(header_b64, "header")
            claims = _decode_json_segment(payload_b64, "payload")
            signature = _b64url_decode(sig_b64)
        except InvalidTokenError as exc:
            raise self._fail(exc, "decode_error") from exc

        alg = header.get("alg")
        if alg != ALLOWED_ALGORITHM:
            raise self._fail(
                InvalidTokenError(f"Unsupported JWT algorithm; expected {ALLOWED_ALGORITHM}"),
                "unsupported_algorithm",
            )

        kid = header.get("kid")
        if not isinstance(kid, str) or not kid:
            raise self._fail(InvalidTokenError("JWT header is missing key ID (kid)"), "missing_kid")

        try:
            jwk = self._jwks_client.get_signing_key(kid)
        except InvalidTokenError as exc:
            raise self._fail(exc, "jwks_lookup_failed") from exc

        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        try:
            is_valid_sig = self._signature_verifier(signing_input, signature, jwk)
        except CryptoBackendUnavailableError as exc:
            raise self._fail(exc, "crypto_backend_unavailable") from exc
        except InvalidTokenError as exc:
            raise self._fail(exc, "invalid_jwk") from exc

        if not is_valid_sig:
            raise self._fail(InvalidSignatureError("JWT signature verification failed"), "invalid_signature")

        # Validate issuer using constant-time comparison.
        issuer = claims.get("iss")
        if not isinstance(issuer, str) or not hmac.compare_digest(issuer, self.config.issuer or ""):
            raise self._fail(InvalidIssuerError("JWT issuer does not match configured User Pool"), "invalid_issuer")

        # Validate token type (`access` vs `id`).
        token_use = claims.get("token_use")
        if token_use != expected_token_use:
            raise self._fail(
                InvalidTokenTypeError(
                    f"Unexpected token_use claim; expected '{expected_token_use}'"
                ),
                "invalid_token_use",
            )

        # Validate client ID (access tokens use `client_id`; ID tokens use `aud`).
        if expected_token_use == "access":
            client_id = claims.get("client_id")
            if not isinstance(client_id, str) or not hmac.compare_digest(client_id, self.config.client_id):
                raise self._fail(InvalidTokenError("JWT client_id mismatch"), "invalid_client_id")
        else:
            aud = claims.get("aud")
            aud_matches = (
                isinstance(aud, str) and hmac.compare_digest(aud, self.config.client_id)
            ) or (
                isinstance(aud, list)
                and any(isinstance(item, str) and hmac.compare_digest(item, self.config.client_id) for item in aud)
            )
            if not aud_matches:
                raise self._fail(InvalidTokenError("JWT audience (aud) mismatch"), "invalid_audience")

        # Validate temporal claims.
        now = self._clock()
        leeway = self.config.leeway_seconds
        exp = claims.get("exp")
        if not isinstance(exp, (int, float)) or isinstance(exp, bool):
            raise self._fail(InvalidTokenError("JWT is missing a numeric exp claim"), "missing_exp")
        if now >= (exp + leeway):
            raise self._fail(TokenExpiredError("JWT has expired"), "token_expired")

        nbf = claims.get("nbf")
        if nbf is not None:
            if not isinstance(nbf, (int, float)) or isinstance(nbf, bool):
                raise self._fail(InvalidTokenError("JWT nbf claim must be numeric"), "invalid_nbf")
            if now < (nbf - leeway):
                raise self._fail(TokenExpiredError("JWT is not yet valid (nbf)"), "token_not_yet_valid")

        iat = claims.get("iat")
        if iat is not None and (not isinstance(iat, (int, float)) or isinstance(iat, bool)):
            raise self._fail(InvalidTokenError("JWT iat claim must be numeric"), "invalid_iat")

        sub = claims.get("sub")
        if not isinstance(sub, str) or not sub.strip():
            raise self._fail(InvalidTokenError("JWT is missing subject (sub) claim"), "missing_sub")

        groups = claims.get("cognito:groups")
        if groups is not None:
            if not isinstance(groups, list) or not all(isinstance(g, str) for g in groups):
                raise self._fail(InvalidTokenError("JWT cognito:groups claim must be a list of strings"), "invalid_groups")

        return claims


def extract_verified_groups(claims: Mapping[str, Any]) -> list[str]:
    """Return verified Cognito group names from validated JWT claims."""
    raw = claims.get("cognito:groups")
    if raw is None:
        return []
    if not isinstance(raw, list) or not all(isinstance(g, str) for g in raw):
        raise InvalidTokenError("JWT cognito:groups claim must be a list of strings")
    return list(raw)


def resolve_primary_role(groups: Sequence[str]) -> Optional[str]:
    """Map Cognito groups to Role 2's lowercase actor role convention.

    `backend/src/services/publishing.py` checks `{"instructor", "admin"}` in lowercase.
    """
    group_set = set(groups)
    for group in GROUP_PRECEDENCE:
        if group in group_set:
            return group.lower()
    return None


def build_actor_from_claims(verified_claims: Mapping[str, Any]) -> dict[str, Any]:
    """Construct a trusted backend actor dict solely from verified JWT claims.

    Never reads a client-supplied `role` field.
    """
    groups = extract_verified_groups(verified_claims)
    actor: dict[str, Any] = {
        "sub": verified_claims.get("sub"),
        "groups": groups,
        "role": resolve_primary_role(groups),
        "auth_source": "cognito_jwt",
    }
    username = verified_claims.get("username") or verified_claims.get("cognito:username")
    if isinstance(username, str):
        actor["username"] = username
    return actor


def require_groups(
    verified_claims: Mapping[str, Any],
    allowed_groups: Sequence[str] | frozenset[str],
    *,
    action: Optional[str] = None,
) -> list[str]:
    """Ensure verified JWT claims include at least one allowed Cognito group."""
    user_groups = extract_verified_groups(verified_claims)
    allowed_set = set(allowed_groups)
    if not (set(user_groups) & allowed_set):
        target = f" for action '{action}'" if action else ""
        raise AuthorizationError(f"Access denied{target}: insufficient group permissions")
    return user_groups


def authorize_action(verified_claims: Mapping[str, Any], action: str) -> list[str]:
    """Enforce Exam-Pattern role-matrix authorization using verified JWT claims."""
    allowed_groups = ACTION_PERMISSIONS.get(action)
    if allowed_groups is None:
        raise AuthorizationError(f"Access denied: unknown action '{action}'")
    return require_groups(verified_claims, allowed_groups, action=action)
