# PR preparation — Role 4

**Suggested title:** feat(ai): add evidence-guided draft classification and VERITAS E1 mock candidate

## Summary
- Hierarchical segmentation and evidence-preserving draft classification.
- Structured prompting, lexical candidate retrieval, guard and abstention,
  bounded verification research arms.
- Versioned enriched BM25, selective OCR normalization and fixed team synthetic extraction.
- Frozen C/E1/E4 comparative benchmark and reproducible metrics.
- Selected E1 provisional draft-only candidate and separate mock-only Lambda.

## Evidence
- 495 automated tests passed in developer checkout.
- Exploratory synthetic live comparison: 48 classification questions,
  24 security questions, 12 behavioral pairs; 96 unique holdout questions.
  C 32/48, E1 43/48, E4 42/48 correct decisions. Provisional labels,
  one model/one run per arm; not real-course performance.
- E1 cloud synthetic smoke: 12 scripted classifications, 0 invalid outputs,
  12 mock and 0 live generations; source pages/raw draft preserved;
  publication disabled.
- Current report, integration contract and aggregate evidence:
  ai/handover_20261226/.

## Risks
E1 falsely accepts four of 12 null cases and yields two classified attack
drafts of 12. Instructor approval required for every question. Mock Lambda
has no live classification endpoint. Real-course authorization, independent
evaluation and cross-role approval pending.

## Review before merge
Confirm Role 4 / Issue #6 requirements, shared contracts, CI and integration
obligations. No production claim.

---

### Local review steps (read-only)

    git branch --show-current
    git status --short
    git diff --stat
    git diff --cached --stat

If branch is main or has other members' changes, stop and ask the mentor
which feature branch to use. Do not reset, clean, stash or force push.
Do not stage broad paths until reviewed.

Exclude generated ai/results/, deployment ZIPs, raw receipts, unapproved
exam/real syllabus data, credentials, .env, virtual environments, model
caches, bytecode, account identifiers and private logs. The curated aggregate
release_evidence.json in this directory is deliberate team-review evidence,
not raw benchmark logs. Review all staged paths and content.

Stage only explicitly reviewed source/docs/tests and necessary synthetic
fixtures. Obtain current status/branch first, then construct exact git add
list; do not use git add . or git add -A indiscriminately. No Git push,
PR opening, merge or deployment action performed by this package.
