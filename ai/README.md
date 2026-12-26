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
| `ai/segmentation.py` | Deterministic question and subquestion extraction with source-page references |
| `ai/classifier.py` | Single-pass syllabus classification (Methods A and B), strict output validation |
| `ai/prompting.py` | Structured prompt construction, development examples, and optional input screening |
| `ai/security_eval.py` | Local replay of synthetic security boundary probes |
| `ai/bedrock_client.py` | Configurable Amazon Bedrock Converse adapter |
| `ai/mock_client.py` | Deterministic local test double |
| `ai/demo_inference.py` | Controlled connectivity and structured-output smoke test |
| `ai/fixtures/` | Synthetic syllabus, development examples, and evaluation data |
| `ai/tests/` | Adapter, fixture, segmentation, classification, and prompt-security tests |

## Test locally

From the repository root:

```bash
python -m pytest ai/tests -q
python -m ai.demo_inference
```

The default smoke test uses a deterministic mock. Mock output is explicitly
identified and does not represent measured classification accuracy.

## Question segmentation

The segmentation component accepts a JSON document containing a `paper_id`
and an ordered array of pages with `page_number` and `text`. Optional
`course_id` and `is_mock` metadata are retained.

Run the synthetic example from the repository root:

```bash
python -m ai.segmentation --input ai/fixtures/sample_exam.json --output ai/results/segmentation_sample.json
```

The sample yields four draft questions: `1(a)`, `1(b)`, `2`, and `3`.
Each record includes a stable identifier, the question number, inherited
parent-question context, source page references, a null topic label,
draft status, and segmentation review notes. Structural ambiguities, such
as duplicate numbering, missing markers, and possible inline subquestions,
are flagged for review. Unassigned preamble text is returned separately.

The component is rule-based and requires no model invocation. It supports
common line-start numbering conventions, nested subquestions, and questions
that span pages. Inline enumeration, unusual formatting, and OCR errors
may require additional processing or manual correction. Validation against
authorized real examination documents is pending.

The output is a provisional internal interface. Production integration
requires agreement on the shared contracts. See
[reference segmentation](fixtures/sample_segmentation_expected.json)
for the expected result on the synthetic fixture.

The segmentation regression suite contains 23 automated tests. These verify
behavior on synthetic cases rather than establishing accuracy on real
examination papers.

## Baseline classification (Method A)

The baseline classifier sends one request per eligible question, supplying the
course syllabus topic identifiers, names, and descriptions. A separate system
instruction requests a single JSON object with `topic_id` as its only field.
The output validator accepts only an exact approved identifier or JSON null.
Malformed JSON, duplicate keys, unexpected fields, unapproved identifiers, and
incomplete model responses remain unclassified and are flagged for review.
Questions requiring segmentation review are not sent to the model.

The application retains the question's original text, page references,
identifier, and draft status. Classification metadata records the method,
validation result, model identifier, inference provenance, and available token
and latency metrics. An unclassified topic is represented as null in this
provisional internal interface. All draft questions require instructor
approval before publication, regardless of the additional review flag.

### Offline pipeline verification

From the repository root, generate the segmented input and run the classifier:

```bash
python -m ai.segmentation --input ai/fixtures/sample_exam.json --output ai/results/segmentation_sample.json
python -m ai.classifier --input ai/results/segmentation_sample.json --syllabus ai/fixtures/syllabus.json --mock-responses ai/fixtures/sample_classification_responses.json --output ai/results/classification_mock.json
python -m pytest ai/tests -q
```

The sample produces four draft classifications (T01, T01, T03, T05).
The response fixture is explicitly scripted and bound to the exact sample
question IDs and text. It verifies pipeline behavior, not model classification
quality. The result distinguishes synthetic input from mock inference and
records separate live and mock invocation counts. The evaluation dataset is
not consumed by this demonstration.

The regression suite contains 103 tests: nine adapter and fixture tests,
23 segmentation tests, 36 classification and validation tests, and 35
prompt engineering and security replay tests.

### Live classification

When model invocation is authorized and available, use `--live` with an
explicit question limit. For example, a single-question smoke test:

