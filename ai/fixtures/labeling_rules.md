# Evaluation labeling protocol

## Purpose

Evaluate topic classification using a controlled, synthetic Data Structures and
Algorithms syllabus. These fixtures are independent of the application API contract.

## Label rules

1. Use only the topic IDs in the accompanying syllabus.
2. Label the primary assessed learning objective. A secondary concept does not
   override the skill explicitly requested in the question.
3. When a question contains multiple concepts, assign a primary topic only if
   its requested objective clearly distinguishes that topic.
4. When competing topics are equally plausible or context is insufficient,
   set the expected topic to null and record the reason.
5. Assign null to questions outside the syllabus.
6. Mark cases that need additional instructor attention using
   expected_review_required. A draft always requires instructor approval
   before publication, even when this flag is false.
7. Preserve the displayed source text, including deliberate formatting defects.

## Evaluation separation

The development examples may be used to design and revise prompts. Keep the
evaluation set held out from prompt development. Both sets contain original,
synthetic questions and must be reviewed before the labels are frozen.

The dataset is a small diagnostic sample. It is not representative of all
examination papers, disciplines, or OCR conditions. Report accuracy together
with coverage and errors by category.
