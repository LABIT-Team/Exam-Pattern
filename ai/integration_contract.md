# AI integration event contract (proposed v0.1)

## Scope and ownership

Role 3 provides ordered extracted page text and Role 2 provides the
authorized course syllabus. The AI component returns draft question records
with topic labels or null, page provenance and review metadata. This is a
provisional internal direct Lambda invocation contract, not a public API or
a finalized database schema.

The shared repository's current
[`contracts/mocks/questions.json`](../contracts/mocks/questions.json)
defines five example fields: `id`, `paper_id`, `prompt`, `status`, and
`topic_id`. These fields are preserved. Additional fields, including
`question_number`, `source_pages`, `review_required`, `is_mock` and
`classification`, require agreement with Roles 2 and 3 before production
integration. No shared contract is modified by this module.

## Operations

All invocations use a JSON object with `schema_version: "0.1"` and an
`operation` value.

### Smoke test

```json
{"schema_version":"0.1","operation":"smoke_test"}
```

Executes fixed packaged synthetic data through segmentation and VERITAS
using exact scripted response fixtures. No caller-supplied model
responses or examination text are accepted. This operation is always
offline with respect to Bedrock.

### Segmentation

```json
{
  "schema_version": "0.1",
  "operation": "segment",
  "document": {
    "paper_id": "SYNTH-PAPER-01",
    "course_id": "SYNTH-DSA",
    "is_mock": true,
    "pages": [
      {"page_number": 1, "text": "1. Explain indexed array access."}
    ]
  }
}
```

Pages must be positive, unique and increasing. The deployment accepts
at most 20 pages, 64,000 extracted-text characters, 100 segmented questions,
and 256,000 serialized event bytes. These are application guardrails,
not Lambda service quotas. The result preserves the draft status,
original text context and page references, with `topic_id: null`.
No model is invoked.

### Live classification (disabled by default)

A trusted backend may request a classification of one exact question
identifier returned by segmentation, using the same extracted document.
The event contains exactly the following keys:

- `schema_version`, `operation: "classify"`, `document`: as above.
- `syllabus`: approved, versioned syllabus object with matching course
  identity and explicit synthetic-data provenance.
- `question_id`: the exact ID produced by segmentation.
- `method`: A, B, C or D.
- `max_calls`: explicit integer from one to three.

The live operation is disabled unless the deployment configuration
`AI_ENABLE_LIVE` is explicitly true. The caller cannot enable it, change
model configuration, override screening, or provide scripted responses.
The SDK uses the Lambda execution role; no local login profile or static
credentials are packaged. The remaining execution deadline is checked
before inference. Method D uses at most the requested budget and may abstain
if verification cannot complete. Other methods use at most one request.
The supplied document is segmented again for stable question identity;
only the requested record is classified. Results report source-question
count, processed count, unprocessed count and selected question ID.

The backend must authenticate and authorize the caller and supply the
approved syllabus. This module does not itself establish syllabus
approval, tenant isolation or database access permissions. The present
development glossary and development-example fixture are synthetic and
are not used for arbitrary caller-provided real classifications. Production
prompt and glossary management remain future integration work.

## Result and failure handling

Successful invocation returns an object with `ok: true`, `schema_version`,
`operation` and `result` (a structured result containing question records).
All questions continue to require instructor approval before publication.
The additional review flag signals special attention; it is not permission
to publish. Synthetic inputs and scripted inference are labeled separately;
live mode rejects mock inference provenance.

Failure returns `ok: false` with a structured `error.code` and safe message.
Direct Lambda invocation transport success alone is insufficient; callers
must also inspect `ok` and Lambda's invocation metadata. Provider errors
do not cause automatic functional retries or mock substitution. Model errors
are sanitized, and original examination data is not written to logs.
No database writes, publication, external endpoint or authorization
configuration is performed by the AI module.

## Integration checklist

1. Role 3 confirms page ordering, text encoding, paper/course identifiers and
   extraction failure handling.
2. Role 2 confirms syllabus version, approved topic IDs, draft storage mapping
   and review rules.
3. Role 1 supplies deployment execution role, function configuration and
   service-to-service invocation permissions.
4. Confirm accepted payload sizes, batching, authorization and error handling.
5. Run a shared integration test on authorized input before any deployment
   is described as production-ready.
