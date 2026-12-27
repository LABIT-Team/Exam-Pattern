"""Tests for Bedrock restriction, CloudWatch redaction, CFN templates, and repo hygiene."""

from __future__ import annotations

import io
import json
import logging
import re
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from infra.bedrock import (  # noqa: E402
    BedrockConfig,
    BedrockInvocationError,
    LiveInvocationUnavailableError,
    RestrictedBedrockClient,
    UnapprovedModelError,
    calculate_estimated_cost_usd,
    run_harmless_smoke_test,
)
from infra.bedrock.bedrock_client import HARMLESS_SMOKE_TEST_PROMPT  # noqa: E402
from infra.cloudwatch import SecureLogger, sanitize_payload, sanitize_string  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers for CloudFormation YAML intrinsic tags
# ---------------------------------------------------------------------------
class CfnLoader(yaml.SafeLoader):
    """YAML SafeLoader that accepts AWS CloudFormation intrinsic function tags."""


def _cfn_tag_constructor(loader: CfnLoader, tag_suffix: str, node: yaml.Node) -> dict[str, Any]:
    if isinstance(node, yaml.ScalarNode):
        value: Any = loader.construct_scalar(node)
    elif isinstance(node, yaml.SequenceNode):
        value = loader.construct_sequence(node)
    else:
        value = loader.construct_mapping(node)
    return {f"Fn::{tag_suffix}" if tag_suffix != "Ref" else "Ref": value}


for _tag in (
    "!Ref",
    "!Sub",
    "!GetAtt",
    "!If",
    "!Equals",
    "!And",
    "!Or",
    "!Not",
    "!Join",
    "!Select",
    "!Split",
    "!Condition",
    "!FindInMap",
    "!ImportValue",
):
    CfnLoader.add_constructor(_tag, lambda loader, node, t=_tag[1:]: _cfn_tag_constructor(loader, t, node))


def _load_cfn(rel_path: str) -> dict[str, Any]:
    path = REPO_ROOT / rel_path
    data = yaml.load(path.read_text(encoding="utf-8"), Loader=CfnLoader)
    assert isinstance(data, dict)
    return data


def _capture_logger(name: str):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logger = SecureLogger(name=name, service="unit-test", environment="dev", stream_handler=handler)
    return logger, stream


