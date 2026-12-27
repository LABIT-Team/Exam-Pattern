# Amazon CloudWatch Logging & Monitoring Guide

## 1. Resources

- **Core log group (`infra/template.yaml`):** `/exam-pattern/{env}/application`
- **Default retention:** `7` days (configurable via `LogRetentionInDays`, keeping dev cost minimal)
- **Metric filters & optional alarms (`infra/cloudwatch/logging-monitoring.yaml`):**
  - `AuthFailureCount` — matches `{ $.event = "auth_failure" }`
  - `AiInvocationErrorCount` — matches `{ $.event = "ai_invocation_error" }`
  - `AiLatencyMs` — extracts `$.latency_ms` from `{ $.event = "ai_invocation" && $.latency_ms = * }`
  - Optional SNS email alarms are disabled by default (`EnableAlarms=false`) to stay within student Free Plan limits.

## 2. What Must NEVER Be Logged

`secure_logger.py` automatically redacts sensitive dictionary keys and regex patterns before JSON serialization:

- Passwords, temporary passwords, and secrets
- JWTs (`access_token`, `id_token`, `refresh_token`, `Bearer` headers)
- AWS access keys (`AKIA...`, `ASIA...`), secret keys, and session tokens
- API keys, private keys, cookies, and raw credentials
- Exam paper PDF contents, extracted question text, prompts, and raw AI responses
- Sensitive personal information (emails, phone numbers, full names, addresses)

## 3. Usage Example

```python
from infra.cloudwatch import SecureLogger

logger = SecureLogger(service="backend-api")

# Authentication failure (never pass the raw JWT)
logger.log_auth_failure("invalid_signature", "signature_mismatch", request_id="req-123")

# Latency measurement
with logger.measure_response_time("publish_question", request_id="req-123"):
    ...
```

## 4. Cost Considerations

- Short retention (`7` days in `dev`, `30` days recommended in `staging`/`prod`) prevents unbounded CloudWatch storage costs.
- Default AWS-managed SSE encryption at rest is free. Customer-managed KMS keys add monthly charges and are optional for `prod` compliance.
- Avoid verbose `DEBUG` logging in `prod`.
