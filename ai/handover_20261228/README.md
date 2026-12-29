# Role 4 — AI engineering final independent handover
**ExamPattern AI | Team LABIT | Amanuel Adugna Birhanu | 28 December 2026**

## Status

**AI implementation and controlled live synthetic pilot completed.** Real-course
integration, team approval and end-to-end release are not completed. PR #23 is
awaiting an approving review in the supplied GitHub screenshot; follow the PR
for its current status.

## What was delivered

- Required AI pipeline: extract adapter, page normalization, question/subquestion
  segmentation, syllabus topic classification, structured draft outputs, validation,
  source references and human review. PDF extraction itself is Role 3.
- Comparison methods and evaluation: direct prompting, syllabus-aware retrieval
  and VERITAS enhancements; synthetic evaluation, paired behavior and security tests.
- VERITAS E1: enrich syllabus retrieval with supplementary terms/objectives and
  distinctions; supply only shortlisted topics to the model; validate the returned
  topic and hold unsupported/suspicious inputs for review. No automatic publication.
- Advanced VERITAS verification and agent-style extensions: research candidates,
  not the deployed pilot; do not add them to the release path without a new measured
  justification. E1 trades additional enrichment for a single bounded generation.
- Private AWS deployment candidate: actual model access demonstrated. Real-course
  mode remains off; the registry is intentionally absent.

## Prior comparative evidence (frozen synthetic evaluation)

| Method | Correct decisions (of 48) | Macro F1 (six topics) | Model calls | Median wall latency |
|---|---:|---:|---:|---:|
| Method C — retrieval baseline | 32 (66.67%) | 0.7272 | 36 | 554 ms |
| VERITAS E1 — enriched retrieval | 43 (89.58%) | 0.9209 | 42 | 513 ms |
| E4 — verified research variant | 42 (87.50%) | 0.9139 | 81 | 1,173 ms |

E1 improved decision accuracy by 22.92 percentage points over C in this
specific evaluation. It used 39 fewer calls than E4. These are not claims of
real-exam accuracy or guaranteed cost savings. The prior comparison used 96
synthetic evaluation/security/paired inputs and 321 live calls across the
completed protocol; labels remain provisional. E1 incorrectly accepted 4/12
expected-null cases and generated classified drafts for 2/12 attack inputs.
Instructor approval remains essential. See the earlier
[release evidence](../handover_20261226/release_evidence.json) and
[technical report](../handover_20261226/technical_report.md), if installed,
for the full context.

## Stage 52–53 evidence

| Check | Result supplied by developer |
|---|---|
| Local regression suite | 516 passed, 0 failed (4.570 s) |
| PR #23 | 2 CI checks passed; review required in supplied screenshot |
| Lambda | exampattern-member4-ai-e1-live-dev, eu-north-1 |
| Runtime / memory / timeout | Python 3.14 / 256 MB / 60 s |
| Handler | ai.e1_live_handler.lambda_handler |
| Package | 18 files, 45,874 bytes; local and AWS code hashes match |
| Health invocation | OK; no inference |
| One fixed synthetic live inference | Passed: expected and observed I01 |
| Provider | openai.gpt-oss-20b via Bedrock Mantle, us-east-1 |
| Calls | 1 live, 0 mock |
| Tokens | 752 input + 49 output = 801 |
| Reported live latency | 2,463 ms (one observation) |
| Output | draft; publication_allowed=false |
| Final Lambda status | Active / Successful; real=0, smoke=0 |

The latest deployment receipt and test results are transcribed from the
developer's terminal outputs; AWS access and account-wide resources were not
independently audited. This is one real provider call using synthetic content,
not a real-course test or a model-accuracy benchmark. No extra live requests
were performed for this handover. See [live_validation.json](live_validation.json).

## Remaining roadmap — execution order

| Work | Status | Owner |
|---|---|---|
| Stage 52: bounded live handler and release ZIP | Done | Role 4 |
| Stage 53: private Lambda, model permission, health and synthetic live smoke | Done (reported) | Role 4 |
| Final documentation / PR #23 | Ready to commit; approval/merge pending | Role 4 + reviewer |
| Stage 54: approve one real syllabus and course mapping; pin private registry | Blocked on approved inputs | Role 2 + instructor + Role 1; Role 4 configures |
| Stage 55: integrate private backend-to-AI invocation, extraction and draft storage | Pending team resources/contracts | Roles 1–4 |
| Stage 56: frontend review, publish and analytics end-to-end test | Pending integration | Roles 1, 2, 3, 5, 6 + Role 4 support |
| Final team delivery: demo URL, actual cost record, evidence, limitations | Pending successful end-to-end test | Team |

Do not enable real mode or repeat live smoke merely to finish documentation.
The team deployment still needs confirmation of the actual backend API,
infrastructure account/region, Cognito configuration, S3/OCR paths, DynamoDB
tables, current integration branch, course version and authorization.

## What I need from the team

1. Reviewer with write access: approve and merge [PR #23](https://github.com/LABIT-Team/Exam-Pattern/pull/23)
   after reviewing final docs and checks. Do not bypass branch protection.
2. Role 1: confirm shared account, region, authorized backend caller and IAM,
   model/cross-region data approval and inference budget; share non-secret configuration.
3. Role 2: provide the approved real syllabus and version, exact course mapping,
   backend deployment details and draft/review/publication contract.
4. Role 3: provide authorized compatible extraction v1.0 sample with page and quality data.
5. Roles 5 and 6: connect instructor review and published-only student analytics
   through the backend; confirm the final frontend deployment.

See [integration_guide.md](integration_guide.md) for the exact private interface,
checklist and safety gates. The older mock Lambda remains a separate candidate.
