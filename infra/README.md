# Exam-Pattern AWS Infrastructure
Cloud and security configuration belongs in this directory.
## Purpose

Provides secure authentication, AWS access control,
cost monitoring, AI model access and deployment
configuration.

## AWS Services

- Amazon Cognito: Authentication
- AWS IAM: Permissions
- AWS Budgets: Cost monitoring
- Amazon CloudWatch: Logging and monitoring
- Amazon Bedrock: AI model invocation
- AWS CloudFormation: Repeatable deployment

## Authentication Groups

- Student
- Tutor
- Instructor
- Admin

## Security Requirements

- Individual AWS identities
- MFA for privileged access
- Least privilege
- No committed credentials
- Server-side token verification
- No sensitive application data in logs

## Deployment

See deployment/setup.md.

## Cleanup

See deployment/cleanup.md.