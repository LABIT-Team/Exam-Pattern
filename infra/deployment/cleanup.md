# Exam-Pattern Infrastructure Cleanup Guide

> **Caution:** Never delete `staging` or `prod` stacks, or shared team resources, without explicit team approval.

## 1. Delete Stacks in Reverse Dependency Order

Delete dependent stacks before deleting the core stack:

```bash
export AWS_REGION=<agreed-aws-region>

# 1. IAM roles
aws cloudformation delete-stack --region "$AWS_REGION" --stack-name exam-pattern-dev-iam
aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name exam-pattern-dev-iam

# 2. Bedrock managed policy (detach from any custom roles/users first if attached manually)
aws cloudformation delete-stack --region "$AWS_REGION" --stack-name exam-pattern-dev-bedrock-policy
aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name exam-pattern-dev-bedrock-policy

# 3. CloudWatch metric filters & optional alarms
aws cloudformation delete-stack --region "$AWS_REGION" --stack-name exam-pattern-dev-monitoring
aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name exam-pattern-dev-monitoring

# 4. Core Cognito & Log Group stack
aws cloudformation delete-stack --region "$AWS_REGION" --stack-name exam-pattern-dev-core
aws cloudformation wait stack-delete-complete --region "$AWS_REGION" --stack-name exam-pattern-dev-core

# 5. Optional: delete dev budget stack (only if no longer needed)
aws cloudformation delete-stack --region us-east-1 --stack-name exam-pattern-dev-budget
aws cloudformation wait stack-delete-complete --region us-east-1 --stack-name exam-pattern-dev-budget
```

## 2. Production Deletion Protection Note

In `infra/template.yaml`, `prod` enables Cognito `DeletionProtection: ACTIVE`. Deleting a `prod` User Pool requires intentionally disabling deletion protection first after team sign-off and backup.

## 3. Verify No Leftover Billable Resources

1. Check CloudFormation stacks:
   ```bash
   aws cloudformation list-stacks --region "$AWS_REGION" --stack-status-filter CREATE_COMPLETE UPDATE_COMPLETE
   ```
2. Check Cognito User Pools:
   ```bash
   aws cognito-idp list-user-pools --max-results 20 --region "$AWS_REGION"
   ```
3. Check CloudWatch log groups:
   ```bash
   aws logs describe-log-groups --log-group-name-prefix /exam-pattern/ --region "$AWS_REGION"
   ```
4. Check AWS Billing / Free Plan credits in the AWS Console 24 hours after cleanup.

## 4. Clean Up Local Secrets

- Remove temporary test tokens or credentials from shell history/session variables (`unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN SYNTHETIC_TEMP_PASSWORD`).
- Do **not** commit `.env` or any local parameter overrides.
