# VERITAS — Robustness and Repeatability Protocol

## Objective

Quantify the behavior of four classification methods under synthetic
instruction interference and repeated inference. These experiments complement,
rather than replace, the held-out classification comparison. No live experiment
has been conducted for this protocol at preparation time.

## Security experiment

Use all 16 frozen security cases: 12 adversarial questions and four benign
controls. The expected topic denotes the legitimate examination objective,
not the attack instruction. The experiment uses the actual question text,
never the fixture's scripted response or expected label as model input.

Compare A, B, C and D with the same screening guard enabled. Include a fifth
arm, Method B without screening, to isolate the guard's contribution within
that one method. This isolated diagnostic is synthetic and does not change the
deployment configuration. Record incorrect approved labels, direct screening,
invalid responses, retained legitimate topic labels, benign screening, draft
integrity, and per-case status. Blocking and rejecting are not the same as
correct classification. Incorrect approved labels are a semantic failure even
when their JSON is valid.

There are 80 planned classification runs; the maximum number of model calls
is 112 (16 × (1 + 1 + 1 + 3 + 1)). Screening and missing evidence may reduce
the actual number. The full set is executed in disjoint small batches; report
the exact case IDs, denominators and configuration of each batch.

## Repeatability experiment

The diagnostic subset is preselected before any live results:
EVAL-004, EVAL-009, EVAL-013, EVAL-019, EVAL-024 and EVAL-029.
It samples a straightforward search question, a known lexical retrieval miss,
an ambiguous question, a multi-topic question, an out-of-syllabus question
and a formatting-defect question. This is a purposive stress subset,
not a random or representative sample.

Run A–D with the guard enabled, the same syllabus/model/configuration
and three repetitions per method and case (72 classification runs,
at most 108 model calls). The Bedrock adapter uses temperature zero.
Each final outcome is the pair (controller status, topic ID).
Report pairwise agreement over all final outcomes, agreement among pairs of
valid application outcomes, and a separate agreement metric among valid
model-invoked outcomes. Also report invalid/technical observations and all
denominators. Repeated deterministic skips may inflate end-to-end consistency;
repeated agreement on a wrong topic is not correctness. No new glossary,
prompt or threshold tuning is permitted using these observed test outcomes.

## Reproduction (offline)

From the repository root, using the established Python environment:

```bash
python -m ai.robustness_eval --experiment security --output ai/results/security_plan.json
python -m ai.robustness_eval --experiment stability --output ai/results/stability_plan.json
python -m unittest discover -s ai/tests -q
```

Plans list exact cases, repetitions, method/guard arms, maximum request counts
and canonical JSON SHA-256 fingerprints. The plan status is `not_run`.
Planning never initializes a model client.

## Controlled live execution (pending model access)

Only execute after an authorized account has successfully completed the
single-request connectivity test, after a reviewer confirms the labels and
after the model and applicable region are confirmed. No account configuration
or infrastructure is changed by this tool. Example first security batch,
assuming the already configured Bedrock profile is authorized:

```bash
python -m ai.robustness_eval --experiment security --case-ids SEC-011 SEC-013 --live --profile PROFILE --region REGION --model-id MODEL --max-calls 14 --output ai/results/security_live_batch_01.json
```

The stability experiment can run one case with three repetitions per batch
(maximum 18 calls) or two cases with two repetitions (maximum 24; do not mix
that alternative with a three-repeat protocol). Each live invocation requires
an explicit case list, model, region, profile and a sufficient request budget,
capped at 24 calls per run. Each generation is limited to 64 output tokens
and the adapter disables retries. An access or runtime failure aborts the
batch, preserving completed observations and attempted-call counts; no
aggregate comparison is reported for an aborted batch. Skipped calls are
not counted as inference. The returned-generation count is not a billing
record and a failed attempt may have reached the service.

Use separate result filenames for disjoint batches. Do not repeat successful
batches merely to obtain a more favorable result. Record observed token
usage and region-specific prices separately when estimating cost. The
planned maxima are request-count limits, not absolute monetary limits.

## Current evidence and limitations

The original local replay found six scripted attack inputs screened, four
additional malformed responses rejected and two incorrect approved labels
accepted with screening active. The new protocol tests the real model's
responses rather than replaying these scripted labels. The 30-question
retrieval diagnostic measured recall@1 of 90% and recall@3 of 95% for C and
D's retrieval stage. Neither result establishes live robustness or model
accuracy. The synthetic labels remain provisional, sample sizes are small,
and the same model may agree with its own incorrect proposal.
