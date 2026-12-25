# Exam-Pattern Role & Permission Matrix

This document is the single source of truth separating **application RBAC (Cognito User Pool groups)** from **AWS IAM permissions (human developers and service execution roles)**.

> **Critical Rule:** Membership in a Cognito group (`Student`, `Tutor`, `Instructor`, `Admin`) only adds claims to a JWT for backend API authorization. It **never** grants AWS IAM permissions.

## 1. Application RBAC Matrix (Cognito Groups)

Aligned with the ExamPattern AI workflow (`course → syllabus → uploaded paper → extracted questions → AI topic labels → instructor review → publish → student analytics`) and `infra/auth/cognito_jwt_validator.py`.

| Application Action | Action Key | Student (4) | Tutor (3) | Instructor (2) | Admin (1) |
|---|---|---|---|---|---|
| View published questions | `view_published_questions` | Yes | Yes | Yes | Yes |
| View topic frequency analytics | `view_analytics` | Yes | Yes | Yes | Yes |
| View draft questions | `view_draft_questions` | No | Yes | Yes | Yes |
| Review / flag AI topic labels | `review_ai_labels` | No | Yes | Yes | Yes |
| Upload authorized past exam paper PDF | `upload_paper` | No | No | Yes | Yes |
| Trigger AI syllabus-topic classification | `trigger_ai_classification` | No | No | Yes | Yes |
| Approve & publish draft question | `publish_question` | No | No | Yes | Yes |
| Manage courses & syllabi | `manage_courses` | No | No | Yes | Yes |
| Manage users & Cognito group membership | `manage_users` | No | No | No | Yes |
| Manage system configuration | `manage_system_config` | No | No | No | Yes |

### Application Security Rules
- Students only see `status == "published"` questions (enforced by `backend/src/services/publishing.py`).
- AI classification results remain `draft` until an `Instructor` or `Admin` approves and publishes them.
- Tutors cannot upload papers, publish questions, or perform admin actions.
- Instructors cannot manage users or platform-wide system administrators.
- Backend endpoints must derive `actor["role"]` strictly from verified Cognito JWT `cognito:groups` claims — never from client-supplied request fields.

## 2. AWS IAM Role Matrix (Cloud Infrastructure)

Defined in [`iam-roles.yaml`](./iam-roles.yaml) and [`../bedrock/bedrock-policy.yaml`](../bedrock/bedrock-policy.yaml).

| Principal / Role | Owner | Type | Allowed AWS Actions (Least Privilege) | Resource Scope | Forbidden |
|---|---|---|---|---|---|
| Individual IAM Developer Identity (MFA required) | Team members | Human | `DeveloperReadOnlyPolicy` (scoped CloudFormation describe, CloudWatch Logs read, Cognito describe) | `exam-pattern-{env}-*` stacks and log group | Wildcard `AdministratorAccess`, sharing root keys |
| `exam-pattern-{env}-backend-role` | Role 2 (Backend & Data) | Lambda Execution Role | DynamoDB `GetItem`/`PutItem`/`UpdateItem`/`Query`/`BatchGetItem`; S3 `GetObject`/`PutObject`; CloudWatch Logs write | 4 project tables + indexes, papers bucket, `/exam-pattern/{env}/application` | `DeleteTable`, `iam:*`, Bedrock invocation, `*` resources |
| `exam-pattern-{env}-processing-role` | Role 3 (PDF Processing) | Lambda Execution Role | S3 `GetObject`/`PutObject`; DynamoDB `GetItem`/`PutItem`/`UpdateItem`/`BatchWriteItem`; CloudWatch Logs write; optional Textract (`EnableTextractPermissions=true`) | Papers bucket, papers & questions tables, app log group; Textract scoped by `aws:RequestedRegion` | Courses/memberships modification, Bedrock invocation, `iam:*` |
| `exam-pattern-{env}-ai-role` | Role 4 (AI Engineering) | Lambda Execution Role | DynamoDB `GetItem`/`Query`/`UpdateItem`; CloudWatch Logs write; `bedrock:InvokeModel` (only when `SelectedModelArn` is configured) | Courses & questions tables, app log group, **one exact approved model ARN** in `BedrockRegion` | Unapproved Bedrock models, `bedrock:*`, S3 delete, `iam:*` |
| `exam-pattern-{env}-analytics-role` | Role 6 (Analytics) | Lambda Execution Role | DynamoDB `GetItem`/`Query`/`BatchGetItem` (read-only); CloudWatch Logs write | Courses, papers, questions tables + indexes, app log group | Any write/delete to DynamoDB or S3, Bedrock invocation |

### Notes on AWS Service Constraints
- **Role 5 (Instructor Frontend / `exampattern-web`):** Runs in the user's browser and needs **no AWS IAM role or AWS credentials**. It authenticates users with Cognito (`COGNITO_CLIENT_ID`, no secret) and calls the backend API with the Bearer access token.
- **AWS Textract stateless APIs** (`DetectDocumentText`, `AnalyzeDocument`) do not support resource-level ARNs in IAM, so when `EnableTextractPermissions=true` is approved, `Resource: "*"` is constrained by `aws:RequestedRegion`.
- **Bedrock invocation** is disabled by default in `iam-roles.yaml` (`SelectedModelArn=''`) until the team approves one model ID/ARN and region.

## 3. Coordination Status

- **Role 1 (Cloud & Security):** Drafted and validated statically in CloudFormation.
- **Roles 2–4 & 6:** Pending final sign-off on exact DynamoDB table names, S3 bucket name, Textract requirement, and approved Bedrock model ID/region.
