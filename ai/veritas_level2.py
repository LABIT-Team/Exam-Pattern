"""E2/E3 reuse E1's strict, bounded draft classifier with optional local ranking."""
from ai.benchmark_audit import canonical_hash
from ai.classifier import MAX_OUTPUT_TOKENS
from ai.level2_retrieval import HybridIndex, SelectedIndex
from ai.retrieval import DEFAULT_TOP_K
from ai.veritas_level1 import SYSTEM_PROMPT_E1, _classify_with_index

SYSTEM_PROMPT_LEVEL2=SYSTEM_PROMPT_E1+(
    " Semantic retrieval and rank fusion or reranking supplied these candidates. "
    "Candidate rank is not evidence or a probability of correctness. Neither "
    "a lexical nor semantic match alone establishes topic support. Abstain if "
    "the original approved descriptions do not clearly support the objective."
)


def classify_level2(document,syllabus,client_for,*,index,enrichment,arm,max_questions,max_calls,
                    development_examples=None,top_k=DEFAULT_TOP_K,max_output_tokens=MAX_OUTPUT_TOKENS):
    if (not isinstance(index,HybridIndex)
            or index.syllabus_fingerprint!=canonical_hash(syllabus)
            or index.enrichment_fingerprint!=canonical_hash(enrichment)):
        raise ValueError("Level 2 index must match the exact syllabus and enrichment version.")
    chosen=SelectedIndex(index,arm)
    return _classify_with_index(
        document,syllabus,client_for,index_factory=lambda:chosen,
        method=arm,prompt_version="E3-v1" if arm=="E3_rerank" else "E2-v1",
        system_prompt=SYSTEM_PROMPT_LEVEL2,max_questions=max_questions,max_calls=max_calls,
        development_examples=development_examples,top_k=top_k,max_output_tokens=max_output_tokens)
