# Authentication Configuration

Authentication Provider: Amazon Cognito

## User Groups
- Student
- Tutor
- Instructor
- Admin

## Authentication Flow
1. User enters email and password.
2. Cognito validates credentials.
3. Cognito generates JWT tokens.
4. Backend validates the access token.
5. Backend checks user permissions.

## Security
- Reject invalid tokens.
- Reject expired tokens.
- Enforce role-based authorization.