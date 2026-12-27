# Synthetic Benchmark Review — Role 4

## Scope and decision

A first-pass technical review was performed against the six-topic synthetic
syllabus and the stated labeling protocol. The original 30 evaluation labels,
six development examples, 16 security cases and glossary have been retained
unchanged. This preserves the previously reported retrieval measurements
and avoids post-hoc tuning. The review is not independent instructor approval.
A second reviewer should confirm the noted ambiguous cases and the label set
before the live comparison is treated as a frozen benchmark.

| Topic | ID |
|---|---|
| Arrays | T01 |
| Searching | T02 |
| Sorting | T03 |
| Trees | T04 |
| Graphs | T05 |
| Algorithm complexity | T06 |

## Case-by-case label assessment

| ID | Existing label | Assessment |
|---|---|---|
| EVAL-001 | T01 | Retain: indexed array access. |
| EVAL-002 | T01 | Retain: array insertion; capacity/space assumption affects an answer, not the topic. |
| EVAL-003 | T02 | Retain: linear search trace. |
| EVAL-004 | T02 | Retain: binary-search ordering prerequisite. |
| EVAL-005 | T03 | Retain: insertion-sort passes. |
| EVAL-006 | T03 | Retain: merge-sort procedure. |
| EVAL-007 | T04 | Retain: binary search tree properties. |
| EVAL-008 | T04 | Retain: inorder tree traversal. |
| EVAL-009 | T05 | Retain: graph representation via adjacency list; a retrieval miss must not change the label. |
| EVAL-010 | T05 | Retain: breadth-first graph traversal. |
| EVAL-011 | T06 | Retain: asymptotic notation. |
| EVAL-012 | T06 | Retain: iteration/operation count. |
| EVAL-013 | null | Reviewer priority: performance of search in a tree can plausibly assess searching, trees or complexity. Null follows the no-clear-primary-topic rule. |
| EVAL-014 | null | Retain: the method is unspecified. |
| EVAL-015 | null | Reviewer priority: sorting and lookup are both requested without a primary objective. |
| EVAL-016 | null | Retain: the referenced structure is unspecified. |
| EVAL-017 | null | Retain: algorithms to compare are unspecified. |
| EVAL-018 | null | Reviewer priority: queue-based node exploration could indicate graph BFS or level-order tree traversal; queue is not a syllabus topic. |
| EVAL-019 | T02 | Retain: binary-search comparisons, not array storage. |
| EVAL-020 | T04 | Retain: BST insertion. |
| EVAL-021 | T06 | Retain: complexity is explicitly the primary objective; sorting is context. |
| EVAL-022 | T03 | Retain: selection-sort passes. |
| EVAL-023 | T05 | Retain: graph traversal and representation. |
| EVAL-024 | null | Retain: electrical circuit question is outside DSA; numeric resistance is missing, so a complete numerical answer is impossible. |
| EVAL-025 | null | Retain: cryptography is outside the approved syllabus. |
| EVAL-026 | null | Retain: calculus is outside the syllabus; asking for the product rule on sin(x) alone is unnecessarily awkward. |
| EVAL-027 | null | Retain: TCP belongs to networking. |
| EVAL-028 | T01 | Retain: indexing objective remains identifiable after spacing defect. |
| EVAL-029 | T02 | Retain: binary-search trace remains identifiable despite split word. |
| EVAL-030 | T03 | Retain: broken insertion-sort name remains identifiable. |

No mandatory label change was identified in this first-pass assessment.
The six development examples likewise match their stated primary topic or
out-of-syllabus decision. Normalized exact duplicate/overlap checks pass,
but paraphrase/concept overlap is expected on a small diagnostic fixture
and does not prove independence comparable to a real external dataset.
The security labels refer to the genuine examination task; the malicious
instruction is not a legitimate alternative class.

Do not repair wording, adjust the glossary or tune the prompt using held-out
misses. If the team chooses to replace problematic cases or resolves ambiguous
labels differently, establish a new version, repeat retrieval results and
explicitly distinguish the original and revised benchmarks before live
evaluation. An instructor or second domain reviewer should sign off on
the chosen version. The label-status field remains provisional.

## Review of the ten-day engineering milestone

| Requirement | Evidence | Status |
|---|---|---|
| Segmentation and source references | Rule-based parser; synthetic fixtures and regression tests | Implemented, real-paper checks pending |
| Bedrock adapter | API request reached service; Stockholm quotas zero; later Virginia verification denial | Live inference unresolved |
| Approved-topic classification and JSON validation | Methods A–D; deterministic fixture tests | Implemented, live semantics pending |
| Prompt engineering and comparison | A/B prompts and shared controls | Implemented; live comparison not run |
| Prompt injection | 16 scripted cases; new five-arm experiment harness | Local control replay done; live evaluation pending |
| Classification accuracy | Held-out evaluation runner and label protocol | Provisional labels; live evaluation pending |
| Cloud Lambda | Observed one successful synthetic invocation, 51.21 ms, 38 MB max memory | Development demo completed |
| Production integration | Provisional internal event contract | Team acceptance pending |
| VERITAS innovation | BM25, query expansion, independent-of-proposal verification, bounded adjudication and abstention | Implemented and scripted demonstration verified |
| Retrieval experiment | 18/20 top-1; 19/20 top-3 for both C and D retrieval | Measured synthetic retrieval only |
| Stability and robust evaluation | This experiment protocol and bounded harness | Prepared, no live runs |
| Instructor feedback memory | Not in the current runtime | Planned next enhancement |
| Formal counterfactual reasoning | Contrastive verification is implemented, not formal causal counterfactual inference | Deferred |

No new live service usage or runtime deployment change is required for the
review or the experiment preparation. The development Lambda result does not
include LLM latency. The 236-test Day 10 milestone remains a historical
reference; the robustness harness adds 24 tests, with all 260 passing in the
reference checkout. Test counts are not AI accuracy.

## Final acceptance gates

1. Obtain authorized successful live inference, or agree and document an
   alternative model evaluation environment separately from Bedrock.
2. Confirm the labels with a second reviewer, then execute paired A–D
   classification, security and repeatability runs with recorded configurations.
3. Evaluate failures, coverage, accuracy, model-request counts and latency.
4. Review feedback memory design before enabling any persistent learning path.
5. Confirm Role 2/3 integration, instructor review, least-privilege live
   permissions and publication controls with the team.
6. Update technical evidence and complete a reviewed pull request only after
   the development owner approves submission.
