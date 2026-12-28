# Exam-Pattern Infrastructure Setup & Deployment Guide

> **Safety notice:** Do not deploy stacks until the team confirms the target AWS account, agreed AWS region, monthly budget limit, and approved Bedrock model ID/ARN.

## 1. Prerequisites

- Individual AWS IAM identity (never use the AWS root account for daily work)
- MFA enabled on both the root account and your individual IAM user
- AWS CLI v2 (`aws --version`)
- Python 3.11+ (`python --version`)
- Optional local validation tools: `pip install -r infra/requirements.txt` (includes `cfn-lint`, `pytest`, `PyJWT[crypto]`, `boto3`)

## 2. Configure Local Environment

1. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
2. Verify `.env` is ignored by Git (must print a `.gitignore` match):
   ```bash
   git check-ignore -v .env
   ```
3. Configure your named AWS CLI profile (never hardcode keys in repository files):
   ```bash
   aws configure --profile exam-pattern-dev
   export AWS_PROFILE=exam-pattern-dev
   export AWS_REGION=<agreed-aws-region>
   aws sts get-caller-identity
   ```
4. For production/elevated roles, prefer AWS IAM Identity Center (SSO) or short-lived temporary credentials over long-lived access keys.

## 3. Validate Templates Before Deploying

```bash
# Static lint (if cfn-lint is installed)
cfn-lint infra/template.yaml infra/budgets/budget-template.yaml infra/bedrock/bedrock-policy.yaml infra/iam/iam-roles.yaml infra/cloudwatch/logging-monitoring.yaml

# Server-side CloudFormation syntax validation (requires AWS credentials)
aws cloudformation validate-template --template-body file://infra/template.yaml
aws cloudformation validate-template --template-body file://infra/budgets/budget-template.yaml
aws cloudformation validate-template --template-body file://infra/bedrock/bedrock-policy.yaml
aws cloudformation validate-template --template-body file://infra/iam/iam-roles.yaml
aws cloudformation validate-template --template-body file://infra/cloudwatch/logging-monitoring.yaml
```

## 4. Deploy Stacks in Order

### Step 1 — Core Authentication & Log Group (`infra/template.yaml`)
```bash
aws cloudformation deploy \
  --region "$AWS_REGION" \
  --template-file infra/template.yaml \
  --stack-name exam-pattern-dev-core \
  --parameter-overrides \
    Environment=dev \
    CallbackURL=http://localhost:5173/callback \
    LogoutURL=http://localhost:5173/logout \
    LogRetentionInDays=7
```

Retrieve outputs and paste into your local `.env`:
```bash
aws cloudformation describe-stacks \
  --region "$AWS_REGION" \
  --stack-name exam-pattern-dev-core \
  --query "Stacks[0].Outputs" \
  --output table
```

### Step 2 — Monthly Cost Budget (`infra/budgets/budget-template.yaml`)
```bash
aws cloudformation deploy \
  --region us-east-1 \
  --template-file infra/budgets/budget-template.yaml \
  --stack-name exam-pattern-dev-budget \
  --parameter-overrides \
    Environment=dev \
    MonthlyBudget="$AWS_BUDGET_MONTHLY_USD" \
    AlertEmail="$AWS_BUDGET_ALERT_EMAIL"
```

### Step 3 — CloudWatch Metric Filters & Optional Alarms (`infra/cloudwatch/logging-monitoring.yaml`)
```bash
aws cloudformation deploy \
  --region "$AWS_REGION" \
  --template-file infra/cloudwatch/logging-monitoring.yaml \
  --stack-name exam-pattern-dev-monitoring \
  --parameter-overrides \
    Environment=dev \
    ApplicationLogGroupName=/exam-pattern/dev/application \
    EnableAlarms=false
```

### Step 4 — Restricted Bedrock Policy (`infra/bedrock/bedrock-policy.yaml`)
Deploy **only after** the team confirms one approved model ARN and region:
```bash
aws cloudformation deploy \
  --region "$AWS_REGION" \
  --template-file infra/bedrock/bedrock-policy.yaml \
  --stack-name exam-pattern-dev-bedrock-policy \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
    Environment=dev \
    BedrockRegion="$BEDROCK_REGION" \
    SelectedModelArn="$BEDROCK_MODEL_ARN"
```

### Step 5 — Least-Privilege IAM Roles (`infra/iam/iam-roles.yaml`)
Confirm exact DynamoDB table names and S3 bucket name with Role 2 first:
```bash
aws cloudformation deploy \
  --region "$AWS_REGION" \
  --template-file infra/iam/iam-roles.yaml \
  --stack-name exam-pattern-dev-iam \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
    Environment=dev \
    CoursesTableName="$COURSES_TABLE" \
    MembershipsTableName="$MEMBERSHIPS_TABLE" \
    PapersTableName="$PAPERS_TABLE" \
    QuestionsTableName="$QUESTIONS_TABLE" \
    PapersBucketName="$PAPERS_BUCKET" \
    ApplicationLogGroupName=/exam-pattern/dev/application \
    BedrockRegion="$BEDROCK_REGION" \
    SelectedModelArn="$BEDROCK_MODEL_ARN" \
    EnableTextractPermissions=false
```

## 5. Post-Deployment Verification

- Confirm all 4 Cognito groups (`Admin`, `Instructor`, `Tutor`, `Student`) exist:
  ```bash
  aws cognito-idp list-groups --user-pool-id "$COGNITO_USER_POOL_ID" --region "$AWS_REGION"
  ```
- Confirm budget appears in AWS Budgets.
- Run the harmless Bedrock smoke test described in [`infra/bedrock/bedrock-guide.md`](../bedrock/bedrock-guide.md).
- Create synthetic dev users only (see [`infra/auth/auth-guide.md`](../auth/auth-guide.md)).

## 6. Environment Separation (`dev`, `staging`, `prod`)

- Always deploy separate stacks per environment (`exam-pattern-dev-*`, `exam-pattern-staging-*`, `exam-pattern-prod-*`).
- Use `https://` URLs for `CallbackURL` and `LogoutURL` in `staging` and `prod`.
- `prod` automatically enables Cognito `DeletionProtection: ACTIVE` and `AllowAdminCreateUserOnly: true`.
