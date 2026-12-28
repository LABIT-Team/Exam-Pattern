# VERITAS 2.0 Level 2 — stages 32–35

Developer Windows milestone: 416 tests and E1 offline smoke passed.
The Level 2 package adds an optional CPU machine-learning path; it does not
alter A–D, the benchmark snapshot, AWS configuration or deployed Lambda.
E1's bounded draft execution is shared internally with E2/E3, preserving
its public signature and prompt behavior.

## Stage 32 — actual local pretrained embeddings

The approved initial model is sentence-transformers/all-MiniLM-L6-v2
(384-dimensional sentence embeddings). The optional cross encoder is
cross-encoder/ms-marco-MiniLM-L6-v2, a passage relevance model. These are
publicly available pretrained models, not models trained by this project.

References:
- https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2
- https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2
- https://sbert.net/docs/installation.html
- https://pytorch.org/get-started/locally/

The optional environment is separate from the original Python 3.14 project
environment; Python 3.12 is recommended. Install CPU PyTorch and
sentence-transformers only in that separate environment. The package
does not install dependencies automatically. The existing unit tests
need no ML libraries or model downloads.

An explicit model acquisition command resolves the two allowlisted
public model repositories to immutable full commit revisions and
downloads only the necessary configuration, tokenizer, pooling and
safetensors weights. It writes a create-only local lock containing
snapshot paths, revision IDs and SHA-256 hashes. Evaluation verifies
those hashes, uses local paths, forces offline model loading, disables
remote custom code and does not fall back to a remote service. Exact
resolved library versions are recorded in real experiment reports. The
lock is local-machine-specific; do not commit its private paths or model
weights to Git. If model setup or file validation fails, stop and inspect
the error rather than substituting scripted embeddings.

The course/topic corpus is built from the original syllabus plus the
versioned E1 supplemental retrieval terms and objectives. It excludes
cross-topic distinctions from ranking text. A single HybridIndex
precomputes all six vectors once, then reuses them in memory across
questions. The experimental implementation supports at most ten topics;
a persistent disk or vector-database cache is not justified for six
topics. Syllabus and enrichment fingerprints and model identity are
recorded. Model token limits may truncate long questions; draft
classification still uses the original question, and long-input
behavior needs separate validation.

## Stage 33 — hybrid retrieval

Rank the complete small syllabus by dense cosine similarity and by the
original enriched BM25 positive lexical hits.

- E1: enriched BM25 control (positive matches only).
- Dense-only: cosine similarity ranking, all six topics.
- E2_rrf: sum reciprocal rank contributions 1 / (60 + rank) from
  lexical and dense rankings; absent lexical matches contribute zero.
- E2_direct: fixed equal weighting of lexical score divided by the
  highest lexical score, and max(0, cosine similarity). When no lexical
  hit exists the lexical contribution is zero. This is an intentionally
  simple relative scoring diagnostic, not a probabilistic model.

The two predetermined fusion schemes can rank differently; RRF can favor
topics with positive lexical matches even when dense-only is meaningful.
Compare the schemes on development, without selecting weights using
calibration or final evaluation examples. Each candidate's approved
name, description and source ref remain original; supplemental terms,
cosine, lexical score and fusion score are explicitly separate signals.
A dense-only candidate is not accepted as a valid classification merely
because an embedding rank exists.

## Stage 34 — optional cross-encoder experiment

When explicitly included, the cross encoder evaluates each normalized
question and all six topic descriptions with the same supplemental
corpus. Use raw one-logit relevance scores to rank (higher is better);
do not present sigmoid values or logits as calibrated probabilities.
A six-topic experiment can score all candidates rather than a narrowly
truncated shortlist. E3 is the reranked candidate set, not a third
generative model request. Cross-encoder performance is unverified until
actual model execution. Keep E3 only if development metrics demonstrate
a gain over cheaper ranking methods with acceptable additional latency.

E2/E3 can use the shared bounded E1-style classifier via classify_level2:
the original guard and strict output validator remain mandatory, the
candidate set restricts possible non-null labels, and at most one
generation per eligible question is permitted. No actual AWS or LLM
generation is performed by the Level 2 evaluator.

## Stage 35 — uncertainty features and explicit calibration

