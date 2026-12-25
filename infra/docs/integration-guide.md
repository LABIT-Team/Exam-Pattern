# Cross-Role Integration Guide

Instructions for integrating the AWS infrastructure foundation (`infra/`) with the rest of Team LABIT.

## Role 2 — Backend & Data (`backend/`, `contracts/`)

1. **Dependencies:** Add `PyJWT[crypto]` or `cryptography` (and `boto3` if running against AWS) to `backend/requirements.txt` once agreed. Note: `infra/auth/cognito_jwt_validator.py` fails closed if `cryptography` is not installed.
2. **Authentication & Authorization:**
   - Read `COGNITO_REGION`, `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID` (or `COGNITO_ISSUER` / `COGNITO_JWKS_URL`) from environment variables.
   - Validate incoming `Authorization: Bearer <access_token>` headers via `CognitoJwtValidator.validate_token(token, expected_token_use="access")`.
   - Call `authorize_action(claims, "publish_question")` before calling `services.publishing.publish_question(question, actor)`.
   - Construct `actor` using `build_actor_from_claims(claims)` — it automatically maps Cognito's Title Case groups (`Instructor`, `Admin`) to Role 2's existing lowercase convention (`"instructor"`, `"admin"`).
   - Never accept a `role` field from the HTTP request body.
3. **Structured Logging:**
   - Pass `logger.log_auth_failure` as `failure_hook` to `CognitoJwtValidator`.
   - Emit logs using `infra.cloudwatch.SecureLogger` so JWTs, secrets, and exam text are automatically redacted.
4. **IAM Role:** Attach `BackendExecutionRoleArn` from `infra/iam/iam-roles.yaml` and confirm exact DynamoDB table names (`COURSES_TABLE`, `MEMBERSHIPS_TABLE`, `PAPERS_TABLE`, `QUESTIONS_TABLE`) and `PAPERS_BUCKET`.

## Role 3 — PDF Processing (`processing/`)

- Confirm whether AWS Textract is required and approved in the chosen region.
- By default, `EnableTextractPermissions` is `false` in `infra/iam/iam-roles.yaml`. Flip to `true` only after team sign-off.
- Use `ProcessingExecutionRoleArn` for S3 reads/writes and draft question writes.
- Never log extracted exam PDF text via `SecureLogger`.

## Role 4 — AI Engineering (`ai/`)

- Agree with the team on **one** approved Bedrock model ID/ARN, region, and actual per-1K-token pricing.
- Use `RestrictedBedrockClient` (`infra/bedrock/bedrock_client.py`) so model invocation is locked to `BEDROCK_MODEL_ID` and logs only telemetry (tokens, latency, estimated cost) — never prompt text or exam content.
- Keep all AI-classified topic labels in `status = "draft"` until an Instructor or Admin publishes them.
- Attach `AiExecutionRoleArn` from `infra/iam/iam-roles.yaml` once `SelectedModelArn` is configured.

## Role 5 — Instructor Frontend (`exampattern-web`: `src/instructor/`, `src/shared/`)

- Configure only public environment values in Vite (never secrets):
  - `VITE_API_URL`
  - `VITE_COGNITO_REGION`
  - `VITE_COGNITO_USER_POOL_ID`
  - `VITE_COGNITO_CLIENT_ID` (public SPA client — **no client secret**)
  - `VITE_COGNITO_DOMAIN` (only if Hosted UI is enabled)
- Use **Authorization Code Grant with PKCE** (`response_type=code`) or **USER_SRP_AUTH**.
- Send the **access token** (not ID or refresh token) in `Authorization: Bearer <token>`.
- Hide instructor-only buttons for `Student`/`Tutor` users for UX, **while relying on the backend API for real authorization enforcement**.
- Configure exact local/production `CallbackURL` and `LogoutURL` values with Role 1.

## Role 6 — Analytics & Student Dashboard (`analytics/`, `exampattern-web`: `src/student/`)

- Student views must query only `published` questions (`status == "published"`), enforced server-side.
- Attach `AnalyticsExecutionRoleArn` (read-only DynamoDB access) from `infra/iam/iam-roles.yaml`.
- Frontend student views use the same Cognito public client settings as Role 5 and send the access token on API calls.
