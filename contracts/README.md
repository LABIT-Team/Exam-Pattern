# API Contracts

Shared API contracts and mock data are maintained here. Changes to `contracts/`
require a reviewed pull request; breaking changes require a new schema version.

## Extraction result v1

- Schema: [`schemas/extraction_result.v1.schema.json`](schemas/extraction_result.v1.schema.json)
- Producer: Role 3, `processing/src/pipeline.py` (`process_pdf`) via `processing/src/contract.py` (`build_result`)
- Consumers: Role 2 (Backend, paper processing jobs) and Role 4 (AI Engineering, document handoff)

### Classification boundary

`status` is `extracted`, `needs_review`, or `failed`. Each page carries
`quality_status` (`ok`, `needs_review`, `rejected`), `quality_reasons`, and
`question_numbers`. **Only pages with `quality_status == "ok"` are eligible
for AI topic classification.** Role 4's handoff is conservative: a paper is
accepted only when `status == "extracted"` and every page is `ok`, so
incomplete questions are never joined across withheld pages.

Known quality reasons produced before classification:

| Reason | Meaning |
|---|---|
| `empty_page` | No text extracted (rejected) |
| `garbled_text` | Too many replacement/control characters (rejected) |
| `low_text` | Fewer than 30 usable characters |
| `some_garbled_chars` | Minor garbling; needs a human check |
| `ocr_unavailable`, `ocr_failed` | Scanned page could not be read locally |
| `missing_question_number`, `duplicate_question_number`, `out_of_order_question_numbers` | Broken numbering within one page |
| `no_question_numbers` | Page has no detected question numbers while the paper does |
| `cross_page_duplicate_question_number`, `cross_page_missing_question_number` | Question numbers repeat or skip across a page boundary |
| `mixed_content_page` | Digital text plus substantial embedded image content; the image text was not read |

### Invariants checked by CI

`processing/tests/test_contract.py` validates pipeline output against the JSON
Schema and checks the invariants expected by the AI extraction adapter:
`schema_version == "1.0"`, allowed enums, sequential 1-based `page_number`
values, nonnegative `char_count`/`line_count` matching `text`, integer-only
`question_numbers`, and a `summary` that matches the page records.

### Limits to align before integration

| Side | Limit |
|---|---|
| Role 3 extraction | 10 MB, at most 50 pages |
| Role 4 AI Lambda event | at most 20 pages, 64,000 extracted text characters |

A paper within Role 3 limits can exceed Role 4's current event limits; the
handoff reports this explicitly rather than truncating the paper.

### Confirmation status

| Consumer | Status | Contact |
|---|---|---|
| Role 2 Backend | Pending explicit sign-off on paper/job status mapping and draft storage | Backend and data |
| Role 4 AI Engineering | Pending explicit sign-off on v1 fields, quality reasons, and page/text limits | AI engineering |

The schema and invariants above are implemented and tested in this PR; the two
consumer sign-offs must be recorded by their respective role owners before
production integration.
