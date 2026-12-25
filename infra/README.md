# Exam-Pattern AWS Infrastructure

Secure, repeatable, low-cost AWS infrastructure foundation for **ExamPattern AI** (Role 1: Cloud & Security).

## AWS Services

| Service | Purpose | Location |
|---|---|---|
| Amazon Cognito | User Pool, public PKCE/SRP App Client, 4 RBAC groups (`Admin`, `Instructor`, `Tutor`, `Student`), JWT validation | [`template.yaml`](./template.yaml), [`auth/`](./auth/) |
| AWS IAM | Least-privilege human read-only policy & separate Lambda execution roles for Roles 2, 3, 4, and 6 | [`iam/iam-roles.yaml`](./iam/iam-roles.yaml), [`iam/role-matrix.md`](./iam/role-matrix.md) |
| AWS Budgets | Configurable monthly cost budget with alerts at 50% actual, 80% actual, and 100% forecasted | [`budgets/budget-template.yaml`](./budgets/budget-template.yaml), [`budgets/cost-monitoring.md`](./budgets/cost-monitoring.md) |
| Amazon CloudWatch | Application log group (7-day default retention), metric filters, optional alarms, redacted JSON logger | [`template.yaml`](./template.yaml), [`cloudwatch/`](./cloudwatch/) |
| Amazon Bedrock | Single-model IAM invocation policy + allow-listed client wrapper with token/latency/cost telemetry | [`bedrock/bedrock-policy.yaml`](./bedrock/bedrock-policy.yaml), [`bedrock/bedrock_client.py`](./bedrock/bedrock_client.py) |
| AWS CloudFormation | Repeatable, parameterized, multi-environment (`dev`, `staging`, `prod`) deployment | All `.yaml` templates |

## Directory Structure

```text
infra/
├── README.md
├── requirements.txt
├── template.yaml                  # Core stack: Cognito + Groups + App Client + Log Group
├── auth/
│   ├── __init__.py
│   ├── cognito_jwt_validator.py   # RS256 JWKS JWT validator & RBAC helpers
│   ├── test_fixtures.json         # Safe synthetic user fixtures (no real credentials)
│   └── auth-guide.md              # Registration, login, refresh, logout, MFA & integration
├── iam/
│   ├── iam-roles.yaml             # Scoped human & service execution roles
│   └── role-matrix.md             # Canonical App RBAC + AWS IAM matrix
├── budgets/
│   ├── budget-template.yaml       # 50% / 80% actual & 100% forecasted cost alerts
│   └── cost-monitoring.md         # Free Plan & budget verification guide
├── cloudwatch/
│   ├── __init__.py
│   ├── logging-monitoring.yaml    # Metric filters & optional SNS alarms
│   ├── secure_logger.py           # Structured JSON logger with secret/exam redaction
│   └── logging-guide.md           # Logging policy & integration examples
├── bedrock/
│   ├── __init__.py
│   ├── bedrock-policy.yaml        # Single-model, single-region IAM managed policy
│   ├── bedrock_client.py          # Restricted client with token/latency/cost tracking
│   └── bedrock-guide.md           # Approval checklist & safe smoke test instructions
├── deployment/
│   ├── setup.md                   # Repeatable deployment steps
│   ├── cleanup.md                 # Safe teardown & verification steps
│   └── parameters.dev.example.json
└── docs/
    ├── security-checklist.md
    ├── role-matrix.md             # Reference pointing to iam/role-matrix.md
    ├── naming-conventions.md
    ├── integration-guide.md       # Instructions for Roles 2, 3, 4, 5, and 6
    └── test-results.md            # Recorded verification results
```

## Security Principles

- Individual AWS IAM identities with MFA (never root or shared keys)
- Least privilege and strict separation of human vs. application roles
- No committed credentials, tokens, or private exam PDFs
- Server-side RS256 JWT validation failing closed if cryptographic verification is unavailable
- No passwords, JWTs, AWS keys, exam contents, or sensitive PII in logs
- Single approved Bedrock model in one approved region

## Current Deployment Status

All templates and code are **prepared locally** and statically validated. **No AWS resources have been deployed** from this branch yet. See [`deployment/setup.md`](./deployment/setup.md) and [`deployment/cleanup.md`](./deployment/cleanup.md).
