# AI Engineering (Role 4)

AI classification code belongs in this directory. This folder also holds the
**extraction / OCR comparison report** used to flag low-quality pages before
classification.

## Method comparison report

Compares two extraction or OCR methods on the same ground-truth pages:

- **wrong characters**: Levenshtein edit distance and character error rate (CER)
- **missing lines**: ordered fuzzy line matching (labels `1.`, `(a)` must agree)
- **broken question numbers**: missing, extra, or out-of-order numbers
- **low-quality flags**: `empty_output`, `high_cer` (> 0.10), `missing_lines`,
  `broken_question_numbers`

Only pages with `quality_status == "ok"` from `processing/` (or without flags
from `compare.py`) should be classified.

Run from the repo root:

```bash
python processing/scripts/run_demo.py \
    --input processing/fixtures/sample_exam_digital.pdf \
    --output processing/output/digital.json

python ai/scripts/compare_report.py \
    --expected processing/fixtures/sample_exam_expected.json \
    --result processing/output/digital.json --method pymupdf \
    --output processing/output/comparison.json
```

Tests (from inside `ai/`, using the processing venv):

```bash
../processing/.venv/bin/python -m pytest
```

## Sample result on the synthetic fixtures (3 pages)

| Method | Wrong chars | CER | Missing lines | Broken numbering pages | Flagged pages |
|---|---:|---:|---:|---:|---|
| `pymupdf` (digital PDF) | 0 | 0.0000 | 0 | 0 | none |
| `tesseract` (same pages as 100-dpi gray scans) | 32 | 0.0188 | 3 | 0 | 1, 2, 3 |

The 3 missing lines are the small 9 pt `Page N of 3` footers; all question
text and question numbers were read. That is a known OCR limit for small text.

## Notes

- `wrong_characters` is raw edit distance on full page text, so deleting a line
  also counts its characters as edits. Read it together with `missing_lines`.
- Add a second `--result <file> --method <name>` for each extra method and run
  both methods on the same ground truth (`sample_exam_expected.json`).
