# AWS Cost Control & Budget Monitoring Guide

## 1. Budget Template Configuration

[`budget-template.yaml`](./budget-template.yaml) defines a monthly `COST` budget named `exam-pattern-{env}-monthly-budget` with three email alerts:

| Alert | Type | Operator | Threshold | Purpose |
|---|---|---|---|---|
| 1 | `ACTUAL` | `GREATER_THAN` | `50%` | Early warning at half of monthly budget |
| 2 | `ACTUAL` | `GREATER_THAN` | `80%` | Urgent warning before hitting the cap |
| 3 | `FORECASTED` | `GREATER_THAN` | `100%` | Predictive alert if current burn rate will exceed the monthly budget |

> **Important:** `MonthlyBudget` defaults to `10` USD only as a **configurable starting example**. Confirm the exact monthly budget threshold and recipient email with the team before deploying.

## 2. Deployment Verification Status

- **CloudFormation template:** Prepared and statically validated locally.
- **Live AWS Budget resource:** **NOT YET DEPLOYED** — no budget alert exists in AWS until the stack is deployed and verified with `aws budgets describe-budgets`.

## 3. AWS Free Plan & Student Cost Guidance

- Stay on the AWS Free Plan and monitor credits/billing daily.
- Do **not** create or join AWS Organizations.
- Do **not** enable paid add-ons without team approval:
  - Cognito Advanced Security / Threat Protection (per-MAU fee)
  - SMS MFA (per-message fee — use `SOFTWARE_TOKEN_MFA` instead)
  - Long CloudWatch log retention (default is `7` days for `dev`)
  - Always-on NAT Gateways, RDS instances, or idle EC2 instances
- **AWS Budgets pricing note:** AWS Budgets provides free allowance for basic cost budgets (check current AWS Budgets Free Tier allowance in your account before creating multiple budgets per environment).
- **Email delivery note:** After creating the budget, verify the recipient email inbox (check spam/junk) and confirm notifications work. AWS Budgets is a global billing service (typically managed via `us-east-1`).

## 4. How to Deploy

```bash
aws cloudformation deploy \
  --template-file infra/budgets/budget-template.yaml \
  --stack-name exam-pattern-dev-budget \
  --parameter-overrides \
    Environment=dev \
    MonthlyBudget="$AWS_BUDGET_MONTHLY_USD" \
    AlertEmail="$AWS_BUDGET_ALERT_EMAIL"
```

## 5. How to Verify After Deployment

```bash
aws budgets describe-budgets --account-id "$(aws sts get-caller-identity --query Account --output text)"
```

## 6. How to Adjust Thresholds

Re-run `aws cloudformation deploy` with a new `MonthlyBudget` value (in USD) or update `AlertEmail`. Do not commit personal email addresses into Git-tracked parameter files.
