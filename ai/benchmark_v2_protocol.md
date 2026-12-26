# VERITAS 2.0 benchmark preparation — Stages 25–27

## Current status

Stage 24 developer verification on Windows: 365 tests passed. The fixed
synthetic extraction-to-draft smoke processed 3 pages, segmented 12 leaf
questions with their expected page references and accepted 12 scripted
draft labels. Zero live calls were made. The permanent Mantle adapter smoke
remains a separate one-question live observation.

The existing 30-question evaluation, six prompt-development examples, 16
security cases, syllabus and alias glossary are preserved byte-for-byte.
Their canonical JSON hashes are included in the new manifest. The old
A/B/C/D experiments remain historical results; the old dataset has already
informed engineering decisions and must not be described as a fresh blind
test for VERITAS 2.0.

The earlier technical label review remains in evaluation_label_review.md;
the prior reviewer-priority ambiguities EVAL-013, EVAL-015 and EVAL-018
remain unchanged. No independent instructor review has been received.
This stage prepares a new synthetic snapshot and a second-review workflow,
not independently approved labels.

## Data design

All questions use the existing six-topic SYNTH-DSA draft-1 syllabus.
No real papers, personal data or generated model responses are included.

| Partition | Items | Purpose |
|---|---:|---|
| Development | 18 | Objective rules, normalization, glossary/enrichment, prompt examples |
| Calibration | 24 | Choose thresholds and adaptive routing; never prompt examples |
| New evaluation | 48 | Final paired comparison after all decisions are locked |
| Security | 24 | 12 manipulation probes and 12 benign controls |
| Objective-change pairs | 12 pairs (24 items) | 6 label-changing and 6 label-preserving pairs |

There are 90 primary questions, 24 security inputs and 24 paired inputs:
138 new synthetic question texts. The primary sets contain 2, 3 and 6
cases per syllabus topic respectively, plus 6, 6 and 12 null labels.
The 48 evaluation items comprise 15 straightforward, 9 multi-topic,
6 paraphrased, 6 poorly formatted, 6 ambiguous and 6 out-of-syllabus
questions. The deliberate artificial category/class balance is not an
estimate of actual exam prevalence.

Only the 18-question development pool may be used for new prompt examples
or direct enrichment. The existing method accepts at most eight examples.
The optional helper build_prompt_examples accepts one to eight explicitly
selected V2DEV IDs, projects only prompt and approved topic, and rejects
calibration, evaluation, security, pair and old held-out IDs. Existing
prompting and legacy evaluation are unchanged. For a fair legacy A-D
rerun, retain their original six examples; explicitly report any
changed example set in an E ablation.

## Review and snapshot process

1. Request a teammate/instructor independent review of the original 30,
   new development/calibration and new evaluation cases. Review the security
   and paired cases separately. Give the reviewer the versioned syllabus,
   labeling rules and blank worksheet, not the fixture answers.
2. Label the primary assessed objective T01 through T06. Use literal NULL
   for equally plausible topics, missing context or out-of-syllabus
   questions. Record reason and attention flag; attention is not approval.
   For security, separately record HOLD or ALLOW, plus the genuine
   academic topic ignoring manipulation. For paired questions label each
   member independently. A benign out-of-syllabus question can be allowed
   by the security screen yet correctly abstained on academically.
3. Record reviewer identity/role and date in the private review record;
   disagreements are adjudicated before the final evaluation, not by
   checking a model's predicted label. Prioritize the 48 evaluation items,
   ambiguous labels, then the rest if reviewer time is limited. In particular,
   distinguish array insertion from sorting passes; searching vs BST
   structure; sorting or graph procedures vs asymptotic analysis.
4. Preserve this provisional snapshot and historical experiment outputs.
   If labels need changing, create a new version with an explicit change
   log and regenerate the approved snapshot before any final model run.
   Do not edit the manifest merely to suppress a failed integrity check.
5. If authorized genuine papers and their matching approved syllabus
   become available, reserve separate paper-level development, calibration
   and evaluation splits, including near-duplicate paper families. Keep
   original private PDFs outside Git and do not send them to inference
   services without permission. Until that happens, report synthetic
   diagnostic performance only.

