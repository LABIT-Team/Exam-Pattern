# Instructor feedback memory — development prototype

## Objective

Use previously reviewed classifications as bounded contextual examples
for future draft decisions. The module demonstrates review-aware
retrieval, not automatic learning, model fine-tuning, or instructor
authentication. All review events and question texts in the demonstration
are explicitly synthetic. The deployed Lambda and the published-data
contract are unchanged.

## Memory record and lifecycle

The development memory is a versioned JSON snapshot of review events.
Every event identifies a question, source paper, previous topic,
reviewed topic, review state, revision and simulated reviewer. The
snapshot binds all records to a course and exact syllabus version.

Only the latest approved revision is eligible. A later pending, rejected
or revoked revision supersedes an earlier approval; there is no fallback
to the previous label. Revisions are sequential and must preserve the
original question text, source paper and previous topic. Invalid topic
identifiers and duplicate or missing revisions are rejected. The
prototype validates a local revision history; it is not a persistent
transactional audit store.

## Selection and inference

1. Validate the current synthetic draft, syllabus, prior examples and
   memory record history.
2. Protect development and evaluation data from feedback contamination.
   Match protected identifiers, source papers, normalized text and
   high-overlap lexical duplicates. Reject feedback mode for protected
   target questions.
3. Exclude non-approved latest revisions, suspicious instruction
   markers, the current question or its source paper, and feedback
   labels outside the retrieved candidate set. A screened or no-evidence
   target receives no feedback.
4. Rank remaining records using Jaccard similarity of normalized
   retrieval tokens. Require at least two shared terms and similarity
   of at least 0.18. Select at most two records; the combined context
   cannot exceed the existing eight development-example limit.
5. Convert selected examples into the existing validated prompt format,
   forwarding only question text and reviewed topic ID. Retain audit
   identifiers and selection reasons outside the model prompts.
6. Run the existing VERITAS controller. A recalled label does not
   expand the permitted syllabus candidates or override validation,
   abstention, draft status, or instructor review.

The reviewer identity and previous AI label are audit metadata, not
model instructions. Selection uses a deterministic lexical similarity
heuristic, not a learned retriever or proof of semantic equivalence.
Simple normalization and high-overlap checks do not guarantee detection
of semantic paraphrases or all injection attempts. Independent data
partitioning and access controls remain necessary.

## Reproducible synthetic demonstration

From the repository root:

```bash
python -m ai.feedback_memory --output ai/results/feedback_demo.json
python -m unittest discover -s ai/tests -q
```

Ten synthetic events represent nine distinct question records. Two approved
examples are selected: one simulated correction from T01 to T02 and one
simulated confirmation of T02. Seven latest records are excluded.
The rejected records exercise pending review, revoked approval, suspicious
text, low similarity, held-out overlap, same-paper and duplicate-query
restrictions. One deliberate protected duplicate is a negative test and
is never supplied to the model.

The selected examples expand prompt context from six to eight examples.
Both proposal and verification receive this context in the scripted
demonstration. Two mock generations return T02; the question remains a
draft with the source page preserved. No live request, actual instructor
approval, measured classification improvement or production storage
operation is represented.

## Production integration requirements

The backend must own authentication, instructor/course authorization,
approved review events, persistence and audit history, syllabus versions
and publication. The AI module must not trust a caller-supplied
reviewer identity or approval flag. A review is not a model-training
permission; only separately authorized, appropriately partitioned
examples may be eligible as context. Resolve revisions and revocations
transactionally in the backend. Keep real examination material and
reviewer identities out of public fixtures, model-visible metadata,
and logs unless specifically authorized and necessary.

Before production use, agree with the backend owner on review-event
schema, example retention and revocation, tenant isolation, and
independent evaluation partitions. Run a controlled comparison of the
same model and cases with and without eligible feedback to measure
accuracy changes, context size and latency. The original frozen
comparative benchmark remains unchanged. Do not report improvement
from this scripted demonstration.
