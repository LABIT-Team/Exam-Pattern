# Amazon Bedrock Integration Guide

## 1. Status

- **IAM policy template:** Ready ([`bedrock-policy.yaml`](./bedrock-policy.yaml)) — restricts `bedrock:InvokeModel` to one exact model/inference-profile ARN in one approved region via `aws:RequestedRegion`.
- **Client wrapper & telemetry:** Ready ([`bedrock_client.py`](./bedrock_client.py)) — enforces single-model allow-list, measures input/output tokens and latency, redacts prompts/outputs from CloudWatch logs, and computes cost only from explicit regional pricing rates.
- **Live AWS Bedrock invocation:** **PENDING** — requires team agreement on AWS region, approved model ID/ARN, verified Bedrock model access in the AWS account, and live credentials (`boto3`).

> Do not assume model access or invent token usage/cost figures before running the live smoke test against the approved account and region.

## 2. Team Decisions Required Before Live Invocation

1. **Approved AWS region** (e.g., verify model availability in the team's chosen region).
2. **Single approved model ID & exact ARN** (e.g., lightweight low-cost foundation model or cross-region inference profile).
3. **Model access enabled** in Amazon Bedrock console (and check AWS Free Plan eligibility/credits).
4. **Actual per-1K-token pricing** from the official AWS Bedrock pricing page for that exact model and region (`BEDROCK_INPUT_COST_PER_1K_USD`, `BEDROCK_OUTPUT_COST_PER_1K_USD`).

## 3. Cost Estimation Formula

```text
estimated_cost_usd =
    (input_tokens / 1000) * input_cost_per_1k_usd
  + (output_tokens / 1000) * output_cost_per_1k_usd
```

When pricing rates are not configured in `.env`, `bedrock_client.py` returns `estimated_cost_usd = None` and `pricing_status = "rate_not_configured"` instead of guessing.

## 4. Safe Harmless Smoke Test (Run After Live Access Is Approved)

1. Export `BEDROCK_REGION`, `BEDROCK_MODEL_ID`, `BEDROCK_INPUT_COST_PER_1K_USD`, and `BEDROCK_OUTPUT_COST_PER_1K_USD` in your local `.env` (never committed).
2. Verify `aws sts get-caller-identity` returns your individual IAM identity.
3. Run:

```python
from infra.bedrock import BedrockConfig, RestrictedBedrockClient, run_harmless_smoke_test
from infra.cloudwatch import SecureLogger

logger = SecureLogger(service="bedrock-smoke-test")
client = RestrictedBedrockClient(BedrockConfig.from_env(), logger=logger)
result = run_harmless_smoke_test(client)
print({
    "model_id": result.model_id,
    "input_tokens": result.input_tokens,
    "output_tokens": result.output_tokens,
    "latency_ms": result.latency_ms,
    "estimated_cost_usd": result.estimated_cost_usd,
    "pricing_status": result.pricing_status,
})
```

4. Record the actual measured values in [`infra/docs/test-results.md`](../docs/test-results.md).
5. **Never** run smoke tests using real exam papers or student data.