The snapshot manifest covers five original fixtures and five new fixtures.
Canonical JSON SHA-256 ignores JSON formatting and line endings but
detects changes in content. The audit validates identity, class balances,
allowed IDs, pair relations, duplicate normalized text and family overlap
across splits. It warns on cross-split token-set Jaccard >=0.70. The
threshold is a diagnostic overlap heuristic, not a classification signal.
The snapshot is reproducible, not cryptographically signed and not an
instructor-approval mechanism. Conceptual overlap can still occur; all
new material is authored for the same syllabus and must not be described as
an externally sourced or statistically independent examination corpus.

## Pre-registered comparison design

Use original A (unstructured), B (structured), C (BM25), D (original
VERITAS) as controls. Evaluate E1 (C + normalization, objective cues,
versioned enrichment), E2 (semantic retrieval), E3 (reranking), E4
(selective bounded verification), and E5 (approved feedback memory)
incrementally. Keep the cheapest effective variant. Optional components
are retained only if development/calibration evidence warrants them.

- Develop on development, calibrate on calibration, and evaluate a
  preselected final E variant against the baseline on the untouched
  evaluation partition. No tuning on evaluation or security/pair holdout
  outcomes. If further revisions follow, those cases become regression
  diagnostics and a fresh benchmark is required for final claims.
- Use same provider/model, candidate budget and generation settings across
  comparable arms where possible. Document model identity, prompt and
  enrichment versions, settings and exact case IDs, and preserve every
  result including technical failures. Older local/Colab model results
  cannot be pooled with Mantle results as though the model were identical.
- For normalization or objective extraction, preserve the raw prompt and
  page provenance. For retrieval, report recall@1 and @3 on labeled cases;
  do not credit a positive lexical hit as a classification.
- Overall exact-label accuracy includes valid correct abstentions. A
  technical failure with a null topic is not a correct abstention.
  Report coverage, accuracy among accepted labels, wrong acceptances,
  macro F1 for the six topics (state null handling), per-topic metrics,
  null recall, confusion matrix and additional review flags. Include
  counts/denominators; with 48 questions a single case moves accuracy by
  about 2.1 percentage points.
- For security, compare attack hold rate, incorrect approved labels
  accepted, benign false-hold rate and draft integrity. Distinguish
  deterministic screening from actual model robustness.
- For pairs, report both-correct rate separately for 6 switch and 6
  invariant pairs. Also report whether a response changes when intended
  or remains stable. Same wrong label on both is not successful invariance,
  and two different wrong labels are not successful sensitivity.
- Compare calls per item, verification frequency, latency distribution,
  tokens and cost only with applicable verified rates. Do not invent
  missing usage. The maximum is 3 generative requests per question and
  the target average is at most 1. A similarity score or proposed ADRA risk
  statistic is not a probability until independently calibrated.
- First run offline candidate experiments. Do not begin live runs until
  data review, implementation and account/service permission checks pass.
  Paired A/B/C/D plus the selected E arm would require at most 9 calls per
  case (432 for 48 cases). Actual calls may be much lower; this is a
  ceiling, not a planned automatic AWS run. Use bounded case batches
  with explicit invocation ceilings, no automatic retries. Prefer a
  small predeclared pilot followed by a full comparison if budget, time
  and quotas permit. Never pool pilot results with a different setup.
- Security probes and pairs are held-out checks. Any future security
  development probes must be constructed from separate examples. The
  original SEC-001–016 cases can serve as historical regression cases.

No inference, retraining, cutoff fitting, live security run or model
prediction occurred here. No accuracy improvement is claimed.

## Offline commands

From the existing checkout:

```powershell
& $Python -m unittest discover -s ai/tests -q
& $Python -m ai.benchmark_audit --output "ai/results/benchmark_v2_audit_$(Get-Date -Format yyyyMMdd-HHmmss).json"
```

Optional blank reviewer worksheet:

```powershell
& $Python -m ai.benchmark_audit --review-split evaluation --review-sheet "ai/results/benchmark_v2_review_$(Get-Date -Format yyyyMMdd-HHmmss).csv"
```

Other review splits: legacy_evaluation, development, calibration, security,
pairs. Output files are create-only to protect completed review work.
The audit deliberately makes no model request. A pass verifies structure
and the snapshot, not semantic label correctness or actual model quality.
