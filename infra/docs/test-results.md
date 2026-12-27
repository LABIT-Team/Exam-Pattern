# Test & Verification Results

Recorded on local environment: **Windows 11, Python 3.13.12, pytest 9.2.0, AWS CLI 2.44.8** (no AWS profile configured, offline sandbox).

## 1. Automated Unit & Integration Tests (`python -m pytest tests -v`)

Overall result: **41 passed in 13.41s (exit code 0)**.

| Test Name | Expected Result | Actual Result | Status | Limitations |
|---|---|---|---|---|
| `test_valid_access_token` | Accepts valid access token with matching `iss`, `client_id`, `token_use=access`, `exp` | Returned verified claims; JWKS fetched once | PASS | Uses test-double verifier; install `cryptography` for live RS256 |
| `test_valid_id_token` | Accepts valid ID token with matching `aud` and `token_use=id` | Returned verified claims | PASS | Uses test-double verifier |
| `test_invalid_signature_rejected` | Rejects bad signature with `InvalidSignatureError`; no JWT in failure hook | Rejected; failure hook received `("invalid_signature", "invalid_signature")` | PASS | None |
| `test_tampered_payload_rejected` | Rejects modified payload with `InvalidSignatureError` | Rejected | PASS | None |
| `test_malformed_tokens_rejected` (6 cases) | Rejects empty, non-JWT, wrong segment count, invalid base64, non-object JSON | All 6 rejected with `InvalidTokenError` | PASS | None |
| `test_disallowed_algorithms_rejected` (`none`, `HS256`, `RS512`) | Rejects any algorithm other than `RS256` | All 3 rejected with `InvalidTokenError` | PASS | None |
| `test_expired_token_rejected` | Rejects past `exp` with `TokenExpiredError` | Rejected; hook received `token_expired` | PASS | None |
| `test_not_yet_valid_nbf_token_rejected` | Rejects future `nbf` with `TokenExpiredError` | Rejected | PASS | None |
| `test_wrong_issuer_rejected` | Rejects mismatched `iss` with `InvalidIssuerError` | Rejected; hook received `invalid_issuer` | PASS | None |
| `test_wrong_token_type_rejected` | Rejects `id` token when `access` expected and vice versa | Rejected with `InvalidTokenTypeError` | PASS | None |
| `test_wrong_client_id_and_audience_rejected` | Rejects mismatched `client_id` (access) and `aud` (id) | Rejected with `InvalidTokenError` | PASS | None |
| `test_jwks_key_rotation_and_rate_limiting` | Rate-limits forced JWKS refresh; refreshes after interval to discover new `kid` | Verified rate limit and subsequent rotation success | PASS | None |
| `test_default_verifier_fails_closed_without_cryptography` | Raises `CryptoBackendUnavailableError` instead of skipping signature check | Raised `CryptoBackendUnavailableError` | PASS | `cryptography` not installed locally |
| `test_extract_bearer_token` | Parses valid Bearer header; rejects missing/Basic/empty headers | Passed all assertions | PASS | None |
| `test_student_cannot_perform_instructor_publish` | Student denied by both `authorize_action` and Role 2 `publish_question` | Raised `AuthorizationError` and `AccessDeniedError` | PASS | None |
| `test_spoofed_client_role_is_ignored` | Ignores `role="admin"` claim when `cognito:groups` is `["Student"]` | Actor derived as `role="student"`; publish and admin denied | PASS | None |
| `test_tutor_instructor_admin_permissions_matrix` | Enforces Tutor/Instructor/Admin RBAC matrix with Role 2 service | Tutor allowed review only; Instructor allowed publish & denied admin; Admin allowed admin | PASS | None |
| `test_synthetic_fixtures_match_mock_users` | Matches `mock-data/users.json`, uses `@example.com`, no passwords | Passed | PASS | None |
| `test_bedrock_config_rejects_wildcards_and_negative_rates` | Rejects wildcard model IDs and negative pricing rates | Raised `ValueError` | PASS | None |
| `test_bedrock_invocation_telemetry_and_cost_calculation` | Records tokens, latency, exact cost; omits prompt from logs | Exact cost `0.0007` USD; no prompt logged | PASS | Uses injected mock runtime client |
| `test_bedrock_does_not_invent_pricing_when_rates_unset` | Returns `(None, "rate_not_configured")` when rates missing | Returned `(None, "rate_not_configured")` | PASS | None |
| `test_bedrock_blocks_unapproved_model` | Rejects unapproved model ID and emits `ai_invocation_error` | Raised `UnapprovedModelError`; zero runtime calls | PASS | None |
| `test_bedrock_tracks_errors_without_leaking_exam_content` | Wraps invocation error and omits exam text from logs | Raised `BedrockInvocationError`; secret text absent from logs | PASS | None |
| `test_bedrock_live_unavailable_without_boto3` | Raises `LiveInvocationUnavailableError` cleanly when `boto3` missing | Raised `LiveInvocationUnavailableError` | PASS | `boto3` not installed locally |
| `test_secure_logger_redacts_secrets_jwts_keys_and_exam_text` | Redacts passwords, JWTs, AWS keys, exam text, prompt, emails, nested tokens | All sensitive fields/values replaced or scrubbed | PASS | None |
| `test_secure_logger_auth_failure_and_response_time` | Emits `auth_failure` and `response_time` JSON matching metric filters | Valid JSON emitted; `latency_ms >= 0.0` | PASS | None |
| `test_core_template_structure_and_security` | Validates Cognito password policy, MFA, public client, OAuth, 4 groups, log retention | Passed | PASS | Local YAML check only (not `cfn-lint`) |
| `test_budget_template_thresholds` | Validates 50% actual, 80% actual, 100% forecasted alerts + param checks | Passed | PASS | Local YAML check only |
| `test_bedrock_policy_template_least_privilege` | Validates single model ARN, `bedrock:InvokeModel`, `aws:RequestedRegion` | Passed | PASS | Local YAML check only |
| `test_iam_roles_template_least_privilege` | Validates no wildcard actions/resources except region-scoped Textract branch | Passed | PASS | Local YAML check only |
| `test_cloudwatch_monitoring_template_metric_filters` | Validates metric filter patterns and conditional alarms | Passed | PASS | Local YAML check only |
| `test_env_example_has_no_duplicates_or_secrets` | No duplicate keys or secret defaults in `.env.example` | Passed | PASS | None |
| `test_parameters_example_is_valid_json_without_real_emails` | Valid JSON and no `AlertEmail` committed | Passed | PASS | None |
| `test_no_hardcoded_aws_keys_or_private_keys_in_infra` | Zero AWS key prefixes or PEM private keys in `infra/` | Passed | PASS | None |

