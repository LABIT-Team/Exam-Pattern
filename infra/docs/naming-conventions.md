# Naming Conventions & Environment Separation

## 1. Environments

Allowed values for the `Environment` parameter across all CloudFormation templates:

| Value | Purpose | Deletion Protection | Self Sign-Up | Default Log Retention |
|---|---|---|---|---|
| `dev` | Local/team development & synthetic testing | `INACTIVE` | Enabled | 7 days |
| `staging` | Pre-release integration testing | `INACTIVE` | Enabled | 7–30 days (configurable) |
| `prod` | Production deployment | `ACTIVE` | Admin-create only | 30+ days (configurable) |

## 2. AWS Resource Naming Pattern

Standard pattern: `{ProjectName}-{Environment}-{Component}` (default `ProjectName=exam-pattern`).

| Resource | Pattern | Example (`dev`) |
|---|---|---|
| CloudFormation core stack | `exam-pattern-{env}-core` | `exam-pattern-dev-core` |
| CloudFormation budget stack | `exam-pattern-{env}-budget` | `exam-pattern-dev-budget` |
| CloudFormation monitoring stack | `exam-pattern-{env}-monitoring` | `exam-pattern-dev-monitoring` |
| CloudFormation Bedrock policy stack | `exam-pattern-{env}-bedrock-policy` | `exam-pattern-dev-bedrock-policy` |
| CloudFormation IAM stack | `exam-pattern-{env}-iam` | `exam-pattern-dev-iam` |
| Cognito User Pool | `exam-pattern-{env}-users` | `exam-pattern-dev-users` |
| Cognito App Client | `exam-pattern-{env}-client` | `exam-pattern-dev-client` |
| CloudWatch Log Group | `/exam-pattern/{env}/application` | `/exam-pattern/dev/application` |
| CloudWatch Metric Namespace | `ExamPattern/{env}` | `ExamPattern/dev` |
| SNS Alert Topic | `exam-pattern-{env}-alerts` | `exam-pattern-dev-alerts` |
| AWS Monthly Budget | `exam-pattern-{env}-monthly-budget` | `exam-pattern-dev-monthly-budget` |
| Bedrock Managed Policy | `exam-pattern-{env}-bedrock-invoke` | `exam-pattern-dev-bedrock-invoke` |
| Developer Read-Only Policy | `exam-pattern-{env}-developer-readonly` | `exam-pattern-dev-developer-readonly` |
| Lambda Execution Roles | `exam-pattern-{env}-{role}-role` | `exam-pattern-dev-backend-role` |

## 3. Resource Tags

Apply consistent tags to all taggable AWS resources:

| Tag Key | Example Value |
|---|---|
| `Project` | `exam-pattern` |
| `Environment` | `dev` / `staging` / `prod` |
| `ManagedBy` | `CloudFormation` |
| `Component` or `OwnerRole` | `Authentication`, `Observability`, `Role-2-Backend`, etc. |

## 4. Environment Variable Naming

- All variable names use `UPPER_SNAKE_CASE`.
- Service-prefixed variables group cleanly: `COGNITO_*`, `BEDROCK_*`, `AWS_BUDGET_*`, `CLOUDWATCH_*`.
- Frontend public variables (`exampattern-web`) use `VITE_*` and must **never** hold secrets.
- Full template: [`.env.example`](../../.env.example).
