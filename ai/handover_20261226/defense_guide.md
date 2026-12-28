# AI Engineering defense — quick guide

## 75-second explanation

Our problem is tagging past exam questions by syllabus topic without inventing
topics or automatically publishing uncertain labels. We segment ordered exam
text and preserve original source pages. VERITAS E1 performs selective OCR
normalization and prompt screening, retrieves three course-specific candidates
with enriched BM25 and asks the LLM for one valid topic or abstention.
Validation rejects invalid responses, and all suggestions stay drafts for
instructor approval.

We compared Method C, E1 and extra-verification E4 with GPT-OSS-20B. On 48
synthetic classification cases E1 achieved 43 correct decisions (89.58%),
versus 32 for C and 42 for E4. It gave the best overall accuracy here with
fewer calls than E4. These are exploratory synthetic results, not independent
real-exam accuracy. Our 495 tests passed and the separate AWS Lambda processed
12 scripted questions with zero live model calls, preserving source
references. Live production integration requires reviewed course data and
team approval.

## Demo using saved evidence (no new inference needed)

1. Show Role 3 synthetic extraction or fixed local fixture.
2. Show saved cloud smoke summary: 12 leaves, sources retained, 12 mock calls,
   no live calls.
3. Show one question's candidate retrieval and selected syllabus evidence.
4. Explain mandatory instructor approval, regardless of review_required.
5. Show measured C/E1/E4 benchmark table; distinguish mock plumbing from accuracy.
6. Explain residual false accepts, attack drafts, and production gates.

## Likely questions

**What is the AI contribution?** A syllabus-constrained LLM classifier with
custom retrieval, validation, abstention and controlled evidence. BM25, OCR
cleanup, guard rules and validation are deterministic.

**Did you train the model?** No. We used a pretrained model and developed
prompting, retrieval, orchestration and evaluation.

**Why not use the whole syllabus?** Retrieval reduces irrelevant context and
limits candidate labels. It may miss the correct topic, so we measure recall
separately.

**Why E1 rather than E4?** E1 43/48 versus 42/48 correct, and 42 versus 81
evaluation calls. E4 has higher selective accuracy (91.67% vs 87.50%) but
lower coverage and slightly lower overall accuracy.

**Why is 97.22% not overall accuracy?** E1's candidate recall@3 and labeled
accuracy were both 35/36 in this particular benchmark. Overall decision
accuracy includes 12 expected-null cases: 43/48 = 89.58%.

**How safe is it?** E1 withheld 10/12 attacks but two produced classified
drafts. Four of 12 null cases were falsely accepted. Guard screening and
schema validation are not truth verification; mandatory human approval.

**How is uncertainty handled?** No positive evidence, blocked input, invalid
model output and an unclassified proposal are distinct hold/error states.
There is no approved calibrated confidence threshold; lexical scores are
not probabilities.

**What is original?** The integrated, bounded and auditable classification
workflow and comparative engineering evaluation. Do not claim established
methods such as BM25, RAG or verification are new algorithms.

**Is the deployed Lambda live AI?** No. The live experiment ran separately
using the developer's provider. The new Lambda is mock-only, classify is
disabled and inputs are synthetic.

**Does it predict upcoming exams?** No. It organizes historical topics;
analytics must use approved published records only.

**Next?** Confirm cross-role contracts, review real course syllabus and
enrichment, independently label representative authorized exam samples,
evaluate and authorize limited live integration if required.
