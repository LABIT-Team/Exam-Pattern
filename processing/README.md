# PDF Processing (Role 3)

Turns authorized exam PDFs into page-numbered JSON with quality flags,
using PyMuPDF 2 for digital text and local Tesseract OCR for scans.

## Local setup

```bash
python -m venv processing/.venv
source processing/.venv/bin/activate
pip install -r processing/requirements.txt

# OCR binary (needed only for real scanned pages):
sudo apt install tesseract-ocr     # Ubuntu/Debian (if you have sudo)
brew install tesseract             # macOS
```

This workspace already has **Tesseract 5.5.0 installed without root** at
`~/.local/opt/tesseract`, via `apt-get download` + `dpkg-deb -x` of
`libleptonica6`, `libtesseract5`, `tesseract-ocr`, `tesseract-ocr-eng`, and
`tesseract-ocr-osd`, plus a wrapper at `usr/bin/tesseract` that sets
`LD_LIBRARY_PATH` and `TESSDATA_PREFIX`. `ocr.py` adds that bin folder to
`PATH` automatically, so no environment variables are needed.

Run tests from inside `processing/`:

```bash
python -m pytest
```

Run the demo (PDF → JSON):

```bash
python processing/scripts/run_demo.py \
    --input processing/fixtures/sample_exam_digital.pdf \
    --paper-id P001 --course-code SYN101 \
    --output processing/output/digital.json
```

## Modules

| File | Job |
|---|---|
| `src/contract.py` | Paper details, `PageText`, `PageQuality`, result builder |
| `src/validate.py` | Size (10 MB), `%PDF-` magic bytes, readability, page limit (50), encryption |
| `src/extract.py` | PyMuPDF 2 page-by-page text extraction, scan detection, mixed-content page detection |
| `src/ocr.py` | `TesseractOCREngine` (injectable `OCREngine` protocol for offline tests) |
| `src/quality.py` | Quality gate: empty, low text, garbled, broken within-page and cross-page question numbers |
| `src/status.py` | Status lifecycle: `uploaded → validating → queued → extracting → ocr → quality_check → extracted / needs_review / failed` |
| `src/upload.py` | `LocalUploadStore` with validation; `Storage` protocol for a future S3 store |
| `src/pipeline.py` | End-to-end `process_pdf(data, paper=..., ocr_engine=...)` |

## Shared data contract

Output matches `contracts/schemas/extraction_result.v1.schema.json` (part of
this PR for review by Roles 2 and 4; see `contracts/README.md`). **Only pages
with `quality_status == "ok"` should be sent to AI topic classification.**
`needs_review` and `rejected` pages are held back; Role 4's handoff accepts a
paper only when every page is `ok`. `processing/tests/test_contract.py`
validates every fixture result against the schema and the AI adapter's
invariants.

Two guards prevent incomplete text from being marked `ok`:

- **Cross-page question numbering** (`quality.py`): flags gaps, repeats, or
  pages with no detected numbers across page boundaries
  (`cross_page_missing_question_number`,
  `cross_page_duplicate_question_number`, `no_question_numbers`).
- **Mixed-content pages** (`extract.py`, `pipeline.py`): a page with a digital
  text layer plus substantial embedded image content
  (`image_coverage_ratio >= 0.10`) is marked `mixed_content_page` and held for
  review, because text inside the images was not read by PyMuPDF. Such pages
  are not OCR'd automatically; region OCR or Textract can resolve them later.

## GitHub Actions

`.github/workflows/tests.yml` runs the `processing` (including schema checks),
`ai`, and `backend` pytest suites on pull requests targeting `develop` and
`main`.

## Synthetic fixtures

All files in `fixtures/` are invented for development, marked
"SYNTHETIC SAMPLE EXAM - NOT A REAL EXAM". No real exam, answer key, or
personal information is included. Regenerate with:

```bash
python processing/scripts/make_sample_exam.py
```

| File | Purpose |
|---|---|
| `sample_exam_digital.pdf` | 3-page digital PDF, questions 1–8 with `(a)`/`(b)` parts |
| `sample_exam_scanned.pdf` | Same 3 pages as gray images, no text layer |
| `sample_exam_mixed.pdf` | Digital page 1, scanned page 2, digital page 3 |
| `sample_exam_empty.pdf` | Valid PDF with one blank page (quality gate test) |
| `sample_exam_zero_pages.pdf` | Valid PDF with zero pages (upload validation test) |
| `sample_exam_corrupt.pdf` | PDF header with broken body (corruption test) |
| `sample_exam_broken_numbers.pdf` | Missing + duplicated question numbers within one page |
| `sample_exam_cross_page_numbers.pdf` | Repeated + skipped question numbers across page boundaries |
| `sample_exam_mixed_content.pdf` | Digital text plus an embedded image containing unreadable question text |
| `sample_exam_expected.json` | Full ground-truth page text for comparison |

## Safety and AWS

- Private/authorized exam PDFs stay in local storage or S3 only, **never in git**
  (`.gitignore` blocks `*.pdf` except `processing/fixtures/*.pdf`).
- No AWS calls yet: validation, storage, and OCR run locally. A future
  `S3UploadStore` can implement the `Storage` protocol, and an OCR engine can
  implement `OCREngine`, without changing the pipeline.
- When wiring AWS: own credentials, MFA on, Free Plan only, check credits daily.
