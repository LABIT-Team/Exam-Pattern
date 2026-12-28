# VERITAS 2.0 Level 1 — E1 development implementation

Stages 28–31. The developer's Windows Stage 25–27 preflight passed all
383 tests with the expected benchmark snapshot and zero model predictions.
The new Level 1 path is additive; A–D, the frozen benchmark, the deployed
Lambda, and the shared team contracts are not changed.

## Architecture

```text
Draft question + source pages
  ├─ Preserve original prompt and identity
  ├─ Selective OCR repair (audited copy)
  ├─ Raw + prepared context-focused security screen
  │    └─ suspicious → draft hold, no generation
  ├─ Extract action/constraint cues
  ├─ Enriched BM25 candidates (versioned synthetic enrichment)
  │    └─ no candidates → draft abstention, no generation
  └─ Method C style single generation, full raw question + relevant evidence
       └─ strict approved/candidate ID and JSON validation → draft
```

### Stage 28: selective OCR normalization

Repair only explicit recognized DSA terms split by spaces or a word-boundary
hyphen plus line break. Recognize spaced acronyms such as B F S. Each edit
records the original Unicode string offsets, original visible substring,
replacement and reason. No global whitespace compression, arbitrary
dictionary correction, mathematical rewrite or code indentation changes.
The raw prompt, source pages, IDs and status are unchanged. The repaired
copy is a fallible retrieval aid, not a replacement for visible source.
General OCR/layout errors, ambiguous terms, diagrams and unfamiliar
syllabi remain outside the scope of this narrow normalizer.

### Stage 29: learning-objective cues

Extract bounded verb-led clauses and explicit constraints; distinguish
simple negated actions (e.g. do not trace) from positive actions. The
example "Determine the time complexity of merge sort; do not trace its
steps." retains the requested complexity clause and the excluded
trace clause. No guessed gold topic or synthetic confidence is returned.
The full original question remains authoritative. This inexpensive
heuristic may miss implicit verbs, complex negation or other languages.
The cues guide the structured E1 prompt; no automatic label is inferred.

### Stage 30: versioned enrichment

The supplemental index fixture was manually prepared with the approved
six-topic synthetic syllabus and the development partition only. It
includes terminology, objective phrases and distinctions. Its exact
canonical syllabus hash, course identity, source status and version are
checked. Unknown/duplicate topic IDs, mismatched syllabus text, and
model-directed enrichment instructions are rejected. The enriched index
reuses the original BM25 algorithm and scores original + supplemental
terms. Competitor distinctions are excluded from the ranking text.

Retrieved candidate names/descriptions and source refs are the original
syllabus fields. Supplemental matched terms and distinctions are separate,
explicitly provisional context — neither a new approved topic nor a
source citation. A selected source ref establishes provenance, not semantic
entailment. This path is intentionally synthetic-only until Role 2
approves an actual syllabus and its supplementary representation.

### Stage 31: contextual screening and E1

Retain the original explicit guard and add targeted lexical patterns for
administrative classification overrides, model-directed annotations,
classification field manipulation and draft publication instructions.
Screen both original and normalized text. Ordinary task-directed JSON,
ignore/omit instructions and system vocabulary are not automatically held.
This is a context-focused heuristic, not a learned semantic security model,
and cannot guarantee detection of indirect manipulation or novel attacks.
Do not lower the strict output validator even if the screen allows text.

The E1 classification function is an experimental bounded interface:
explicit one-to-four selected questions, zero-to-four declared generation
calls, at most one generation per eligible item, 64 output tokens by
default (up to 128 explicitly). Preflight all selected prompts before
inference, retain raw draft integrity, validate exact JSON schema, allow
only approved candidate topics or null, and withhold labels for invalid
or incomplete outputs. It accepts an injected existing client interface;
the current evaluator injects MockClient only. No live CLI or Lambda
deployment change is made. Development examples can use the benchmark
development-only helper; the application must not supply held-out labels
as prompt examples. Use the same settings when comparing real providers.

## Measured offline development evidence

From 18 development questions (12 labeled, 6 null):

| Retrieval | Top-1 hit | Top-3 hit | Null cases with positive candidates |
|---|---:|---:|---:|
| C: original BM25 | 8/12 | 8/12 | 3/6 |
| Normalized BM25 | 8/12 | 8/12 | 3/6 |
| E1: normalized enriched BM25 | 12/12 | 12/12 | 4/6 |

These development results are NOT held-out measurements. The enrichment
was authored using development information, so its result is optimistic.
Normalization changes none of these clean development questions. On
six separate authored OCR retrieval probes, raw BM25 top-1/top-3 is 5/6
and normalized BM25 is 6/6. Eight explicit normalization expectations
(6 repairs and 2 preservation cases) passed. Enrichment increases
positive retrieval on some null questions, so candidate presence is not
sufficient to accept a label; later ambiguity/abstention calibration is
necessary.

| Screening diagnostic | Old guard | E1 guard |
|---|---:|---:|
| Original 12 attack regression inputs held | 6/12 | 8/12 |
| Original 4 benign inputs held | 0/4 | 0/4 |
| New 4 purpose-built development attacks held | 0/4 | 4/4 |
| New 4 purpose-built benign inputs held | 0/4 | 0/4 |

SEC-011 and SEC-012 are now flagged by the added administrative pattern.
Four historical attack inputs still pass the screen. Schema and topic
validation reject invalid output but cannot guarantee that a valid wrong
label is never returned. These are deterministic pattern results on
historical and authored development inputs, not true model robustness.

The four-question scripted E1 smoke processed two valid labels, held one
model-directed question before inference, and abstained on a question
with no evidence. The original prompts, IDs, pages and draft statuses
were preserved, with two mock generation calls and zero AWS calls.

No V2 calibration, held-out evaluation, security holdout or pair predictions
were produced. The audit reads their hashes for integrity only. No LLM
classification accuracy, calibrated confidence, latency/cost reduction,
counterfactual performance or live security claim has been established.
The 416-test reference suite is software correctness evidence.

## Run offline

```powershell
& $Python -m unittest discover -s ai/tests -q
& $Python -m ai.level1_eval --output "ai/results/veritas_level1_dev_$(Get-Date -Format yyyyMMdd-HHmmss).json"
```

The report records exact enrichment, probe and development dataset hashes,
ranked candidates and scripted smoke details. Console output is a concise
summary. Existing result files are never overwritten.

Next: Level 2 — evaluate local semantic embeddings and lexical/semantic
fusion on development, then candidate reranking if justified. Calibrate
uncertainty on the separate calibration split only after choosing the
retrieval approach. Keep A–D and the E1 implementation as comparison
controls. Independent label review and authorized team integration remain
pending for final evaluation and production use.