# ---------------------------------------------------------------------------
# Amazon Bedrock tests
# ---------------------------------------------------------------------------
class _FakeRuntimeClient:
    def __init__(self, response_payload: dict[str, Any] | None = None, exc: Exception | None = None) -> None:
        self.response_payload = response_payload
        self.exc = exc
        self.calls: list[dict[str, Any]] = []

    def invoke_model(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        if self.exc is not None:
            raise self.exc
        return {"body": io.BytesIO(json.dumps(self.response_payload).encode("utf-8"))}


def test_bedrock_config_rejects_wildcards_and_negative_rates():
    with pytest.raises(ValueError, match="Wildcards"):
        BedrockConfig(region="us-east-1", approved_model_id="amazon.nova-*")
    with pytest.raises(ValueError, match="negative"):
        BedrockConfig(region="us-east-1", approved_model_id="test.model-v1", input_cost_per_1k_usd=-0.01)


def test_bedrock_invocation_telemetry_and_cost_calculation():
    logger, stream = _capture_logger("test.bedrock.ok")
    cfg = BedrockConfig(
        region="us-east-1",
        approved_model_id="test-approved-model-v1",
        input_cost_per_1k_usd=0.002,
        output_cost_per_1k_usd=0.006,
    )
    fake = _FakeRuntimeClient(
        response_payload={
            "output": {"message": {"content": [{"text": "OK"}]}},
            "usage": {"inputTokens": 200, "outputTokens": 50},
            "stopReason": "end_turn",
        }
    )
    client = RestrictedBedrockClient(cfg, runtime_client=fake, logger=logger)

    result = run_harmless_smoke_test(client, request_id="req-smoke-1")

    assert result.model_id == "test-approved-model-v1"
    assert result.text == "OK"
    assert result.input_tokens == 200
    assert result.output_tokens == 50
    assert result.latency_ms >= 0.0
    assert result.pricing_status == "calculated"
    # (200/1000)*0.002 + (50/1000)*0.006 = 0.0004 + 0.0003 = 0.0007
    assert result.estimated_cost_usd == pytest.approx(0.0007)
    assert HARMLESS_SMOKE_TEST_PROMPT in fake.calls[0]["body"]

    # Log line must contain telemetry event and MUST NOT contain prompt or output text.
    raw_log = stream.getvalue().strip()
    parsed = json.loads(raw_log)
    assert parsed["event"] == "ai_invocation"
    assert parsed["input_tokens"] == 200
    assert parsed["output_tokens"] == 50
    assert HARMLESS_SMOKE_TEST_PROMPT not in raw_log


def test_bedrock_does_not_invent_pricing_when_rates_unset():
    cost, status = calculate_estimated_cost_usd(
        1000,
        500,
        input_cost_per_1k_usd=None,
        output_cost_per_1k_usd=None,
    )
    assert cost is None
    assert status == "rate_not_configured"


def test_bedrock_blocks_unapproved_model():
    logger, stream = _capture_logger("test.bedrock.blocked")
    cfg = BedrockConfig(region="us-east-1", approved_model_id="test-approved-model-v1")
    fake = _FakeRuntimeClient(response_payload={})
    client = RestrictedBedrockClient(cfg, runtime_client=fake, logger=logger)

    with pytest.raises(UnapprovedModelError):
        client.invoke({"messages": []}, model_id="unapproved-expensive-model", request_id="req-99")

    assert fake.calls == []
    parsed = json.loads(stream.getvalue().strip())
    assert parsed["event"] == "ai_invocation_error"
    assert parsed["error_type"] == "UnapprovedModelError"


def test_bedrock_tracks_errors_without_leaking_exam_content():
    logger, stream = _capture_logger("test.bedrock.err")
    cfg = BedrockConfig(region="us-east-1", approved_model_id="test-approved-model-v1")
    fake = _FakeRuntimeClient(exc=RuntimeError("ThrottlingException"))
    client = RestrictedBedrockClient(cfg, runtime_client=fake, logger=logger)

    with pytest.raises(BedrockInvocationError):
        client.invoke(
            {"messages": [{"role": "user", "content": [{"text": "SECRET_EXAM_QUESTION_TEXT"}]}]},
            request_id="req-err",
        )

    raw_log = stream.getvalue().strip()
    parsed = json.loads(raw_log)
    assert parsed["event"] == "ai_invocation_error"
    assert "SECRET_EXAM_QUESTION_TEXT" not in raw_log


def test_bedrock_live_unavailable_without_boto3():
    try:
        import boto3  # noqa: F401
    except ImportError:
        logger, _ = _capture_logger("test.bedrock.noboto3")
        cfg = BedrockConfig(region="us-east-1", approved_model_id="test-approved-model-v1")
        client = RestrictedBedrockClient(cfg, logger=logger)
        with pytest.raises(LiveInvocationUnavailableError):
            run_harmless_smoke_test(client)
    else:
        pytest.skip("boto3 is installed; live invocation requires configured AWS credentials")


# ---------------------------------------------------------------------------
# CloudWatch SecureLogger tests
# ---------------------------------------------------------------------------
def test_secure_logger_redacts_secrets_jwts_keys_and_exam_text():
    fake_jwt = "eyJhbGciOiJSUzI1NiIsImtpZCI6IjEifQ.eyJzdWIiOiIxMjMifQ.signaturevalue123"
    fake_aws_key = "AKIA" + "IOSFODNN7EXAMPLE"
    logger, stream = _capture_logger("test.logger.redact")

    logger.info(
        "request_received",
        "Request with Bearer " + fake_jwt + " and key " + fake_aws_key,
        password="SuperSecretPassword!1",
        authorization=f"Bearer {fake_jwt}",
        aws_access_key_id=fake_aws_key,
        aws_secret_access_key="fake-secret-value-for-testing",
        exam_text="Confidential midterm exam question body",
        paper_content="Full PDF extraction text",
        prompt="Classify this exam question",
        email="alice@university.edu",
        nested={"refresh_token": "rt-secret", "safe_status": "ok"},
    )

    raw_output = stream.getvalue().strip()
    parsed = json.loads(raw_output)

    assert parsed["password"] == "[REDACTED]"
    assert parsed["authorization"] == "[REDACTED]"
    assert parsed["aws_access_key_id"] == "[REDACTED]"
    assert parsed["aws_secret_access_key"] == "[REDACTED]"
    assert parsed["exam_text"] == "[REDACTED]"
    assert parsed["paper_content"] == "[REDACTED]"
    assert parsed["prompt"] == "[REDACTED]"
    assert parsed["email"] == "[REDACTED]"
    assert parsed["nested"]["refresh_token"] == "[REDACTED]"
    assert parsed["nested"]["safe_status"] == "ok"

    for leaked in (
        "SuperSecretPassword!1",
        fake_jwt,
        fake_aws_key,
        "fake-secret-value-for-testing",
        "Confidential midterm exam question body",
        "Full PDF extraction text",
        "alice@university.edu",
        "rt-secret",
    ):
        assert leaked not in raw_output


def test_secure_logger_auth_failure_and_response_time():
    logger, stream = _capture_logger("test.logger.metrics")
    logger.log_auth_failure("invalid_issuer", "issuer_mismatch", request_id="req-auth-1")
    with logger.measure_response_time("publish_question", request_id="req-pub-1") as timing:
        _ = sum(range(100))

    lines = [json.loads(line) for line in stream.getvalue().strip().splitlines()]
    assert lines[0]["event"] == "auth_failure"
    assert lines[0]["error_code"] == "invalid_issuer"
    assert lines[1]["event"] == "response_time"
    assert lines[1]["operation"] == "publish_question"
    assert timing["latency_ms"] >= 0.0
    assert sanitize_string("password=mysecret") == "password=[REDACTED]"
    assert sanitize_payload({"token": "abc"}) == {"token": "[REDACTED]"}


# ---------------------------------------------------------------------------
# CloudFormation templates static validation tests
# ---------------------------------------------------------------------------
def test_core_template_structure_and_security():
    tpl = _load_cfn("infra/template.yaml")
    resources = tpl["Resources"]

    pool_props = resources["ExamPatternUserPool"]["Properties"]
    assert pool_props["AutoVerifiedAttributes"] == ["email"]
    assert pool_props["Policies"]["PasswordPolicy"]["MinimumLength"] >= 12
    assert "SOFTWARE_TOKEN_MFA" in pool_props["EnabledMfas"]

    client_props = resources["ExamPatternClient"]["Properties"]
    assert client_props["GenerateSecret"] is False
    assert client_props["EnableTokenRevocation"] is True
    assert client_props["PreventUserExistenceErrors"] == "ENABLED"
    assert client_props["CallbackURLs"] == [{"Ref": "CallbackURL"}]
    assert client_props["LogoutURLs"] == [{"Ref": "LogoutURL"}]
    assert client_props["AllowedOAuthFlows"] == ["code"]

    groups = {
        resources[name]["Properties"]["GroupName"]: resources[name]["Properties"]["Precedence"]
        for name in ("AdminGroup", "InstructorGroup", "TutorGroup", "StudentGroup")
    }
    assert groups == {"Admin": 1, "Instructor": 2, "Tutor": 3, "Student": 4}
    assert "RetentionInDays" in resources["ApplicationLogGroup"]["Properties"]


def test_budget_template_thresholds():
    tpl = _load_cfn("infra/budgets/budget-template.yaml")
    budget_props = tpl["Resources"]["ExamPatternBudget"]["Properties"]
    assert budget_props["Budget"]["BudgetType"] == "COST"
    assert budget_props["Budget"]["TimeUnit"] == "MONTHLY"

    alerts = {
        (n["Notification"]["NotificationType"], n["Notification"]["Threshold"])
        for n in budget_props["NotificationsWithSubscribers"]
    }
    assert alerts == {("ACTUAL", 50), ("ACTUAL", 80), ("FORECASTED", 100)}
    assert "MinValue" in tpl["Parameters"]["MonthlyBudget"]
    assert "AllowedPattern" in tpl["Parameters"]["AlertEmail"]


def test_bedrock_policy_template_least_privilege():
    tpl = _load_cfn("infra/bedrock/bedrock-policy.yaml")
    stmt = tpl["Resources"]["ExamPatternBedrockPolicy"]["Properties"]["PolicyDocument"]["Statement"][0]
    assert stmt["Action"] == ["bedrock:InvokeModel"]
    assert stmt["Resource"] == {"Ref": "SelectedModelArn"}
    assert stmt["Condition"]["StringEquals"]["aws:RequestedRegion"] == {"Ref": "BedrockRegion"}


def test_iam_roles_template_least_privilege():
    tpl = _load_cfn("infra/iam/iam-roles.yaml")
    resources = tpl["Resources"]
    for role_name in ("BackendExecutionRole", "ProcessingExecutionRole", "AiExecutionRole", "AnalyticsExecutionRole"):
        assert resources[role_name]["Type"] == "AWS::IAM::Role"
        for policy in resources[role_name]["Properties"]["Policies"]:
            for stmt in policy["PolicyDocument"]["Statement"]:
                if isinstance(stmt, dict) and "Fn::If" in stmt:
                    condition_name, branch = stmt["Fn::If"][0], stmt["Fn::If"][1]
                    if condition_name == "ShouldEnableTextract":
                        # Textract stateless APIs require region-constrained '*'
                        assert branch["Condition"]["StringEquals"]["aws:RequestedRegion"]
                    else:
                        assert branch["Action"] == ["bedrock:InvokeModel"]
                        assert branch["Resource"] == {"Ref": "SelectedModelArn"}
                elif isinstance(stmt, dict):
                    assert "*" not in stmt["Action"]
                    assert stmt["Resource"] != "*"


def test_cloudwatch_monitoring_template_metric_filters():
    tpl = _load_cfn("infra/cloudwatch/logging-monitoring.yaml")
    resources = tpl["Resources"]
    assert "auth_failure" in resources["AuthFailureMetricFilter"]["Properties"]["FilterPattern"]
    assert "ai_invocation_error" in resources["AiInvocationErrorMetricFilter"]["Properties"]["FilterPattern"]
    assert "latency_ms" in resources["AiLatencyMetricFilter"]["Properties"]["FilterPattern"]
    assert resources["AuthFailureAlarm"]["Condition"] == "ShouldCreateAlarms"
    assert resources["AiInvocationErrorAlarm"]["Condition"] == "ShouldCreateAlarms"
    assert resources["AiLatencyAlarm"]["Condition"] == "ShouldCreateAlarms"


# ---------------------------------------------------------------------------
# Environment & secret hygiene tests
# ---------------------------------------------------------------------------
def test_env_example_has_no_duplicates_or_secrets():
    lines = (REPO_ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    seen_keys: set[str] = set()
    allowed_defaults = {
        "ENVIRONMENT": "dev",
        "AWS_BUDGET_MONTHLY_USD": "10",
        "LOG_RETENTION_DAYS": "7",
        "LOG_LEVEL": "INFO",
    }
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, value = stripped.split("=", 1)
        assert key not in seen_keys, f"Duplicate key in .env.example: {key}"
        seen_keys.add(key)
        if key in allowed_defaults:
            assert value == allowed_defaults[key]
        else:
            assert value == "", f"Unexpected non-empty default for {key}"


def test_parameters_example_is_valid_json_without_real_emails():
    data = json.loads(
        (REPO_ROOT / "infra" / "deployment" / "parameters.dev.example.json").read_text(encoding="utf-8")
    )
    assert data["Parameters"]["Environment"] == "dev"
    assert "AlertEmail" not in data["Parameters"]


def test_no_hardcoded_aws_keys_or_private_keys_in_infra():
    key_pattern = re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")
    pem_pattern = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
    for path in (REPO_ROOT / "infra").rglob("*"):
        if path.is_file() and path.suffix in {".py", ".yaml", ".yml", ".json", ".md", ".txt"}:
            content = path.read_text(encoding="utf-8")
            assert not key_pattern.search(content), f"Possible AWS key in {path}"
            assert not pem_pattern.search(content), f"Possible private key in {path}"