## 2. Existing Backend Tests (`backend/` — `python -m pytest -v`)

Overall result: **4 passed in 0.33s (exit code 0)**.

| Test Name | Expected Result | Actual Result | Status | Limitations |
|---|---|---|---|---|
| `test_instructor_can_publish_draft_question` | Draft becomes published; original unchanged | Passed | PASS | None |
| `test_student_cannot_publish_question` | Raises `AccessDeniedError` | Passed | PASS | None |
| `test_students_only_see_published_questions` | Filters out drafts | Passed | PASS | None |
| `test_published_question_cannot_be_published_again` | Raises `InvalidStateError` | Passed | PASS | None |

## 3. Syntax & Git Ignore Checks

| Check | Expected Result | Actual Result | Status | Limitations |
|---|---|---|---|---|
| `python -m compileall -q infra tests` | Zero syntax errors | Exit code 0, no errors | PASS | None |
| `git check-ignore -v .env .env.local .aws/credentials exam-paper.pdf` | All 4 paths ignored by `.gitignore` | Matched lines 2, 3, 8, and 20 of `.gitignore` | PASS | None |

## 4. Pending / Not Yet Executed Checks

These checks could not be executed in the current offline environment with no configured AWS account or optional lint/crypto packages:

| Check | Status | Reason / Required Action |
|---|---|---|
| `cfn-lint` on all 5 YAML templates | PENDING | `cfn-lint` is not installed locally (`pip install -r infra/requirements.txt`). |
| `aws cloudformation validate-template` | PENDING | No AWS CLI profile/credentials configured locally. |
| Live Cognito User Pool deployment & synthetic user login | PENDING | Requires team-approved AWS account, region, and deployment approval. |
| Live AWS Budget alert deployment & email verification | PENDING | Requires team-approved budget threshold, email, and deployment approval. |
| Live RS256 verification with `cryptography` / `PyJWT[crypto]` | PENDING | Install `PyJWT[crypto]` / `cryptography` and test against deployed Cognito JWKS. |
| Live Amazon Bedrock harmless smoke test | PENDING | Requires team-approved region, model ID/ARN, model access, `boto3`, and pricing rates. |
