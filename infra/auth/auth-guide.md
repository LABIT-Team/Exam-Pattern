# Amazon Cognito Authentication Guide

This guide describes the authentication lifecycle configured by [`infra/template.yaml`](../template.yaml) and validated by [`cognito_jwt_validator.py`](./cognito_jwt_validator.py).

## 1. Configured Resources

| Resource | Naming pattern | Key security settings |
|---|---|---|
| User Pool | `exam-pattern-{env}-users` | Email login (case-insensitive), email auto-verification, 12+ char complex password policy, optional TOTP MFA (`SOFTWARE_TOKEN_MFA`), `DeletionProtection` in `prod`, `AllowAdminCreateUserOnly` in `prod` |
| App Client | `exam-pattern-{env}-client` | Public SPA client (`GenerateSecret: false`), Authorization Code + PKCE (`code`), SRP auth (`ALLOW_USER_SRP_AUTH`), `EnableTokenRevocation: true`, `PreventUserExistenceErrors: ENABLED` |
| Groups | `Admin` (1), `Instructor` (2), `Tutor` (3), `Student` (4) | Ordered by `Precedence`; application RBAC only |
| Hosted UI Domain | Optional (`CreateHostedUiDomain=true`) | Globally unique prefix per region |

> **Important:** Cognito User Pool groups only emit `cognito:groups` claims inside JWTs for application-level authorization. They do **not** grant AWS IAM permissions.

> **Cost note:** Cognito Advanced Security (Threat Protection) is intentionally **not** enabled because it incurs additional per-MAU charges outside student Free Plan limits. SMS MFA is also omitted in favor of free TOTP software-token MFA.

## 2. Authentication Lifecycle

### User Registration
- **Dev/Staging:** Self sign-up is enabled by default (`AllowAdminCreateUserOnly: false`) with mandatory email verification (`AutoVerifiedAttributes: [email]`).
- **Production:** Only administrators can create accounts (`AllowAdminCreateUserOnly: true`) unless the team explicitly approves self-registration.
- Passwords must be at least 12 characters and include uppercase, lowercase, numeric, and symbol characters.

### Login & Token Issuance
1. Frontend (`exampattern-web`) uses either **Authorization Code Grant with PKCE** via Cognito Hosted UI or **USER_SRP_AUTH** (so plaintext passwords are never transmitted over the wire).
2. On success, Cognito returns three JWTs:
   - **Access Token** (default lifetime: **60 minutes**) — sent to the backend in `Authorization: Bearer <access_token>`. Contains `token_use: "access"`, `client_id`, `sub`, and `cognito:groups`.
   - **ID Token** (default lifetime: **60 minutes**) — used by the frontend to display user profile info (`email`, `cognito:groups`). Contains `token_use: "id"` and `aud`.
   - **Refresh Token** (default lifetime: **30 days**) — used only to obtain fresh access/ID tokens. Never send refresh tokens to application API endpoints.

### Token Refresh
- When the access token expires, the client calls Cognito with the `ALLOW_REFRESH_TOKEN_AUTH` flow (or OAuth `/oauth2/token` with `grant_type=refresh_token`).
- Refresh tokens can be revoked immediately because `EnableTokenRevocation: true` is configured on the App Client.

### Logout
1. Revoke the refresh token via Cognito's `/oauth2/revoke` endpoint (or `GlobalSignOut` via authenticated session).
2. Clear tokens from client memory/session storage.
3. Redirect to the configured `LogoutURL` (parameterized in CloudFormation; must use `https://` in staging/prod).

## 3. Group Membership & Backend Role Mapping

| Cognito Group | Precedence | Backend `actor["role"]` | Publishing allowed? |
|---|---|---|---|
| `Admin` | 1 | `admin` | Yes |
| `Instructor` | 2 | `instructor` | Yes |
| `Tutor` | 3 | `tutor` | No |
| `Student` | 4 | `student` | No |

Notice the case alignment: Cognito groups use Title Case (`Instructor`, `Admin`), while `backend/src/services/publishing.py` expects lowercase (`"instructor"`, `"admin"`). `build_actor_from_claims()` in `cognito_jwt_validator.py` handles this normalization strictly from verified JWT claims.

## 4. Backend Integration Example

```python
from infra.auth import (
    CognitoAuthConfig,
    CognitoJwtValidator,
    AuthorizationError,
    TokenValidationError,
    authorize_action,
    build_actor_from_claims,
    extract_bearer_token,
)
from services.publishing import publish_question  # Role 2 existing service

validator = CognitoJwtValidator(CognitoAuthConfig.from_env())

def publish_endpoint(headers, question):
    try:
        token = extract_bearer_token(headers.get("Authorization"))
        claims = validator.validate_token(token, expected_token_use="access")
        authorize_action(claims, "publish_question")
        actor = build_actor_from_claims(claims)
        return {"ok": True, "data": publish_question(question, actor)}
    except TokenValidationError as exc:
        return {"ok": False, "error": exc.error_code, "status": 401}
    except AuthorizationError as exc:
        return {"ok": False, "error": str(exc), "status": 403}
```

## 5. Synthetic Test Accounts (Dev Only)

Safe synthetic account fixtures are listed in [`test_fixtures.json`](./test_fixtures.json) and match `mock-data/users.json` (`student@example.com`, `tutor@example.com`, `instructor@example.com`, `admin@example.com`).

Never use real student email addresses or commit passwords. To create a synthetic dev user after deploying the stack, supply a temporary password from your shell (not committed to Git):

```bash
aws cognito-idp admin-create-user \
  --user-pool-id "$COGNITO_USER_POOL_ID" \
  --username "instructor@example.com" \
  --user-attributes Name=email,Value=instructor@example.com Name=email_verified,Value=true \
  --temporary-password "$SYNTHETIC_TEMP_PASSWORD" \
  --message-action SUPPRESS

aws cognito-idp admin-add-user-to-group \
  --user-pool-id "$COGNITO_USER_POOL_ID" \
  --username "instructor@example.com" \
  --group-name Instructor
```

## 6. MFA Guidance

- `MfaConfiguration` is set to `OPTIONAL` with `SOFTWARE_TOKEN_MFA` enabled so student test accounts can iterate smoothly while privileged accounts (`Admin`, `Instructor`) should enroll a TOTP authenticator app (e.g., Google Authenticator, Authy, 1Password).
- For `prod`, consider upgrading `MfaConfiguration` to `ON` (or enforcing MFA enrollment for all `Admin` and `Instructor` users) after team sign-off.
