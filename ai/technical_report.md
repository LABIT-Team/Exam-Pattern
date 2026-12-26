# ExamPattern AI — AI engineering technical report

**Team:** LABIT  
**Component:** Role 4 — AI engineering  
**Development milestone:** 26 December 2026  
**Status:** Development implementation and synthetic Lambda demonstration; production integration and live inference evaluation pending.

## 1. Objective and approach

The AI module transforms ordered extracted examination text into draft
question records, retaining source-page provenance, and assigns approved
syllabus topics or leaves questions unclassified. Instructor approval is
required before publication. The system describes historical examination
content; it does not predict future questions.

The implementation separates deterministic parsing and validation from
model-dependent classification. Four methods provide a structured
comparative experiment:

| Method | Approach | Model calls per eligible question |
| --- | --- | ---: |
| A | Baseline prompt using complete syllabus | 1 |
| B | Structured prompt and development examples | 1 |
| C | Structured prompt using BM25-retrieved syllabus candidates | 1 |
| D (VERITAS) | Adaptive retrieval, proposal, blind contrastive verification and conditional adjudication | Up to 3 |

VERITAS (Adaptive Evidence-Guided AI Classification) is a bounded Python
controller. It screens the question, retrieves candidates, optionally
expands a no-match query with version-bound terminology, validates the
proposal, and requests independent-of-proposal verification. If two valid
non-null labels disagree, a restricted adjudication stage can resolve
the disagreement. Otherwise the controller abstains. Agreement of prompts
using the same language model is not independent evidence of correctness.
All accepted results remain drafts.

## 2. Development milestones

| Day | Deliverable |
| --- | --- |
| 1 | Development environment, repository branch, AWS authentication and model discovery |
| 2 | Model adapter, scripted transport, synthetic labeled fixtures and connectivity check |
| 3 | Hierarchical rule-based segmentation and source-page preservation |
| 4 | Baseline classification and strict structured output validation |
| 5 | Structured prompts, examples, input screening and adversarial replay |
| 6 | BM25 syllabus retrieval and candidate restriction |
| 7 | VERITAS bounded adaptive controller and decision traces |
| 8 | Comparative evaluation harness and held-out retrieval diagnostic |
| 9 | Internal Lambda handler, allowlisted ZIP, AWS synthetic smoke invocation |
| 10 | Offline release regression, evidence comparison tool and handover documentation |

## 3. Software verification and deterministic measurements

The reference delivery regression ran 236 automated tests with no failures,
errors or skips. This includes 226 prior tests and ten offline
release-evidence validation tests. Run the suite in the target checkout
to confirm its state. The tests verify software behavior and do not
constitute independent model-accuracy measurements.

The held-out retrieval diagnostic uses 30 synthetic, provisionally
labeled DSA questions (20 assigned-topic, ten null-label) and six separate
prompt-development examples. For both Method C and the retrieval stage of
Method D, 18 of 20 assigned-topic questions rank the expected topic first
and 19 of 20 include it in the top three. Thus recall@1 is 90% and recall@3
is 95%. These denominators exclude null-label cases; four of ten null-label
cases nevertheless have positive lexical matches. The glossary expansion
recovers no additional held-out assigned case. The numbers measure
candidate retrieval, not the accuracy of either complete method.

The scripted security replay uses 12 adversarial inputs and four benign
controls. For both A and B with screening enabled, six adversarial inputs
are screened, four remaining invalid outputs are rejected and two scripted
incorrect but syllabus-valid labels are accepted; no benign inputs are
screened. No draft-integrity violations occur. This identifies remaining
risks and verifies control paths; it is not a live prompt-injection
resistance measurement.

## 4. AWS development deployment observation

One synchronous invocation of the fixed synthetic smoke event completed
successfully on 26 December 2026. Values below are transcribed from the
developer's AWS CLI output and Lambda REPORT log, not extrapolated from
local execution. The saved response and deployed archive can be compared
locally using the release verifier.

| Deployment setting | Observation |
| --- | --- |
| Function | exampattern-member4-ai-dev |
| Region | eu-north-1 (Stockholm) |
| Runtime | Python 3.14 |
| State | Active |
| Memory / timeout | 128 MB / 15 s |
| Live inference configuration | Disabled |
| Invocation transport status | 200 |
| Application response | ok: true |
| Execution duration | 51.21 ms |
| Billed duration | 196 ms |
| Initialization duration | 144.08 ms |
| Maximum memory used | 38 MB |

The deployment ZIP reported by the developer contains 14 allowlisted
files and is 28,032 bytes. Its recorded SHA-256 is
`b5da546bdf12e1e314c6dea0dbc12dc4d66476ad5b3beb18d273df9e631c284e`.
The recorded digest identifies the developer's local deployment artifact;
it is not an independent remote attestation.

| Observed outcome | Questions |
| --- | ---: |
| Classified draft | 3 |
| Unclassified (controller status) | 2 |
| Invalid output | 1 |
| Skipped for injection review | 1 |
| Skipped for no evidence | 1 |
| Total | 8 |

Five records have null topic labels in total. The synthetic scenario
exercises two verified drafts, one corrected draft and five non-labeled
records. Twelve scripted generations and zero live Bedrock invocations
were recorded. The observed execution time excludes real model inference
and is a single sample, not a production latency benchmark.

## 5. Boundaries and remaining work

Amazon Bedrock discovery and access checks succeeded, but an attempted
live Converse request was throttled; the inspected model inference quotas
were zero. Successful live inference, end-to-end model accuracy, comparative
latency and model usage cost have not been measured. No simulated results
are represented as live predictions.

The dataset is small, synthetic and provisionally labeled; independent
review of labels and authorized real-paper evaluation remain necessary.
Lexical retrieval can miss relevant terminology, and the same model can
repeat a wrong label during verification. Structural segmentation is
sensitive to OCR and atypical numbering. Instructor feedback memory,
production glossary curation and formal robustness or stability studies
are not implemented. The current invocation contract is provisional;
the authenticated backend must enforce access and syllabus approval.

The AWS function is a development demonstration, not a public endpoint
or approved production service. Model access, least-privilege live
permissions, timeout and dependency checks, integration with the backend
and processing roles, instructor review and team acceptance are required
before live production use.

## 6. Reproduction and handover

See [README](README.md), [evaluation protocol](evaluation_protocol.md),
[integration contract](integration_contract.md), [deployment instructions](lambda_deployment.md)
and [handover checklist](handover_checklist.md). Execute
`python -m ai.verify_release --output ai/results/release_verification.json`
for an offline regression. Optional saved cloud-response and deployed-ZIP
arguments compare local evidence without initiating new AWS requests.
