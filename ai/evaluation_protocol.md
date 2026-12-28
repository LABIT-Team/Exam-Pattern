# Comparative evaluation protocol

## Objective

Compare the quality, coverage, reliability and inference requirements of the
four syllabus classification methods using a common synthetic examination
dataset. Distinguish actual deterministic retrieval measurements, scripted
software verification and observations from real model inference.

## Methods

| Method | Classification strategy | Maximum requests per eligible question |
| --- | --- | ---: |
| A | Baseline instruction, complete syllabus | 1 |
| B | Structured labeling policy and development examples, complete syllabus | 1 |
| C | Structured labeling policy and BM25 candidate retrieval | 1 |
| D | Bounded VERITAS retrieval, contrastive verification and conditional adjudication | 3 |

## Dataset and experimental controls

The synthetic evaluation fixture contains 30 questions: 12 straightforward,
six ambiguous, five multi-topic, four out-of-syllabus, and three poorly
formatted. Twenty have a provisional assigned topic and ten have a
provisional null label. The six development examples remain separate.
The versioned glossary was prepared for development before this retrieval
experiment. No evaluation labels are used for retrieval ranking or the model
prompts. Labels remain provisional pending independent reviewer agreement.

For live inference, compare all methods on the identical selected question
IDs using the same model, syllabus version, token limit and input screening.
B, C and D use the same development examples. C and D use the same candidate
limit. Method D additionally has conditional glossary expansion and
verification; therefore differences between C and D cannot be attributed to
verification alone. The evaluation fixture contains already identified
question text; it measures classification, not extraction accuracy.
Record the selected case window, model ID, inference provenance and
configuration. A small initial window is a connectivity/diagnostic run,
not a representative sample of the entire dataset. Do not report its
results as full-dataset measurements.

## Metrics

- Retrieval recall@k: proportion of assigned-topic cases whose expected
  topic occurs among the first k candidates. Null-label cases are excluded
  from this denominator; their positive/no-match outcomes are reported
  separately.
- Exact-label accuracy: correctly assigned topics and valid correct
  abstentions divided by all evaluated questions. Invalid model output,
  incomplete decisions and budget failures are not credited as correct
  abstentions merely because their final topic is null.
- Coverage: accepted non-null labels divided by all cases.
- Assigned accuracy: correct accepted labels divided by accepted labels,
  reported as undefined if there are no accepted labels.
- Labeled-case accuracy and null-label recall: correctness separately on
  assigned-topic and null-label cases. Record errors by category.
- Additional review flag agreement, model calls, observed token usage,
  model latency, and elapsed execution time.
- Estimated model usage cost, only when verified model rates are supplied:
  (input tokens × input USD per million + output tokens × output USD per
  million) / 1,000,000. This is an estimate, not the AWS bill. Missing
  usage data remains unknown rather than being imputed as zero.

All draft labels require instructor approval irrespective of the additional
review flag. Scripted model responses are not eligible for live accuracy,
latency or cost estimates.

## Offline retrieval experiment

From the repository root:

```bash
python -m ai.evaluation --dataset ai/fixtures/ground_truth.json --syllabus ai/fixtures/syllabus.json --development-examples ai/fixtures/prompt_dev_examples.json --aliases ai/fixtures/veritas_aliases.json --output ai/results/evaluation_retrieval.json
```

Observed candidate retrieval results for the current fixtures at k = 3:

| Measurement | C: BM25 | D: adaptive retrieval stage |
| --- | ---: | ---: |
| Assigned-topic questions | 20 | 20 |
| Correct top candidate | 18 | 18 |
| Correct topic in top three | 19 | 19 |
| Recall@1 | 0.90 | 0.90 |
| Recall@3 | 0.95 | 0.95 |
| Assigned-topic question with no match | 1 | 1 |
| Null-label cases without positive match | 6/10 | 6/10 |
| Null-label cases with positive match | 4/10 | 4/10 |
| Additional labeled cases recovered by glossary | – | 0 |

The adjacency-list question (EVAL-009) has no positive lexical match with
the current syllabus wording. The multi-topic binary-search question
(EVAL-019) ranks its expected searching topic second. Four ambiguous
questions retrieve positive lexical candidates despite having null labels,
demonstrating why candidate retrieval is not classification. The
development glossary does not recover an additional held-out case in this
experiment. These are actual deterministic retrieval results, not LLM
classification results or evidence of a VERITAS accuracy advantage.

## Live comparative run

The evaluator defaults to offline retrieval. Live evaluation requires
`--live`, `--max-cases` (one to four) and `--max-calls`, with six calls
reserved per requested case and an absolute cap of 24 per invocation.
`--start-case` selects a one-based contiguous window. For example, after
Bedrock access is confirmed, a one-case comparison can reserve six calls:

```bash
python -m ai.evaluation --dataset ai/fixtures/ground_truth.json --syllabus ai/fixtures/syllabus.json --development-examples ai/fixtures/prompt_dev_examples.json --aliases ai/fixtures/veritas_aliases.json --live --start-case 1 --max-cases 1 --max-calls 6 --profile PROFILE --region eu-north-1 --model-id eu.amazon.nova-micro-v1:0 --output ai/results/evaluation_live_case01.json
```

Use both optional `--input-usd-per-million` and
`--output-usd-per-million` only with verified applicable rates. Keep
separate output paths for distinct case windows. The harness does not
automatically rerun failed requests, silently replace live inference
with mocks, or combine partial windows into an unverified aggregate.
A failed run can have consumed token usage before terminating without a
new result; verify the command exit status before reading a prior file.

## Limitations

The dataset is small, synthetic and provisionally labeled. It is not
representative of all courses or examination formatting. Lexical candidate
recall is neither classification accuracy nor measured resistance to
prompt injection. A verifier can agree on an incorrect classification.
Successful live model inference, live comparison and production
integration remain pending.

## Additional robustness experiments

The [robustness protocol](robustness_protocol.md) specifies isolated
synthetic prompt-injection comparisons and repeated identical-input
decisions. Its default offline planner executes no models; live
measurements require explicit configuration and verified inference access.
