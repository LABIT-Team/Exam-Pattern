# AI Engineering (Role 4)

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
| `ai/classifier.py` | Single-pass syllabus classification (Methods A, B, C), strict output validation |
| `ai/prompting.py` | Structured prompt construction, development examples, and optional input screening |
| `ai/security_eval.py` | Local replay of synthetic security boundary probes |
| `ai/retrieval.py` | Deterministic BM25 retrieval over versioned syllabus topics |
| `ai/retrieval_eval.py` | Development-set retrieval diagnostic |
| `ai/veritas.py` | Bounded adaptive evidence-guided agent controller (Method D) |
| `ai/evaluation.py` | Held-out retrieval metrics and bounded live comparison across Methods A–D |
| `ai/lambda_handler.py` | Internal Lambda invocation and controlled smoke pipeline |
| `ai/build_lambda.py` | Allowlisted reproducible Lambda ZIP builder |
| `ai/verify_release.py` | Offline regression and saved deployment-evidence comparison |
| `ai/bedrock_client.py` | Configurable Amazon Bedrock Converse adapter |
| `ai/mock_client.py` | Deterministic local test double |
| `ai/demo_inference.py` | Controlled connectivity and structured-output smoke test |
| `ai/fixtures/` | Synthetic syllabus, development examples, and evaluation data |
| `ai/tests/` | Adapter, fixture, segmentation, classification, prompt-security, retrieval, adaptive controller, evaluation, and Lambda handler tests |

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

The regression suite contains 226 tests: nine adapter and fixture tests,
23 segmentation tests, 36 classification and validation tests, 35 prompt
engineering and security replay tests, 33 retrieval and evidence
classification tests, 34 adaptive controller tests, 25 comparative
evaluation tests, and 31 Lambda handler and deployment-package tests.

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

## Evidence-guided retrieval (Method C)

Method C retrieves syllabus topic candidates before classification. The local
index uses BM25 lexical relevance with deterministic normalization, unique
query terms, and a topic-name weight of two. The index is built solely from
the supplied syllabus topic names and descriptions, never from evaluation
labels or examples. Only positive-overlap candidates are returned, ranked by
full-precision score with deterministic topic-ID tie-breaking. The default
candidate limit is three (configurable with `--top-k`, from one to ten).
Scores are lexical relevance values, not probabilities, confidence estimates,
or evidence of semantic correctness.

Inspect a single query:

```bash
python -m ai.retrieval --syllabus ai/fixtures/syllabus.json --question "Explain why merge sort divides a list before combining it." --top-k 3
```

Each candidate includes its rank, approved identifier, exact syllabus text,
matched terms, score, course ID and syllabus version. The source reference
identifies the original topic fields, rather than an invented document/page
citation. Question source pages remain unchanged.

Method C retains the structured labeling policy, optional development
examples, output schema, token limit and input-screening layer. Its current
question's candidate set is restricted to retrieved topics. The validator
rejects globally approved but unretrieved topic IDs. An empty candidate set
causes abstention and additional review without a model invocation. The
selected evidence reference is recorded from the actual retrieved metadata;
it does not establish that the classification is correct.

Run the synthetic pipeline:

```bash
python -m ai.classifier --input ai/results/segmentation_sample.json --syllabus ai/fixtures/syllabus.json --method C --top-k 3 --development-examples ai/fixtures/prompt_dev_examples.json --guard --mock-responses ai/fixtures/sample_classification_responses.json --output ai/results/classification_C_mock.json
```

All four sample questions return their expected topic as the highest-ranked
candidate; scripted classification produces the same four draft labels.
This confirms pipeline behavior, not real model accuracy.

### Development-set retrieval diagnostic

```bash
python -m ai.retrieval_eval --syllabus ai/fixtures/syllabus.json --development-examples ai/fixtures/prompt_dev_examples.json --top-k 3 --output ai/results/retrieval_development.json
```

The six development examples contain five assigned-topic questions and one
out-of-syllabus question. On the assigned-topic questions, the actual local
retriever returns the expected topic first for four of five (recall@1 =
0.80) and within the top three for four of five (recall@3 = 0.80). The
out-of-syllabus example has no positive candidate. The Big-Theta complexity
example is a lexical miss; this demonstrates vocabulary mismatch rather
than evidence that the topic is outside the syllabus. Labels are used only
after retrieval to compute the diagnostic. These are small development-set
observations, not held-out classification accuracy. The held-out evaluation
fixture remains separate.

Lexical retrieval may miss synonyms, OCR variants and domain-specific
terminology, or include incidental concepts. Restricting candidates can
prevent unsupported choices but can also exclude the correct label. Later
adaptive verification must address such cases; a matching source reference
alone does not prove semantic support.

## VERITAS adaptive agent (Method D)

