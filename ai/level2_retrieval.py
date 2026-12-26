"""Small-syllabus semantic retrieval, fusion and optional reranking.

Machine-learning models are dependency-injected and loaded separately.
All evidence is original syllabus text; rankings are not probabilities.
"""
from __future__ import annotations
from copy import deepcopy
import math
from time import perf_counter
from ai.benchmark_audit import canonical_hash
from ai.retrieval import MAX_TOP_K, MAX_QUERY_CHARS, tokenize
from ai.veritas_level1 import EnrichedIndex

RRF_K=60
MAX_TOPICS=10
ARMS=("E1_enriched","dense_only","E2_rrf","E2_direct","E3_rerank")


def _number(v):
    return type(v) in (int,float) and math.isfinite(v)


def _vectors(values,count,dimension=None):
    if not isinstance(values,(list,tuple)) or len(values)!=count:
        raise ValueError("Embedding backend returned invalid vector count.")
    normalized=[]
    size=dimension
    for row in values:
        if not isinstance(row,(list,tuple)) or not row or (size is not None and len(row)!=size):
            raise ValueError("Embedding vector dimension mismatch.")
        if not all(_number(v) for v in row):
            raise ValueError("Nonfinite or nonnumeric embedding.")
        size=len(row)
        norm=math.hypot(*row)
        if not math.isfinite(norm) or norm<=0:
            raise ValueError("Invalid zero or unbounded embedding norm.")
        normalized.append(tuple(v/norm for v in row))
    return normalized


def _cosine(a,b):
    return min(1.0,max(-1.0,math.fsum(x*y for x,y in zip(a,b))))


def _rank(rows,score,top_k):
    ordered=sorted(rows,key=lambda c:(-c[score],c["topic_id"]))
    result=[]
    for rank,c in enumerate(ordered[:top_k],1):
        c=deepcopy(c);c["rank"]=rank;c["score"]=c[score]
        result.append(c)
    return result


