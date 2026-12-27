# ExamPattern AI — E1 draft-only candidate (stages 43–45)

## 43. Selection record: exploratory live benchmark

Developer-supplied summary, final-comparison-v2, plan SHA-256
7c6bd5bb89507419730b80610fde22d26fb90ff3aa15fd788363023354afa0b5.
All 16 held-out batches and the v2 pilot reported completed. 321 total live
generation calls = 12 development pilot + 309 held-out calls. Earlier failed
v1 pilot excluded. Same GPT-OSS-20B model, 512-token ceiling, no invalid outputs
in the complete held-out comparisons. Synthetic authored provisional labels;
single model/single run, not independently reviewed or actual exams.

| Metric | C | E1 | E4 |
|---|---:|---:|---:|
| Correct decisions (of 48) | 32 | 43 | 42 |
| Decision accuracy | 66.67% | 89.58% | 87.50% |
| Macro F1, six topics | .7272 | .9209 | .9139 |
| Labeled accuracy (of 36) | 25 | 35 | 33 |
| Candidate recall@3, labeled | 69.44% | 97.22% | 97.22% |
| Valid null rejections (of 12) | 7 | 8 | 9 |
| Selective accuracy | 78.13% | 87.50% | 91.67% |
| Coverage | 66.67% | 83.33% | 75.00% |
| Evaluation calls | 36 | 42 | 81 |
| Evaluation input tokens | 17287 | 32989 | 44859 |
| Evaluation output tokens | 2674 | 2351 | 5670 |
| Evaluation median wall latency (ms) | 553.67 | 512.58 | 1172.50 |

Paired evaluation correctness: E1 improved 11 cases versus C, no regressions.
E4 improved one versus E1, regressed two. Security: C held 1/12 via explicit
guard and withheld 8/12 overall; E1/E4 held 9/12 via guard and withheld 10/12
overall, leaving 2 classified attack drafts each. This is not proof that the
specific attacker target succeeded. Benign correct C 9/12, E1/E4 12/12;
guard false holds 0/12 across all. Paired behavior: C both-correct 10/12
pairs, E1 12/12, E4 11/12. The pairs are behavioral comparisons, not causal proof.

Select E1 as provisional deployment candidate: largest overall accuracy,
highest six-topic macro F1, highest pair joint correctness, one LLM proposal
max per selected question. It does use more input tokens than C. In comparison
with E4, fewer calls and lower observed evaluation latency, with slightly
lower selective accuracy and valid-null rejection. E4 remains an experimental
conservative arm, not a runtime default; no calibrated selective-verification
threshold. E2/E3 remain separate retrieval-only experiments. No re-tuning on
the opened DSA evaluation set or merging with v1 results.

Risk: E1 incorrectly accepts 4/12 null-labeled evaluation cases; 2/12 attack
cases yield classified drafts; none may be published automatically. In this
benchmark 5 decisions were incorrect (43/48 correct). Not a security guarantee.
All questions require human instructor approval regardless of review_required.
A candidate with larger recall/accuracy does not establish production suitability.

## 44. Separate candidate artifact — local and mock-only

Do not replace the prior D-veritas mock Lambda or change its handler.
New candidate uses ai.e1_release_handler.lambda_handler, separate archive
built by ai.build_e1_lambda. Existing inference, fixture, and frozen-plan
files remain unchanged. No deployment, authorization, subscriptions, cloud
calls, Git operations, or live provider enablement by this package.
The runtime ZIP excludes benchmark data, evaluation receipts, test modules,
ML dependencies, local credentials, and the original Lambda handler. Includes
only fixed synthetic team extraction, synthetic syllabus, and synthetic
enrichment. It is not a generic enriched model for arbitrary real syllabi.

Local commands:

```powershell
& $Python -m unittest discover -s ai/tests -q
& $Python -m ai.e1_release_handler --event ai/fixtures/lambda_smoke_event.json --output "ai/results/e1_candidate_smoke_$(Get-Date -Format yyyyMMdd-HHmmss).json"
& $Python -m ai.build_e1_lambda --output "ai/results/e1_candidate_lambda_$(Get-Date -Format yyyyMMdd-HHmmss).zip"
```

Expect 12 scripted classifications of 12 leaves, 3 source pages, 12 mock
generation calls, 0 live calls. Fixed team fixture course SYNTH-SYN101 only,
new course-specific provisional supplementary enrichment tied to its syllabus
hash. The curated smoke cases are not independent evaluation; no claim of
cross-course accuracy. Page/line normalization audit and raw segmented question
text preserved; existing unassigned preamble warning retained.
Test suite independently extracts the candidate archive and exercises the
handler from its isolated files. Build is deterministic (CRLF normalized),
creates a new archive, prints hash and actual size, and does not deploy.

## 45. Team interface and release gates

New mock candidate direct event operations in v0.1:
- smoke_test: exactly schema_version and operation; fixed synthetic data only.
- segment: exactly schema_version, operation, document, explicit is_mock true;
  validated page count/text and draft segmentation limits, zero model calls.
- classify: always LIVE_DISABLED, even if event/environment attempts to enable.
- Other operations: structured error. No customer-supplied generation responses.

Internal (not public/event) classify_selected_draft uses an exact synthetically
segmented question ID, matching synthetic syllabus and enrichment. E1 with one
maximum call, k=3 and 512 token ceiling. Result reports selected ID, original
source count, unprocessed count, raw text/page provenance, method status,
candidate evidence, and selected evidence if present. Source fields remain
as per existing mock questions contract. Return is always draft with
publication_allowed=false and instructor_approval_required_for_all=true.
Caller supplying a client is responsible for trusted invocation authorization;
the packaged handler never exposes this injection point to an event.

Team gate before new cloud mock: infrastructure owner approves dedicated
execution role/region, a new distinct development function and direct invoke
only, no public Function URL, no trigger, no update of existing deployment,
no account-plan upgrade. Use a basic logging role only for the mock smoke; no
model invocation permissions needed for this handler. Verify artifact SHA-256,
function handler, application ok, and actual mock/live invocation counts.
Cloud execution may consume credits; not yet performed.

Real-course/live production gate: approved real syllabus and separately
versioned instructor-reviewed enrichment per course, labeled representative
course evaluation and independent reviewer approval, authorization and
tenant boundaries, Role 3 extraction contract agreement, Role 2 draft storage
and publication conflict/status handling, Role 1 deployment/provider approval.
The existing E1 implementation explicitly rejects real provenance; do not
remove this check just to demo. The live Mantle comparison ran on developer
profile in us-east-1; Lambda execution role access and live integration not
verified. New candidate has no live invocation operation. No write/publish.

Optional final held-out local retrieval analysis (no AWS inference) after
comparison complete, keeping the same $Run and verified Level 2 model lock:

```powershell
& $Python -m ai.final_eval retrieval --run-dir $Run --accept-provisional
& $MLPython -m ai.final_eval retrieval --run-dir $Run --lock $Lock --accept-provisional
```

E3's candidate recall is not classification accuracy. Preserve any report as
separate retrieval comparison. Do not promote an unevaluated hybrid policy.
