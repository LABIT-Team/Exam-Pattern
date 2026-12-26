# Stages 40–42: frozen live comparative evaluation — revision v2

Do not call the benchmark independently reviewed or use synthetic labels as
evidence of correctness on real exams. Stage 40–42 tooling is implemented;
the actual study is not completed by installing this package or running
unit tests. No AWS request is made by plan, summary, imports, or tests.

## Revision record (development only)

The v1 pilot completed 12 arm results with 11 real calls; account FREE and
ACTIVE was confirmed before and after. V2DEV-013 returned `max_tokens` at
128 output tokens in both E1 and E4's proposals. C returned an incorrect
topic. Neither invalid response is a valid abstention nor proof of a wrong
classification. No held-out cases were opened. Preserve the v1 plan, pilot,
journal and marker. Do not merge v1 and v2 scores.

v2 specifies an explicit 512-token ceiling for all C, E1, E4 requests, including
E4 verification. This is a ceiling, not a fixed usage amount. Existing workflow
defaults and the 128-token legacy ceiling remain unchanged unless an extended
budget is explicitly authorized. The final evaluation runner alone opts into
the larger ceiling. Strict output, no evidence, exact quote and abstention
policies stay unchanged; max_tokens is still an invalid response, never a null
success. No retries. All new receipts include the requested token ceiling and
provider reasoning-token count when supplied (not reasoning content).
Pilot up to 16 calls / 8192 possible output tokens; held-out up to 384 calls /
196608 possible output tokens; input tokens additional. This raises the
token-budget ceiling but not the call-count limit. Actual consumption is not
known before inference. FREE plan confirmation does not guarantee zero cost.
A larger ceiling may still fail. The v2 pilot must pass before holdout.

## Stage 40: frozen plan

Primary arms, same GPT-OSS-20B Mantle Chat Completions in us-east-1,
temperature 0, low reasoning, 512 output-token limit per request, k=3:

- C: original retrieval and guard, no few-shot examples.
- E1: normalization, improved guard, enriched lexical retrieval, one proposal.
- E4: same E1 pipeline; verified non-null proposals with exact syllabus quote,
  max two calls; disagreements withheld; no third call or feedback.
- A/B/D: retained historical experiments, not rerun in this primary comparison.
  D's original output cap differs; historical different-model metrics must not
  be mixed into this study's result table.
- E2/E3: separately compare retrieval recall on locked local pretrained
  models after primary evaluation predictions are frozen. These are not
  classification results. E5 needs a separate feedback dataset.

All benchmark fixture hashes, enrichment, code hashes (CRLF normalized), arm
policy, code and model settings are frozen in plan.json. Plan includes the
reproduced E1 calibration result hash and requires null threshold; no
threshold tuning or enrichment changes after opening held-out cases. The raw
question and identifying metadata only enter the draft input; answer labels,
categories, review targets and pair relationships never enter model prompts.
C has the old guard while E1/E4 have the new one: this is an end-to-end
system comparison, not an isolated retrieval-only ablation.

The 4 development pilot cases are selected by fixed IDs. Pilot readiness is a
technical check: no invalid outputs and at least one E4 label with a valid
exact evidence record. It is NOT an accuracy threshold. Inspect dev results
before opening holdout; if an integration correction is required, preserve the
old study, version the protocol and rerun the pilot rather than tuning on
holdout. None of the frozen evaluation labels are independently approved.

## Stage 41: explicitly bounded model runs

| Split | Questions | Arms | Worst-case calls | Batches |
|---|---:|---:|---:|---:|
| Development pilot | 4 | 3 | 16 | 1 |
| Evaluation | 48 | 3 | 192 | 8 |
| Security | 24 | 3 | 96 | 4 |
| Pairs (12 pairs) | 24 | 3 | 96 | 4 |
| Held-out total | 96 | 3 | 384 | 16 |

Real calls may be lower due to screening and abstention. Provider calls cost
credits; a FREE active account check is not an assurance of zero usage cost.
No account upgrade, deployment, subscription, model switching, retry, bulk
runner, or hidden requests. Each batch explicitly requires profile, live,
and a 1–24 bounded budget that covers its worst case; the pilot uses 16.
Check access read-only before and after the batch, fail closed on error.
Each journal records completed arm outputs without raw provider reasoning.
Exclusive start marker prevents duplicate/retry of a batch within this run.
If a failed/interrupted run exists, preserve its marker/journal and reconcile
with the mentor; do not simply delete evidence or rerun paid requests.
A new run directory is a new study, not a way to bypass the per-study cap.

Windows PowerShell:
```powershell
$PreviousRun = $Run
$Run = "ai/results/final_v2_budget512_$(Get-Date -Format yyyyMMdd-HHmmss)"
& $Python -m ai.final_eval plan --run-dir $Run
& $Python -m ai.final_eval batch --run-dir $Run --batch pilot --live --profile exampattern --max-calls 16
```

Stop and review pilot output. Keep $Run (same folder).
Only after successful technical pilot and an explicit decision to use
provisional synthetic labels, run one held-out batch individually, e.g.:

```powershell
& $Python -m ai.final_eval batch --run-dir $Run --batch evaluation-01 --live --profile exampattern --max-calls 24 --accept-provisional
```

Replace batch ID with evaluation-02 through evaluation-08, security-01 through
security-04, pairs-01 through pairs-04, after validating each completed result.
The switch explicitly acknowledges provisional labels; independent instructor
review is strongly recommended. Use the existing benchmark_audit --review-sheet
for blinded-to-gold label forms. Do not edit a frozen benchmark or retroactively
replace labels after seeing predictions. Any revised set must be versioned
and analyzed separately.

## Stage 42: metrics and final evidence

```powershell
& $Python -m ai.final_eval summarize --run-dir $Run
```

Report metrics only for complete splits with exact matched rows and confirmed
live provenance, expected model, valid call accounting, and both FREE plan
checks. Incomplete or stopped batches are never silently counted as null
correct answers. Failed/aborted requests are not included in the completed
receipt total; consult their journal/receipt for attempted calls. A valid
null decision or no evidence rejection is separate from invalid output.
Classification includes overall correct decision rate; labeled accuracy,
valid-null rejection; coverage; selective accuracy, all six topic precision,
recall and macro F1; per-category results, candidate recall, paired improvements
and regressions. E4 verification may increase cost/latency or reduce coverage.
Security separately measures guard holds, attack withholding, classified attack
drafts, benign false holds and benign correct decisions. No assertion that
an attack label itself succeeded in manipulating a particular topic. Paired
behavior scores invariant/switch relationship and joint correctness; abstention
does not count as correct relationship. Input/output tokens, call count,
provider time, wall median/p95 reported per arm. Single run per case; no
repeatability or formal causal claims.

Lexical or optional actual local ML retrieval-only study after all evaluation
batches are complete (both commands may be run independently):

```powershell
& $Python -m ai.final_eval retrieval --run-dir $Run --accept-provisional
& $MLPython -m ai.final_eval retrieval --run-dir $Run --lock $Lock --accept-provisional
```

$Lock is the previously downloaded verified Level 2 model-lock JSON.
Local models must match the lock; no download or remote invocation.
The separate retrieval report measures top-1 and top-3 on labeled cases,
null candidate availability and ranking latency. It cannot prove classification
accuracy. Select a deployment candidate only after comparing the complete
results and constraints; no automatic winner or deployment action in code.