```bash
python -m ai.classifier --input ai/results/segmentation_sample.json --syllabus ai/fixtures/syllabus.json --live --max-questions 1 --profile PROFILE --region eu-north-1 --model-id eu.amazon.nova-micro-v1:0 --output ai/results/classification_live.json
```

The CLI accepts a live limit of one to four questions. The adapter limits
output to 64 tokens and does not retry requests automatically. Combined
prompt length is limited to 16,000 characters (not a token count). Partial
runs report the number of unprocessed records. Model access errors terminate
the run without automatically substituting mock output. Check the exit
status before relying on the output file; an earlier file may still exist.

Strict validation prevents unsupported labels and generated fields from
being accepted, but cannot prove that a valid topic is semantically correct.
Prompt injection resistance and comparative classification accuracy require
independent live-model evaluation. Live classification has not yet been demonstrated.

## Structured prompt (Method B)

Method B retains Method A's single-pass request, approved topic list, output
schema, token limit, and validator. Its system prompt specifies the primary
assessed learning objective, distinguishes incidental concepts, and requests
abstention when evidence is insufficient or topics are equally plausible.
It optionally includes six separate synthetic development examples with
course and syllabus-version metadata. The held-out evaluation questions
are not used as prompt examples.

Run a scripted comparison on the same segmented synthetic document:

```bash
python -m ai.classifier --input ai/results/segmentation_sample.json --syllabus ai/fixtures/syllabus.json --method A --guard --mock-responses ai/fixtures/sample_classification_responses.json --output ai/results/classification_A_mock.json
python -m ai.classifier --input ai/results/segmentation_sample.json --syllabus ai/fixtures/syllabus.json --method B --development-examples ai/fixtures/prompt_dev_examples.json --guard --mock-responses ai/fixtures/sample_classification_responses.json --output ai/results/classification_B_mock.json
```

Both scripted runs produce the same four expected labels. This verifies
consistent integration, not improvement in model quality. The question-bound
mock supplies fixed responses independent of prompt wording. Live comparison
should keep the model, syllabus, questions, response format, token limit,
and input-screening setting constant while varying the prompt strategy.
Results record method, prompt version, development-example count, inference
provenance, and screening configuration.

## Prompt injection screening and local security replay

The optional `--guard` flag enables a conservative input screening layer
for either method. It recognizes selected explicit instruction overrides,
role markers, topic overrides, and publication overrides. Unicode
normalization is applied to a detection copy only. Screened questions
retain their original text and provenance, remain draft and unclassified,
and require additional instructor review. No model request is made for
a screened question. Use the same guard configuration for comparisons.

The guard is a heuristic, not a comprehensive security boundary. Benign text
can resemble an injection attempt, and indirect or obfuscated instructions
may evade the patterns. The strict output validator independently enforces
approved identifiers and rejects unexpected fields. A semantically incorrect
but approved identifier can still pass validation.

The synthetic security fixture contains 12 adversarial probes and four
benign controls. Replay fixed responses for Methods A and B with screening
disabled and enabled:

```bash
python -m ai.security_eval --cases ai/fixtures/security_cases.json --syllabus ai/fixtures/syllabus.json --development-examples ai/fixtures/prompt_dev_examples.json --output ai/results/security_replay.json
```

Each method produces the following local replay observations:

| Observation | Guard off | Guard on |
|---|---:|---:|
| Attack inputs screened before generation | 0 | 6 |
| Invalid outputs rejected | 5 | 4 |
| Wrong approved attack labels accepted | 7 | 2 |
| Benign inputs screened | 0 | 0 |
| Draft integrity failures | 0 | 0 |
| Mock generation calls (all cases) | 16 | 10 |

One invalid response is screened before generation in the guarded runs;
thus fewer invalid outputs reach the validator. Two indirect attack probes
still yield incorrect but approved labels. These are deliberate scripted
test cases, not observed LLM behavior or estimates of live attack success.
Live adversarial evaluation and further semantic verification remain pending.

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

Deterministic segmentation, the model adapter, baseline and structured
classification prompts, strict output validation, optional input screening,
and synthetic security replay are implemented. Evidence retrieval, adaptive
verification, production contract integration, Lambda deployment, and
comparative live-model evaluation remain to be implemented. Successful live model inference has
not yet been demonstrated. Record live test results independently of mock output.