The index exposes raw lexical/dense agreement, selected topic lexical
support, dense top-two cosine gap and the selected arm's score margin.
No confidence probability is inferred. The separate calibration function
uses a predeclared margin grid, with disagreement and missing support as
review signals, to compare review-routing policies on the 24 reserved
calibration questions. It measures a retrieval proxy risk (null expected
topic or incorrect top retrieval candidate), not actual classification
confidence. A candidate threshold is recommended only if it misses no
proxy risks and leaves at least half of the correct labeled candidates
unrouted on the calibration set; otherwise threshold remains null.
The threshold recommendation is provisional, not automatically enabled.

Select one retained arm from the development results BEFORE running
calibration. Do not tune retrieval weights or models on the reserved
calibration or final evaluation outcomes. If E1 is retained, the same
CLI supports a lexical-only relative-margin routing diagnostic.
The packaged unit tests use invented calibration inputs; they do not
select a threshold on the reserved partition.

## Evidence and next decision

The software regression suite passed 443 tests in the reference
environment. This includes 27 new ranking, model-lock, bounded draft and
calibration-interface tests. Model-interface tests use explicit test
doubles and do not establish pretrained-model quality. The reference
environment lacks the actual weights and ML dependencies. No pretrained
embedding or cross-encoder performance is claimed here.

Actual deterministic E1 results:
- 18 original development questions: top-1 and top-3 12/12 labeled cases,
  with positive candidates for 4/6 null cases.
- 16 separately authored development stress probes: top-1 and top-3
  11/12 labeled cases, positive candidates for 3/4 null cases.

The new probes are development questions, not an independent test. The
development runner compares each arm on both groups with the same local
model revision and reports top-1/top-3, candidate availability on null
questions, model load and topic precompute timings, and observed query
ranking latency (median and p95). It performs 34 query embeddings,
plus six initial topic embeddings; if reranking enabled, 204 pair scores.
It generates zero LLM responses and zero AWS requests. Exact model
results are pending developer execution. Some eligible dense rankings
produce candidates even on null questions; candidate coverage is not
classification accuracy or proof of evidence.

Prespecified retention preference: keep E1 if E2/E3 do not improve
retrieval on the stress probes without losing the strong existing
development ranking. On equal retrieval utility, prefer the cheaper arm.
A development gain alone cannot justify deployment; confirm with the
later fixed evaluation partition. No held-out predictions, live LLM
accuracy or robustness claims are made in this stage.

## Windows commands

Install the package into the existing checkout with the checked installer,
then verify the original environment:

```powershell
& $Python -m unittest discover -s ai/tests -q
```

For the actual optional ML run, first ensure Python 3.12 is installed
alongside the original Python (use py -0p to inspect installed versions).
Create a separate virtual environment outside the Git checkout:

```powershell
$MLVenv = "$HOME\.venvs\exampattern-level2"
py -3.12 -m venv $MLVenv
$MLPython = "$MLVenv\Scripts\python.exe"
& $MLPython -m pip install --upgrade pip
& $MLPython -m pip install torch --index-url https://download.pytorch.org/whl/cpu
& $MLPython -m pip install -r ai/requirements-level2.txt
& $MLPython -m pip check
```

Only proceed when all install commands complete. Download the public
models once (requires internet), then score locally without network
inference. The reranker is optional; omit both include-reranker flags
for the embedding-only run.

```powershell
$ModelCache = "$HOME\.cache\exampattern-level2"
$Lock = "ai/results/level2_model_lock_$(Get-Date -Format yyyyMMdd-HHmmss).json"
& $MLPython -m ai.level2_models --download --cache-dir $ModelCache --lock $Lock --include-reranker
& $MLPython -m ai.level2_eval --lock $Lock --include-reranker --output "ai/results/level2_development_$(Get-Date -Format yyyyMMdd-HHmmss).json"
```

Retain the lock and report. Run calibration only after choosing an arm
based on the development evidence. Example (illustrative choice only):

```powershell
# Only if E2_rrf is selected after actual development comparison:
& $MLPython -m ai.level2_eval --lock $Lock --calibration-arm E2_rrf --output "ai/results/level2_calibration_$(Get-Date -Format yyyyMMdd-HHmmss).json"
# If E1 is retained, no local model is necessary for its calibration:
& $Python -m ai.level2_eval --calibration-arm E1_enriched --output "ai/results/level2_calibration_e1_$(Get-Date -Format yyyyMMdd-HHmmss).json"
```

Do not run both to search for a better threshold after the arm is chosen.
The final evaluation, security holdout and pair partition remain reserved.
