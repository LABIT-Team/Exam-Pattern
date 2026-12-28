# Stages 23–24: draft handoff and local integration evidence

## Verified source interfaces (26 December 2026)

- Role 3: LABIT-Team/Exam-Pattern PR #12, branch data-processing,
  extraction schema 1.0 and the quality/status contract.
- Role 2: issue #4 requires model and prompt provenance, separate AI and
  instructor labels, authorized corrections and publication.
- Role 5: issue #7 requires draft review, source text/pages, AI suggestion vs
  instructor approval, uncertain-question filtering and correction before publish.
- Shared five-field question mock: id, paper_id, prompt, status, topic_id.
  No backend or instructor implementation branch was visible in the inspected
  repositories' branch list. No finalized shared persistence/API integration
  is claimed. Roles 2 and 5 must confirm the mapping below.

## Proposed internal sequence

1. Backend authorizes the requesting instructor, paper and course, and
   resolves an approved version of its syllabus.
2. PDF processing delivers extraction v1.0.
3. Backend invokes the local preparation bridge with the authorized mapping
   and explicit input provenance. Retain the complete original extraction
   and normalization audit privately. Review held papers without calling AI.
4. Persist or replay the same prepared document, with its normalization
   version, for segment and classify operations. Do not mix IDs produced
   from different document versions. Use the current internal Lambda
   event contract v0.1. Live remains disabled until authorized deployment.
5. Store draft question output, AI suggestion, model and prompt metadata,
   syllabus version and source page references. Instructor corrections
   and approval are separate backend-owned state transitions.
6. Role 6 analytics consumes published, instructor-approved labels only.

```python
from ai.extraction_handoff import prepare_handoff

handoff = prepare_handoff(
    extraction,
    expected_course_code=authorized_course_code,
    course_id=canonical_course_id,
    is_mock=explicit_source_provenance,
)
if handoff["ready"]:
    prepared_document = handoff["document"]
    draft_questions = handoff["segmentation"]["questions"]
else:
    review_reasons = handoff["reasons"]
```

This is a Python integration function, not a public API or authorization check.
The selected document is event-ready; the backend must retain the original
extraction and store/compare the same document revision across requests.
Raw text and normalization audit are private, not public logs.

## Proposed field mapping to Role 2 and display in Role 5

| AI output | Backend / frontend handling |
|---|---|
| id, paper_id, question_number | stable question identity within a document revision |
| prompt, source_pages | display source text and page references to authorized reviewer |
| status = draft | never auto-publish |
| topic_id | AI suggestion only; store separately from instructor final topic |
| review_required, segmentation_notes, classification.status/notes | review queue and uncertainty reason |
| classification.model_id, result.prompt_version, result.method | model and prompt audit |
| result.syllabus_version, classification.selected_evidence | versioned syllabus and evidence where available |
| is_mock, classification.model_is_mock, result.inference_mode | distinct input and inference provenance |

On initial ingest, the instructor's final topic and approval are unset.
Even when review_required is false, it does not mean approved. A draft
with a null topic should remain visible to the instructor for review.
Field names for backend storage and authorization are pending Role 2 approval.

## Boundary preparation

The adapter preserves the exact raw page text. The separate normalizer
creates a segmentation copy; recognized page counters, the team synthetic
fixture's exact footer/end markers and repeated verified identity headers
are omitted at layout boundaries. An identical repeated exam-wide
instruction immediately preceding a new question may be removed only when
associated with the verified repeated header. First-page instructions stay
in the preamble. Arbitrary repeated body text, unique instructions and
unrecognized headers are retained. Every omitted line has its original page,
1-based line index, reason and visible text in the private audit. Existing
baseline segmentation and classification paths are unchanged.

This is deliberately narrow format coverage, not generic OCR repair or a
layout model. Unrecognized boundary metadata can still affect segmentation
and must be manually reviewed. Source page numbering alone does not locate
exact bounding boxes. Do not use the synthetic fixture-specific rules for
real input. A nonempty extraction containing no actual exam questions still
requires instructor review. Oversized, partial and flagged extractions
remain held by the extraction adapter.

## Integration fixture and evidence

Source PDF: data-processing/processing/fixtures/sample_exam_digital.pdf
Git blob SHA a5b422cccbb3c337c1983f48f3c744fcbe429456. Expected text:
processing/fixtures/sample_exam_expected.json, blob
e59dbcaf8d373df820a63777a7521f47d2ba3ddd.

I extracted the actual three-page PDF with PyMuPDF 1.26.6, then used the
Role 3 contract builder and quality assessor to generate
`fixtures/team_synthetic_extraction.json`. All three pages matched the
team expected text after stripping leading/trailing page whitespace, and
all three passed Role 3's quality gate. The packaged fixture is a
synthetic extraction snapshot; routine tests do not require PyMuPDF or OCR.
The supplied syllabus is a separate integration-test-only synthetic
syllabus, not the team's approved syllabus or a new benchmark.

- Source: 3 pages, 8 numbered main questions, 12 leaf questions.
- Before normalization: question 3 incorrectly referenced pages 1 and 2;
  question 6 incorrectly referenced pages 2 and 3. Final subquestion also
  carried synthetic footer text.
- After normalization: 12/12 expected leaf source-page references verified,
  including true multi-page continuation in an independent regression test.
  Thirteen layout lines removed from the segmentation copy with audit.
- Method C: 12/12 scripted labels accepted, all remained drafts; 12 mock
  generations, zero live requests. This verifies plumbing and valid-output
  handling, not measured classifier accuracy or robustness.
- No Git write, AWS operation, database integration or deployed API call.

```powershell
& $Python -m unittest discover -s ai/tests -q
& $Python -m ai.integration_smoke --output "ai/results/team_integration_$(Get-Date -Format yyyyMMdd-HHmmss).json"
```

Next: confirm the shared field and approval mapping with Roles 2 and 5;
align limits and page quality handling with Role 3. Backend authorization,
database storage, frontend review, approved real samples, deployment of the
Mantle provider and end-to-end live evaluation remain separate gates.
