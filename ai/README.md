# AI Engineering

The AI Engineering module processes extracted examination text and assigns
approved syllabus topic labels to draft questions for instructor review.

## Scope

- Question and subquestion segmentation with original page references.
- Amazon Bedrock-based syllabus classification and structured JSON output.
- Validation of topic identifiers, draft status, and review flags.
- Evaluation of segmentation, classification quality, and reliability.

## Development setup

From the repository root, create or select a Python virtual environment and
install the development dependencies:

```bash
python -m pip install -r ai/requirements-dev.txt
```

The optional AWS Common Runtime dependency supports browser-based AWS CLI
login credentials during local development.

## Current components

| File | Responsibility |
|---|---|
| `ai/bedrock_client.py` | Configurable Amazon Bedrock Converse adapter |
| `ai/mock_client.py` | Deterministic local test double |
| `ai/demo_inference.py` | Controlled connectivity and structured-output smoke test |
| `ai/fixtures/` | Synthetic syllabus, development examples, and evaluation data |
| `ai/tests/` | Adapter and fixture validation tests |

## Test locally

From the repository root:

```bash
python -m pytest ai/tests -q
python -m ai.demo_inference
```

The default smoke test uses a deterministic mock. Mock output is explicitly
identified and does not represent measured classification accuracy.

## Bedrock connectivity test

Authenticate through an approved AWS profile, then run a single live request:

```bash
python -m ai.demo_inference --live --profile PROFILE --region eu-north-1 --model-id eu.amazon.nova-micro-v1:0
```

The test sends one synthetic question, limits generated output to 64 tokens,
disables request retries, and reports JSON validity, topic correctness,
token usage, and model latency. The AWS profile, region, and model ID can also
be provided through environment configuration. Use `--output` with a local
JSON path to retain the result.

## Evaluation data

The evaluation set consists of 30 synthetic questions across six DSA syllabus
topics. Six separate development examples support prompt engineering.
Ground-truth labels are provisional pending reviewer verification.
See [labeling protocol](fixtures/labeling_rules.md).

These fixtures do not define the team's production API contract.
Application interfaces are maintained in [contracts/](../contracts/).

## Implementation status

The model adapter, mock client, smoke-test interface, and synthetic evaluation
fixtures are available. Full segmentation, the production classification
pipeline, validation, Lambda deployment, and comparative evaluation remain
to be implemented. Actual live test results must be recorded independently
of mock output.