VERITAS is a bounded, explicit decision controller using the existing
segmentation, retrieval, output validation, and generation adapters.
It is implemented in Python without a separate agent framework:

1. Preserve the draft question and source page provenance; screen segmentation
   issues and model-directed text.
2. Retrieve syllabus candidates using BM25. If no candidate is found, optionally
   expand the search query once using a version-bound synthetic terminology
   glossary, then retrieve again. The original question and source syllabus
   remain unchanged. If no positive match remains, abstain without inference.
3. Request a proposal restricted to the retrieved candidates or null.
4. For a valid non-null proposal, make a blind contrastive verification request
   with reversed candidate order. It does not receive the proposal label
   and is instructed to consider the strongest alternative.
5. Accept agreement as a verified draft. If both valid non-null passes disagree,
   permit one adjudication request restricted to their two proposed topic IDs.
   Accept a matching adjudication as a correction or confirmation. Abstain on
   null, invalid output, insufficient budget, or unresolved disagreement.

This is controlled agreement under changed prompt and candidate order, not
formal causal counterfactual reasoning or independent statistical evidence.
The same model can agree on an incorrect label; all accepted labels still
require instructor approval. The word "verified" describes controller
agreement, not established ground-truth correctness.

Each question records the initial and effective retrieval results, any
applied query expansion, selected source reference, stage decisions,
candidate IDs, response validity, and available usage and latency metrics.
Model responses never modify original question text, page references, or
publication status. No free-text model reasoning is persisted. The controller
uses at most three generation calls per question and an explicit shared
request budget; an unverified proposal is not accepted when the budget
runs out. No request is retried or silently replaced after model access
failure. Previous completed calls may have incurred usage before a failure.

The glossary is a synthetic development fixture, version-bound to the
synthetic syllabus. Expansion terms must already occur in the syllabus
vocabulary. It is not an approved production glossary; synthetic aliases are
rejected for a real syllabus. Instructor feedback memory and production
terminology curation remain future work.

### Scripted controller demonstration

```bash
python -m ai.segmentation --input ai/fixtures/veritas_demo_exam.json --output ai/results/veritas_segmented.json
python -m ai.veritas --input ai/results/veritas_segmented.json --syllabus ai/fixtures/syllabus.json --development-examples ai/fixtures/prompt_dev_examples.json --aliases ai/fixtures/veritas_aliases.json --mock-responses ai/fixtures/veritas_demo_responses.json --output ai/results/veritas_mock.json
python -m unittest discover -s ai/tests -q
```

The eight synthetic questions exercise two agreement decisions (including
one actual glossary-based lexical recovery), one scripted correction,
one unresolved disagreement, one no-evidence abstention, one injection
screening decision, one invalid proposal and one model abstention.
The controller makes 12 scripted generation calls and no live requests;
three draft labels are accepted and five records remain unclassified.
The exact-match stage fixture supplies scripted responses to verify
control flow, not measured model behavior.

### Live request limits

When live model access has been established, Method D requires explicit
`--live`, `--max-questions` (one to four), and `--max-calls` (one to twelve).
To complete every stage on one eligible question, allow up to three calls.
Output remains bounded at 64 tokens per request. The CLI applies input
screening by default. A budget exhausted before verification or adjudication
leaves the question unclassified. The current evaluation is offline; live
agreement, correction accuracy, cost, latency, and robustness are pending.
The exact production data contract requires team agreement.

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

## Comparative evaluation

Run the actual deterministic retrieval diagnostic on the 30-question
synthetic held-out fixture:

```bash
python -m ai.evaluation --dataset ai/fixtures/ground_truth.json --syllabus ai/fixtures/syllabus.json --development-examples ai/fixtures/prompt_dev_examples.json --aliases ai/fixtures/veritas_aliases.json --output ai/results/evaluation_retrieval.json
```

Both Method C and the retrieval stage of Method D return the expected topic
first for 18 of 20 assigned-topic cases and within the first three for 19 of
20. The adaptive glossary recovers no additional held-out case in this
experiment. Four null-label cases nevertheless have positive lexical
matches, confirming that candidate retrieval alone cannot classify them.

The separate live evaluation path compares all four methods on exactly the
same selected questions and records accuracy, coverage, valid abstentions,
technical failures, token usage, latency, and optional cost estimates.
It requires explicit bounded request limits and rejects mock inference
provenance. Live inference results are pending. See
[comparative evaluation protocol](evaluation_protocol.md) for controls,
definitions, measured retrieval results, limitations and live run steps.

## Evaluation data

The evaluation set consists of 30 synthetic questions across six DSA syllabus
topics. Six separate development examples support prompt engineering.
Ground-truth labels are provisional pending reviewer verification.
See [labeling protocol](fixtures/labeling_rules.md).

