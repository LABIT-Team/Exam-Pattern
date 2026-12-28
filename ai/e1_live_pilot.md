# Stage 52 — VERITAS E1 private live-pilot candidate
**Team LABIT · Role 4 · 28 December 2026**

This patch adds a separate deployment candidate. The existing mock E1 Lambda
(`exampattern-member4-ai-e1-dev`) and baseline Lambda remain unchanged in AWS.
No live inference, credentials, registry with real course data or deployment
is included in this patch.

## What's implemented

- Reuses the previously evaluated E1 lexical retrieval, OCR assistance,
  objective cues, guard, candidate-restricted proposal and strict validation.
- New entrypoint `ai.e1_live_handler.lambda_handler`. Fixed GPT-OSS-20B via
  Mantle (us-east-1); at most one model request per invocation, 512 output-token
  ceiling, no automatic retry, provider switching or mock fallback.
- `health` (no inference); `live_smoke` (one fixed synthetic case, explicit
  server-side enable); `segment`/ `classify` (disabled by default).
- One pilot-course registry installed privately with the package. Its exact
  file bytes must match the server-side E1_REGISTRY_SHA256 pin. The request
  cannot supply model, syllabus, enrichment, approval state or limits.
- Complete extraction quality/page/text limits retained. Segmentation returns
  an extraction fingerprint and stable draft IDs; each classify operation
  selects one exact ID from the identical extraction. No silent truncation.
- Every returned question is a draft and must undergo instructor review.
  No automatic publishing, DB writes or frontend endpoint.

## Install and test without AWS

From the repository root after running this package's install_patch.py:

```powershell
python -m unittest ai.tests.test_e1_live_pilot -q
python -m unittest discover -s ai/tests -q
$Zip = "ai/results/e1_live_pilot_$(Get-Date -Format yyyyMMdd-HHmmss).zip"
python -m ai.build_e1_live_lambda --output $Zip
```

Build with **no registry** for the first controlled synthetic live smoke.
The archive includes only allowlisted runtime modules plus established synthetic
fixtures. The build prints its SHA-256 and contains no private exam PDFs,
credentials, model weights or benchmark ground truth. It does not deploy.

## Stage 53 cloud validation (not performed)

Use a NEW private function, proposed name `exampattern-member4-ai-e1-live-dev`,
with Python 3.14, the handler above, a reviewed execution role scoped to the
approved Mantle provider/model in us-east-1 and normal redacted logs.
Allow sufficient timeout for a bounded provider request; the existing 15-second
mock Lambda timeout was not tested with the provider's 30-second read timeout.
Do not modify the old mock function, add a public function URL or share credentials.

Start with E1_ENABLE_REAL unset or 0 and E1_ENABLE_LIVE_SMOKE unset or 0.
Invoke health first using the authorized AWS identity. Only after Role 1
approves model access and the cost guard, enable E1_ENABLE_LIVE_SMOKE=1 for a
single fixed synthetic smoke. No other request fields are allowed:

```json
{"schema_version":"e1-pilot-v1","operation":"health"}
```

```json
{"schema_version":"e1-pilot-v1","operation":"live_smoke"}
```

Pass criterion: actual provider invocation (not mocked), expected I01,
one live call, zero mock calls, is_mock=true, draft-only. A non-pass, model
access error, missing final output or wrong topic is not success. Record the
receipt without private content and disable the smoke after verification.

## Real-course configuration (Stage 54 approval gate)

The actual approved syllabus, supplementary terms and approval reference are
not available yet. Obtain them from Role 2 and the instructor, and confirm
authorized processing and cross-region transmission to us-east-1 with the
team. This is one concrete pilot course, not a multi-tenant system.

A private JSON registry must have these five top-level keys:

- schema_version: e1-pilot-registry-v1
- approval_reference: nonempty reference to actual instructor/team approval
- course_code: exact Role 3 paper course code
- syllabus: course_id, version, is_mock=false, status=approved, and topics
  with original topic_id, name, description (existing approved syllabus)
- enrichment: existing enrichment-v1 structure: matching course_id,
  syllabus_version, canonical syllabus_sha256, enrichment_version,
  is_mock=false, review_status=approved_supplementary, source and exactly
  one terms/objectives/distinction row per approved topic. Supplementary
  terms are not approved source evidence.

To get the canonical syllabus fingerprint (not the registry byte hash):

```powershell
python -c "import json,sys; from ai.benchmark_audit import canonical_hash; print(canonical_hash(json.load(open(sys.argv[1], encoding='utf-8-sig'))))" PATH_TO_APPROVED_SYLLABUS_JSON
```

The approved registry is separate from source control. Build a fresh package
with `--registry PATH_TO_PRIVATE_APPROVED_REGISTRY_JSON` only after approval.
The builder prints its registry_sha256; configure E1_REGISTRY_SHA256 to
that exact value. The registry hash pins configuration; it is not proof
that an instructor approved it. Keep E1_ENABLE_REAL=0 until the team
authorizes the backend caller, pilot inputs, cross-region data processing,
model permissions, per-paper/orchestration budget and review workflow.

Real operations (internal Lambda events, **not HTTP requests**):

1. segment: schema_version=e1-pilot-v1, operation=segment, course_id,
   syllabus_version, extraction_result (Role 3 v1, authorized by backend).
   Requires nonempty paper.authorized_by, checked course-code mapping,
   status=extracted, every page ok, and bounded input. A caller-supplied
   marker alone is not authentication: the backend must authenticate and
   authorize the instructor and paper before invoking this private Lambda.
2. classify: same fields plus operation=classify, question_id from segment,
   extraction_sha256 returned by segment. One exact leaf per invocation.
   Retain raw question and pages, candidate evidence, model provenance,
   review and draft status. A quality hold/no evidence can return without
   any model call. The caller tracks requested/processed IDs, handles failures
   and controls aggregate budget; the function does not manage cross-call
   deduplication, concurrency, full-paper limits or database updates.

Role 2/3 still need to confirm actual shared extraction, approved course
mapping and draft storage of question IDs, question/subquestion numbers,
source pages and classification provenance. Do not assume the current
backend request schema stores all of those fields. Do not publish any
synthetic or unreviewed records, even if a smoke succeeds.

## Limits

A local regression test fake provider is not a real Bedrock invocation.
The existing E1 benchmark remains synthetic, provisional, frozen and
unchanged. No claim of generalization to a real course, AWS model access
or completed backend integration is made. Stage 52 builds a candidate;
Stage 53 tests actual provider access and Stage 54 awaits team approval.
