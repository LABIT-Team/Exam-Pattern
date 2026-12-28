# Role Matrix Reference

The single source of truth for the Exam-Pattern Role & Permission Matrix (both Cognito application RBAC groups and AWS IAM human/service roles) is maintained at:

- [`infra/iam/role-matrix.md`](../iam/role-matrix.md)

Keeping a single matrix avoids drift between IAM policy definitions and documentation. See that file for:

1. Application RBAC Matrix (`Student`, `Tutor`, `Instructor`, `Admin`) aligned with `infra/auth/cognito_jwt_validator.py` and `backend/src/services/publishing.py`.
2. AWS IAM Role Matrix covering individual human developer identities and Roles 2, 3, 4, and 6 execution roles defined in `infra/iam/iam-roles.yaml`.
3. Pending coordination sign-offs across Roles 2–6.
