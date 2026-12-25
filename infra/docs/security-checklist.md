# Exam-Pattern Security Checklist

Use this checklist before deploying infrastructure or approving a Pull Request.

## Identity, Access & IAM
- [ ] Every team member uses an individual AWS IAM identity (no shared root or IAM keys).
- [ ] MFA is enabled on the AWS root account and every individual IAM identity.
- [ ] Daily developer work uses scoped permissions (`DeveloperReadOnlyPolicy`), not `AdministratorAccess`.
- [ ] Human developer access is separated from Lambda/service execution roles.
- [ ] No wildcard `Action: "*"` or unnecessary `Resource: "*"` in application execution policies.
- [ ] Any unavoidable service-level `*` (e.g., stateless Textract APIs) is explicitly documented and region-restricted via `aws:RequestedRegion`.
- [ ] Cognito groups are never assumed to grant AWS IAM permissions.

## Secrets & Repository Hygiene
- [ ] Root `.gitignore` ignores `.env`, `.env.*`, `.aws/`, `credentials`, `*.pem`, `*.key`, `*.pdf`, and test artifacts.
- [ ] `git check-ignore -v .env` confirms `.env` is ignored.
- [ ] No hardcoded AWS access keys, secret keys, passwords, JWTs, or personal emails exist in tracked files.
- [ ] `.env.example` contains only empty or clearly non-secret example defaults.
- [ ] Frontend (`exampattern-web`) places **no** secrets in `VITE_*` variables.
- [ ] No private exam PDFs or real student records are committed to Git.

## Amazon Cognito & JWT Validation
- [ ] Password policy enforces length >= 12 with uppercase, lowercase, numbers, and symbols.
- [ ] Email verification (`AutoVerifiedAttributes: [email]`) is enabled.
- [ ] `SOFTWARE_TOKEN_MFA` is enabled (no paid SMS MFA needed).
- [ ] Public SPA client sets `GenerateSecret: false`, `EnableTokenRevocation: true`, and `PreventUserExistenceErrors: ENABLED`.
- [ ] OAuth uses Authorization Code Grant (`code`) with PKCE — never `implicit` grant.
- [ ] Callback/logout URLs use `https://` in `staging` and `prod`.
- [ ] Backend validates JWT signature via Cognito JWKS (`RS256` only), `iss`, `exp`, `nbf`, `token_use`, and `client_id`/`aud`.
- [ ] Signature verifier fails closed if `cryptography`/`PyJWT` is missing.
- [ ] Authorization derives roles strictly from verified `cognito:groups` claims — never from user-supplied request body fields.
- [ ] Students can view only `published` questions and cannot publish or modify drafts.

## CloudWatch Logging & Data Privacy
- [ ] Log group retention is explicitly configured (`7` days in `dev`).
- [ ] Logs exclude passwords, JWTs, Bearer headers, AWS keys, secret keys, API keys, exam paper text, prompts, raw AI responses, and sensitive PII.
- [ ] Authentication failures emit `auth_failure` structured events without tokens.
- [ ] AI errors emit `ai_invocation_error` events without prompt/response text.
- [ ] Response times are measured and logged safely.

## Amazon Bedrock & Cost Control
- [ ] Bedrock policy restricts `bedrock:InvokeModel` to **one** approved model/inference-profile ARN in **one** approved region.
- [ ] `bedrock_client.py` enforces the same single-model allow-list in application code.
- [ ] Cost estimates use actual regional pricing rates (never invented figures).
- [ ] AWS Budget template defines alerts at 50% actual, 80% actual, and 100% forecasted cost.
- [ ] Budget deployment is verified in AWS before claiming alerts are active.
- [ ] AWS Free Plan credits/usage are monitored; Cognito Advanced Security and other paid add-ons remain disabled.
