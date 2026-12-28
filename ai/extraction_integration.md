# Provisional Role 3 extraction integration

Source: LABIT-Team/Exam-Pattern PR #12, branch `data-processing`,
`contracts/schemas/extraction_result.v1.schema.json`,
`processing/src/contract.py` and `processing/src/pipeline.py`.
This is a local integration bridge pending team contract review. It does not
modify the shared extraction schema or the deployed Lambda handler.

## Mapping

The backend verifies paper authorization and supplies the expected external
course code, canonical course ID, and explicit synthetic-data provenance.
The bridge maps `paper.paper_id` to `document.paper_id`, uses the authorized
course ID, and preserves each page's text and number exactly.

A paper with upstream status `failed` or `needs_review` is retained upstream
for review. In this first integration, a complete extracted paper is eligible
only when all its pages are acceptable, present and ordered. This avoids
joining incomplete questions across withheld pages. Instructors can correct
extraction and resubmit. Partial-paper classification requires a defined
boundary policy; the bridge does not discard bad pages or guess missing text.

The current AI event accepts up to 20 pages and 64,000 text characters while
Role 3 permits 50 PDF pages. The bridge returns a reason when those AI limits
are exceeded, preserving the upstream data. The team should align deployment
limits or implement careful larger-document handling. The serialized event
size and other handler limits still apply.

## Integration evidence

The actual Role 3 data-contract builder and quality assessor from the PR
were run offline on the three-page team synthetic expected-text fixture.
All three pages were rated acceptable. The adapter accepted the resulting
extraction JSON and segmentation produced 12 leaf questions. No live model
was called in this check.

The check identified a remaining segmentation issue: repeated page headers
and footers can appear in question text and cause spurious adjacent-page
references. This occurred on questions 3 and 6 in the team fixture. The
adapter intentionally preserves the original text; header/footer handling
must be tested and corrected in normalization before treating segmentation
provenance as fully verified. The synthetic test course mapping is not a
production course authorization or an approved syllabus.

## Outstanding coordination

- Role 2: authoritative mapping, syllabus provenance, draft storage and
  review handling for papers that are held.
- Role 3: agree page and text limits, quality correction and resubmission.
- Role 4: verify header/footer handling and question boundaries on team
  examples before live classification of extracted papers.
- Role 5: display review state and permit corrections before publication.

## Stage 22 follow-up

The team digital synthetic PDF was subsequently extracted locally with
PyMuPDF 1.26.6. All three page texts matched the team expected text after
trimming boundary whitespace. The actual Role 3 quality and contract
functions produced three `ok` pages. The new optional local handoff
(`ai.extraction_handoff.prepare_handoff`) calls the conservative boundary
normalizer before invoking the existing segment operation. The original
extraction and earlier raw adapter are unchanged. All 12 leaf questions
now have their expected page references on this fixture. See
`ai/team_handoff.md` for the exact integration scope and limitations.
