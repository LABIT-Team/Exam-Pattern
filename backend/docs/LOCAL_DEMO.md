# Local Demonstration (no AWS)

## 1. Run the test suite
```bash
cd backend
python -m pytest
```

## 2. Inspect pilot seed fixtures (in-memory only)
```bash
python scripts/seed_pilot_data.py
```
Shows course `C001`, approved syllabus `SYL001` with topics `T001..T003`, paper `P001`, three processing jobs, and questions `Q001..Q004` (only `Q002`, `Q003` published).

## 3. Dry-run / preflight AWS seed (no writes)
```bash
python scripts/seed_pilot_data_aws.py
python scripts/seed_pilot_data_aws.py --check-only   # requires configured table env vars; read-only
```

## 4. Run the full paper-to-publication workflow locally
```bash
python scripts/demo_workflow.py
```
This script uses in-memory fake DynamoDB tables and a local-only trusted auth fixture (`U_INSTRUCTOR_001`, `U_STUDENT_001`) to exercise:
1. `POST /papers` + duplicate rejection
2. `POST /papers/{id}/extraction` (valid v1 result, idempotent duplicate, stale-result rejection, AI eligibility filtering)
3. `PATCH /questions/{id}` (instructor correction with approved topic)
4. `POST /papers/{id}/publish` (`{"approved": true}` required)
5. `GET /courses/{id}/published-questions` (student sees published questions only)

## 5. Live AWS demonstration prerequisites (blocked by Member 1)
- Confirm Cognito/API Gateway authorizer contract and implement `common.lambda_api.extract_auth_context()`.
- Configure all seven table env vars (see `repositories/db.py`) and point `ExamPattern-Backend-Lambda` at `handlers/app.lambda_handler`.
- No AWS resources are created or modified by this demo; do not overwrite existing AWS data.
