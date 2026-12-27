# VERITAS Level 3 — stages 36–39 (experimental)

## Stage 35 architecture decision
Choose E1 enriched BM25 before opening calibration. The user's Windows local
pretrained-model development report had no AWS calls and no holdout predictions.
Original development labeled 12, authored stress labeled 12.

| Arm | Dev R@1/R@3 | Stress R@1/R@3 | Stress median retrieval (ms) |
|---|---|---|---:|
| E1 enriched BM25 | 12/12, 12/12 | 11/12, 11/12 | 0.177 |
| Dense only | 10/12, 12/12 | 10/12, 11/12 | 21.566 |
| E2 RRF | 12/12, 12/12 | 10/12, 11/12 | 21.686 |
| E2 direct | 12/12, 12/12 | 11/12, 11/12 | 21.686 |
| E3 cross-encoder | 12/12, 12/12 | 11/12, 12/12 | 165.036 |

E3 recovered one extra top-3 hit, not top-1. Retain local ML models as research
arms without making Torch mandatory. Candidate availability among null cases
does not mean classification false acceptance. These are authored development
tests, not independently reviewed or externally representative results.

Reference E1 calibration: 17 correct top candidates among 18 labeled cases,
24 cases total including six null. All tested thresholds miss proxy risks;
provisional threshold null. A margin threshold is not a safe fast path.
Run the same calibration locally to retain the user's own artifact.
An additional development diagnostic found a binary-search phrasing absent
from the E1 top three; do not change the frozen retrieval arm after calibration.
A verifier restricted to candidates cannot recover an absent correct topic.
Report candidate recall separately and compare E3 at final evaluation if justified.

## 36: controller and risk
E4 = E1 normalization, guard, enriched BM25 and Method C proposal.
No candidate/segmentation hold/guard hold: zero calls.
Valid null proposal: one call and review. Invalid output: review.
Non-null proposal: independent verifier gets original question, original
syllabus name/description ordered by topic ID, not scores, examples, proposal,
or prose reasoning. Two calls. Agreement with valid extractive evidence yields
a **draft** topic. Valid disagreement or verifier abstention leaves null.
Optional third request compares only the disputed labels; its result is a
review suggestion, never a replacement accepted automatically. Off by default.
Reserve worst-case 2 (or 3) calls per eligible question before any model calls,
max four questions and twelve calls, 128 output tokens/request by default.
No provider retry/fallback. Exceptions propagate. No AWS configuration or
production integration changed.
ADRA diagnostic uses equal-weight log barriers ln((1+eps)/(signal+eps)),
eps=0.05, for relative lexical margin and fraction of unique query terms
matched in original syllabus, with observed verifier disagreement afterwards.
No paraphrase generation; instability is missing. Scores on different sets of
observed signals are not directly comparable. No probability, learned weights,
threshold, or score-based acceptance. Need calibration before selective skip.

## 37: extractive grounding and security
Strict verifier schema topic_id, field, quote; null requires null field/quote.
Topic must occur in retrieved candidates. Quote is an exact case-sensitive
substring of original field; name must be full, description at least two words.
This confirms existence only, not semantic relevance. Both passes may share
correlated model errors. Guard is heuristic, not a security guarantee.
Draft text and page refs remain unchanged. No automatic publishing.

## 38: paired behavioral evaluation
score_pairs accepts a complete supplied mapping of IDs to predicted topic/null.
Reports both-correct plus relationship-preserved (only two non-null labels).
Same wrong answer is not a correct invariant result. Switch targets must
differ. No model calls or final-pair evaluation in this patch. Future
evaluation must capture validity/abstention/status separately; pair behavior
does not prove causal reasoning.

## 39: optional feedback experiment
E5 uses E4 and up to two lexically similar latest approved simulated events
in the proposal context only; the verifier remains blind. Exact frozen
syllabus binding, revision validation, E1 candidate membership, newer guard,
same-source/near-duplicate and protected fixture exclusions. Protected case
queries disable feedback; future feedback improvement needs a separate,
independent feedback evaluation dataset. Near-duplicate heuristics cannot
prove semantic non-overlap. No independent approval, real instructor auth,
automatic retraining, write persistence, or feedback accuracy claims.
E5 is not production default.

## Local commands (Windows)
```powershell
& $Python -m ai.level2_eval --calibration-arm E1_enriched --output "ai/results/level2_calibration_e1_$(Get-Date -Format yyyyMMdd-HHmmss).json"
& $Python -m unittest discover -s ai/tests -q
& $Python -m ai.level3_eval --output "ai/results/veritas_level3_dev_$(Get-Date -Format yyyyMMdd-HHmmss).json"
```

Expected scripted smoke: 1 classified, 1 withheld disagreement, 1 prompt guard
hold, 1 no evidence; 4 mock calls + 2 feedback mock calls, no live calls, no
holdout predictions. It verifies component behavior, not real-model accuracy.
Complete final evaluation (stages 40–42), independent label review and
bounded live pilot before selecting a deployment arm. Keep C/E1 comparisons
to determine whether E4's extra inference cost is actually warranted.
