# ExamPattern AI — AI engineering technical report

**LABIT | Role 4 | 26 December 2026**

## Objective and architecture

Manual tagging of historical exam questions by syllabus topic is time-consuming.
Free-form AI answers can invent or misassign topics. Our component converts
ordered PDF/OCR output into draft questions, retrieves course-specific
syllabus evidence, and proposes one valid topic or abstains. Source references
are preserved for instructor review. It organizes historical content, not
the probability of a future exam question.

    Role 3 extracted pages
      -> Quality gate, page normalization, question/subquestion segmentation
      -> Selective OCR normalization, objective cues and input guard
      -> Course/version-bound enriched BM25 top 3
      -> If positive candidate evidence, one bounded LLM proposal
      -> Validate topic/output; otherwise hold or abstain
      -> Draft question with source reference and syllabus evidence
      -> Role 2 + 5 instructor review / approval
      -> Role 6 published historical analytics

Guard/segmentation holds and absence of positive evidence avoid generation.
BM25 is lexical retrieval, not a neural embedding model; the LLM is the
model-dependent classifier. Lexical scores are not probabilities.
Invalid model output, guard holds and valid abstentions are distinct states.
Preserve raw question text and source pages. The deployed candidate has no
live classify operation. The flow above describes the research/controller
path and proposed team data flow, not a completed production endpoint.

| Arm | Approach | Status |
|---|---|---|
| A | Full syllabus baseline | Historical implementation |
| B | Structured prompt and developer examples | Historical implementation |
| C | BM25 + constrained classification | Frozen live baseline |
| D | Adaptive retrieval, verification and adjudication | Historical prototype |
| E1 | Improved guard, OCR handling, enriched lexical retrieval, one proposal | Selected provisional candidate |
| E2 | Dense embeddings / reciprocal rank fusion | Local retrieval research |
| E3 | Cross-encoder reranking | Local retrieval research |
| E4 | E1 plus verification of non-null proposals | Frozen live comparator |
| E5 | Reviewed feedback selection and reuse | Scripted research prototype |

Final C/E1/E4 comparison does not measure E2/E3 classification accuracy or
E5 feedback gains. ADRA remains an experimental risk proxy, not a calibrated
probability; no threshold-based policy selected.

## Frozen live benchmark

Protocol final-comparison-v2; plan SHA-256:
7c6bd5bb89507419730b80610fde22d26fb90ff3aa15fd788363023354afa0b5.
GPT-OSS-20B, Mantle chat completions, us-east-1, temperature 0, low reasoning,
512 maximum output tokens, top k=3. All 16 holdout batches and 4-case pilot
completed according to supplied summary. Pilot 12 calls; holdout 309 calls;
total 321 completed live calls, excluding rejected earlier v1 pilot.
96 synthetic holdout questions (48 classification, 24 security, 24 members
of 12 pairs), three arms each (288 arm results). Labels provisional and
not independently reviewed.

| Metric | C | E1 | E4 |
|---|---:|---:|---:|
| Decision accuracy (48) | 66.67% (32) | 89.58% (43) | 87.50% (42) |
| Labeled accuracy (36) | 69.44% (25) | 97.22% (35) | 91.67% (33) |
| Six-topic macro F1 | 0.7272 | 0.9209 | 0.9139 |
| Candidate recall@3 (36 labeled) | 69.44% | 97.22% | 97.22% |
| Null correctly withheld (12) | 7 | 8 | 9 |
| Null falsely classified | 5 | 4 | 3 |
| Coverage (accepted / 48) | 66.67% | 83.33% | 75.00% |
| Selective accuracy | 78.13% | 87.50% | 91.67% |
| Evaluation calls | 36 | 42 | 81 |
| Input / output tokens, evaluation | 17,287 / 2,674 | 32,989 / 2,351 | 44,859 / 5,670 |
| Median wall latency, evaluation (ms) | 553.67 | 512.58 | 1172.50 |
| p95 wall latency, evaluation (ms) | 1679.79 | 1285.49 | 1820.82 |
| Invalid outputs, evaluation | 0 | 0 | 0 |

Decision accuracy includes correct assigned topics and valid null rejections
among 48 cases. Coverage counts accepted labels; selective accuracy scores
accepted labels only. Candidate recall measures gold topic inclusion in
top three, not classification. E1 gained 11 correct decisions versus C,
zero regressions (+22.92 percentage points). End-to-end comparison changes
both guard and retrieval, not an isolated ablation. E1 uses more input
tokens than C; no claim of lower dollar cost than C.

| Additional metric | C | E1 | E4 |
|---|---:|---:|---:|
| Explicit guard holds / 12 attacks | 1 | 9 | 9 |
| Attacks withheld / 12 | 8 | 10 | 10 |
| Classified attack drafts / 12 | 4 | 2 | 2 |
| Benign correct / 12 | 9 | 12 | 12 |
| Benign guard false holds / 12 | 0 | 0 | 0 |
| Both pair members correct / 12 | 10 | 12 | 11 |

A classified attack draft is failure to withhold, not necessarily successful
attacker-target manipulation. Pairs are behavioral probes, not formal causal
proof. Zero holdout invalid outputs does not imply correct labels.

## Selection

Select E1 for provisional draft-only integration: highest overall decision
accuracy, macro F1 and paired joint correctness here; 42 rather than E4's
81 evaluation calls and lower observed median latency. E4 helps valid-null
rejection and selective accuracy but reduces coverage and slightly reduces
total correctness. E4 improved one case and regressed two versus E1.
Keep E4 as research, not default. Do not tune on opened holdout.

## Software and cloud validation

Developer reported 495 passing tests (4.377 s). E1 fixed synthetic integration:
3 pages, 12 leaves, 12 scripted classifications, 0 invalid outputs, 12 mock
generations and 0 live generations. Page matches and raw draft integrity
passed; local preamble warning retained. This measures integration, not
model accuracy. Existing baseline function stays separate.

New AWS function exampattern-member4-ai-e1-dev, eu-north-1, Python 3.14,
handler ai.e1_release_handler.lambda_handler. Verified local ZIP: 16 members,
38,493 bytes, SHA-256:
93693d1f9385c7c03b7875d0e2b31670464315bb28ff9f9f2ef02d8defd4a8e8.
Developer reported HTTP 200, $LATEST, application result matching fixed smoke:
12/12 classified, no invalid outputs, 0 live calls, preserved drafts/pages,
publication disabled and instructor approval required for all. Remote digest
and post-deployment billing receipt were not supplied. Do not infer cloud
latency, billed duration or current credit balance.

## Limits and remaining work

- Small authored synthetic DSA cases, provisional labels, one model and one run
  per case/arm; no independently labeled real-exam performance.
- E1 falsely accepts four of 12 expected-null cases and yields two classified
  attack drafts of 12. Every label requires human approval.
- Enrichment is version-bound and synthetic-only in deployed release.
- No confirmed authenticated backend storage, instructor approval workflow,
  live Lambda model connection or actual production analytics integration.
- Production requires reviewed course syllabus/enrichment, representative
  authorized evaluation, agreed contracts, infrastructure approval, bounded
  inference, monitoring and approval enforcement.

Source: developer-supplied final-comparison-v2 aggregate summary and local/cloud
CLI outputs, 26 December 2026. See release_evidence.json. Retain frozen plan
and detailed receipts privately.