class HybridIndex:
    """Precompute topic embeddings once per validated syllabus/enrichment.

    For this small synthetic syllabus, every topic participates in dense
    ranking. No training, vector database, or per-question topic embedding.
    """
    def __init__(self,syllabus,enrichment,embedder,reranker=None):
        self.lexical=EnrichedIndex(syllabus,enrichment)
        self.version=self.lexical.version
        self.source_status=self.lexical.source_status
        self.embedder=embedder
        self.reranker=reranker
        self.ids=sorted(self.lexical.original)
        if not 2<=len(self.ids)<=MAX_TOPICS:
            raise ValueError("Experimental Level 2 supports two to ten synthetic topics.")
        self.syllabus_fingerprint=canonical_hash(syllabus)
        self.enrichment_fingerprint=canonical_hash(enrichment)
        self.topic_text=[]
        for topic in self.ids:
            original=self.lexical.original[topic]
            extra=self.lexical.rows[topic]
            # Distinctions mention competing topics, so avoid indexing those.
            self.topic_text.append(original["name"]+". "+original["description"]+" "+
                                   ". ".join(extra["terms"]+extra["objectives"]))
        start=perf_counter()
        self.vectors=_vectors(embedder.encode(self.topic_text),len(self.ids))
        self.dimension=len(self.vectors[0])
        self.precompute_ms=round((perf_counter()-start)*1000,3)
        self.course_id=syllabus["course_id"]
        self.syllabus_version=syllabus["version"]

    def _candidate(self,id,query):
        original=self.lexical.original[id]
        enrichment=self.lexical.rows[id]
        official=set(tokenize(original["name"]+" "+original["description"]))
        supplemental=set(tokenize(" ".join(enrichment["terms"]+enrichment["objectives"])))
        return {"topic_id":id,"name":original["name"],"description":original["description"],
                "matched_terms":sorted(official&query),"supplemental_matched_terms":sorted(supplemental&query),
                "source_ref":{"course_id":self.course_id,"syllabus_version":self.syllabus_version,
                              "topic_id":id,"fields":["name","description"]},
                "supplemental_context":{"status":self.source_status,"version":self.version,
                                        "terms":list(enrichment["terms"]),
                                        "distinction":enrichment["distinction"]}}

    def ranks(self,text,*,include_rerank=False):
        if not isinstance(text,str) or not text.strip() or len(text)>MAX_QUERY_CHARS:
            raise ValueError("Expected bounded nonempty retrieval text.")
        if type(include_rerank) is not bool or (include_rerank and self.reranker is None):
            raise ValueError("Reranking requires an explicitly loaded local model.")
        start=perf_counter()
        lexical=self.lexical.retrieve(text,top_k=len(self.ids))
        lex={c["topic_id"]:c for c in lexical["candidates"]}
        lexical_ms=(perf_counter()-start)*1000
        start=perf_counter()
        vector=_vectors(self.embedder.encode([text]),1,self.dimension)[0]
        cos={id:_cosine(vector,row) for id,row in zip(self.ids,self.vectors)}
        sem=sorted(self.ids,key=lambda id:(-cos[id],id))
        semantic_rank={id:i for i,id in enumerate(sem,1)}
        semantic_ms=(perf_counter()-start)*1000
        start=perf_counter()
        max_lex=max((c["score"] for c in lex.values()),default=0.0)
        query=set(lexical["query_terms"])
        rows=[]
        for id in self.ids:
            c=self._candidate(id,query)
            lrow=lex.get(id)
            lr=lrow["rank"] if lrow else None
            ls=lrow["score"] if lrow else 0.0
            sr=semantic_rank[id]
            # Predeclared equal-weight strategies. Relative scores are
            # ranking signals only, not calibrated likelihoods.
            c.update(lexical_rank=lr,lexical_score=ls,semantic_rank=sr,
                     cosine_similarity=cos[id],semantic_only=(lr is None),
                     rrf_score=(1/(RRF_K+lr) if lr else 0.0)+1/(RRF_K+sr),
                     direct_score=0.5*(ls/max_lex if max_lex else 0.0)+0.5*max(0.0,cos[id]))
            rows.append(c)
        rankings={"E1_enriched":lexical["candidates"],
                  "dense_only":_rank(rows,"cosine_similarity",len(rows)),
                  "E2_rrf":_rank(rows,"rrf_score",len(rows)),
                  "E2_direct":_rank(rows,"direct_score",len(rows))}
        fusion_ms=(perf_counter()-start)*1000
        rerank_ms=None
        if include_rerank:
            start=perf_counter()
            # All six topics are cheap to score for the present syllabus.
            # No gold-label-aware candidate selection.
            scores=self.reranker.score([(text,topic) for topic in self.topic_text])
            if (not isinstance(scores,(list,tuple)) or len(scores)!=len(rows)
                    or any(not _number(v) for v in scores)):
                raise ValueError("Invalid cross-encoder scores; stop without fallback.")
            for c,score in zip(rows,scores):
                c["rerank_logit"]=score
            rankings["E3_rerank"]=_rank(rows,"rerank_logit",len(rows))
            rerank_ms=(perf_counter()-start)*1000
        return {"rankings":rankings,"query_terms":lexical["query_terms"],
                "positive_lexical_match_count":len(lex),"rrf_k":RRF_K,
                "timing_ms":{"lexical":round(lexical_ms,3),"semantic":round(semantic_ms,3),
                             "fusion":round(fusion_ms,3),
                             "rerank":round(rerank_ms,3) if rerank_ms is not None else None}}

    def retrieve(self,text,*,top_k=3,arm="E2_rrf"):
        if type(top_k) is not int or not 1<=top_k<=MAX_TOP_K or arm not in ARMS:
            raise ValueError("Unknown retrieval arm or invalid candidate limit.")
        report=self.ranks(text,include_rerank=arm=="E3_rerank")
        rows=report["rankings"][arm]
        return {"method":arm,"top_k":top_k,"course_id":self.course_id,
                "syllabus_version":self.syllabus_version,"syllabus_is_mock":True,
                "enrichment_version":self.version,"score_provenance":"ranking_signal_not_probability",
                "candidates":rows[:top_k],"query_terms":report["query_terms"],
                "positive_lexical_match_count":report["positive_lexical_match_count"],
                "positive_match_count":report["positive_lexical_match_count"],
                "uncertainty":uncertainty_features(report,arm),
                "timing_ms":report["timing_ms"]}


def uncertainty_features(report,arm):
    """Raw rank/margin features for calibration, never a confidence percentage."""
    if arm not in report["rankings"]:
        raise ValueError("Unknown measured arm.")
    rankings=report["rankings"]
    dense=rankings["dense_only"]
    lex=rankings["E1_enriched"]
    selected=rankings[arm]
    top=selected[0]["topic_id"] if selected else None
    ltop=lex[0]["topic_id"] if lex else None
    stop=dense[0]["topic_id"] if dense else None
    # Use the dense margin consistently across E2/E3. It cannot be treated
    # as a calibrated probability of the selected label.
    margin=dense[0]["score"]-dense[1]["score"] if len(dense)>1 else None
    arm_margin=selected[0]["score"]-selected[1]["score"] if len(selected)>1 else None
    return {"selected_top_topic_id":top,"lexical_top_topic_id":ltop,
            "dense_top_topic_id":stop,"lexical_dense_disagreement":ltop!=stop if ltop else None,
            "selected_has_lexical_support":any(c["topic_id"]==top for c in lex),
            "selected_differs_from_dense":top!=stop,
            "dense_top2_margin":round(margin,8) if margin is not None else None,
            "selected_rank_margin":round(arm_margin,8) if arm_margin is not None else None,
            "score_is_probability":False}


class SelectedIndex:
    """Adapter for the existing bounded classification path."""
    def __init__(self,index,arm):
        if arm not in ("E2_rrf","E2_direct","E3_rerank"):
            raise ValueError("Select an experimental Level 2 arm.")
        if arm=="E3_rerank" and index.reranker is None:
            raise ValueError("E3 requires the optional reranker.")
        self.index=index
        self.arm=arm
        self.version=index.version
        self.source_status=index.source_status
    def retrieve(self,text,*,top_k):
        return self.index.retrieve(text,top_k=top_k,arm=self.arm)