These fixtures do not define the team's production API contract.
Application interfaces are maintained in [contracts/](../contracts/).

## Lambda integration

The internal Lambda handler, allowlisted ZIP builder, fixed synthetic smoke
event and extracted-package verification are implemented. The five core
question fields from the shared mock are preserved. Extended integration
fields and direct invocation shape are provisional pending team agreement.
The default development deployment disables live classification.

See [integration contract](integration_contract.md) and
[deployment and smoke verification](lambda_deployment.md) for event
operations, limits, deployment configuration and handover requirements.

```bash
python -m ai.lambda_handler --event ai/fixtures/lambda_smoke_event.json --output ai/results/lambda_smoke_local.json
python -m ai.build_lambda --output ai/results/veritas_lambda.zip
```

The fixed smoke test verifies controller execution with scripted responses;
it is not real Bedrock inference. A development Lambda invocation was
observed successfully on 26 December 2026 (HTTP 200, application ok,
51.21 ms execution duration, 38 MB maximum memory use, zero live model
calls). Backend integration remains pending. See the
[technical report](technical_report.md) for evidence and limitations.

## Implementation status

Deterministic segmentation, the model adapter, baseline, structured and
evidence-guided classification, strict output validation, optional input
screening, synthetic security replay, local retrieval diagnostics, and the bounded VERITAS adaptive controller
are implemented. The provisional Lambda handler and deployment package are implemented.
Production contract integration, instructor feedback memory, and execution
of comparative live-model evaluation remain pending. The development cloud
smoke invocation has succeeded using scripted responses. The comparative evaluation harness and offline
held-out retrieval diagnostic are implemented. Successful live model inference has
not yet been demonstrated. Record live test results independently of mock output.

## Release verification and handover

Run a complete offline verification from the repository root:

```bash
python -m ai.verify_release --output ai/results/release_verification.json
```

The reference regression contains 236 automated tests. The verifier also
reproduces segmentation, scripted controller behavior, deterministic
retrieval and security replay; optional arguments compare the saved cloud
payload and deployment archive with local results. No AWS service is invoked.
See the [handover checklist](handover_checklist.md) for remaining acceptance
gates and the [technical report](technical_report.md) for observed results.

## Robustness and repeatability evaluation

The additional robustness runner prepares bounded live security and repeatability
experiments. Planning is offline and produces versioned fixture fingerprints,
case selections and request upper bounds. The security comparison covers A–D
with shared screening plus a separate B-without-screening ablation. The
repeatability diagnostic distinguishes stable final outcomes from correctness
and records valid model-invoked agreement separately. Live execution remains
pending. See [robustness protocol](robustness_protocol.md) and
[benchmark review](evaluation_label_review.md). The original evaluation labels
are unchanged and remain provisional pending second-reviewer acceptance.

```bash
python -m ai.robustness_eval --experiment security --output ai/results/security_plan.json
python -m ai.robustness_eval --experiment stability --output ai/results/stability_plan.json
python -m unittest discover -s ai/tests -q
```

The extended reference suite contains 260 tests (236 Day 10 tests and 24
robustness tests). The existing deployed runtime is unchanged.

## Extraction / OCR method comparison (Role 3 handoff)

`ai/scripts/compare_report.py` and `ai/src/compare.py` compare extraction or
OCR methods on the same ground-truth page text before classification:

- **wrong characters**: Levenshtein edit distance and character error rate (CER)
- **missing lines**: ordered fuzzy line matching (labels `1.`, `(a)` must agree)
- **broken question numbers**: missing, extra, or out-of-order numbers
- **low-quality flags**: `empty_output`, `high_cer` (> 0.10), `missing_lines`,
  `broken_question_numbers`

Only pages with `quality_status == "ok"` from `processing/` (or without flags
from `compare.py`) should be classified; Role 4's `extraction_adapter.py`
accepts a complete paper only when every page is `ok`.

Run from the repository root:

```bash
python processing/scripts/run_demo.py \
    --input processing/fixtures/sample_exam_digital.pdf \
    --output processing/output/digital.json

python ai/scripts/compare_report.py \
    --expected processing/fixtures/sample_exam_expected.json \
    --result processing/output/digital.json --method pymupdf \
    --output processing/output/comparison.json
```

On the three-page synthetic fixtures: `pymupdf` produced 0 wrong characters,
0 missing lines, and no flagged pages; `tesseract` on 100-dpi gray scans
produced 32 wrong characters (CER 0.0188), 3 missing lines (the small 9 pt
`Page N of 3` footers), and flagged all 3 pages. All question text and numbers
were read. Add a second `--result <file> --method <name>` for each extra method.
`ai/tests/test_compare.py` runs with `python -m pytest ai/tests -q`.
