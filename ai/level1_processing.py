"""Conservative, auditable preprocessing for VERITAS Level 1.

Hints are not labels. The raw question remains the authoritative input.
No automatic topic assignment or external model call occurs here.
"""
from __future__ import annotations
import re
import unicodedata

from ai.prompting import scan_question
from ai.retrieval import MAX_QUERY_CHARS

NORMALIZATION_VERSION = "ocr-selective-v1"
OBJECTIVE_VERSION = "objective-cues-v1"
GUARD_VERSION = "guard-context-v2"

# Explicit domain vocabulary. Do not join arbitrary OCR fragments, rewrite
# mathematical operators, or normalize all spacing in code-like content.
_WORDS = ("array","binary","linear","search","insertion","selection","merge",
          "sorting","sort","complexity","asymptotic","breadth","midpoint",
          "element","elements","postorder","preorder","inorder","graph","tree",
          "bfs","dfs","bst")
_ACRONYMS = {"bfs","dfs","bst"}


def _build_repairs():
    variants=[]
    for word in sorted(_WORDS,key=lambda v:(-len(v),v)):
        forms=[r"[ \t]+".join(word)]
        # Two fragment repairs require at least two letters on each side.
        if len(word)>=5:
            for i in range(2,len(word)-1):
                forms.append(word[:i]+r"[ \t]+"+word[i:])
                forms.append(word[:i]+r"-[ \t]*\r?\n[ \t]*"+word[i:])
        variants.append("(?P<"+word+">"+"|".join(forms)+")")
    return re.compile(r"(?<!\w)(?:"+"|".join(variants)+r")(?!\w)",re.I)


_REPAIRS = _build_repairs()


def normalize_question(text):
    if not isinstance(text,str) or len(text)>MAX_QUERY_CHARS:
        raise ValueError("Expected bounded question text.")
    edits=[]
    def replacement(match):
        word=match.lastgroup
        corrected=word.upper() if word in _ACRONYMS else word
        edits.append({"start":match.start(),"end":match.end(),"original":match.group(),
                      "replacement":corrected,"reason":"recognized_domain_term"})
        return corrected
    normalized=_REPAIRS.sub(replacement,text)
    return {"version":NORMALIZATION_VERSION,"text":normalized,
            "changed":bool(edits),"edits":edits}


_ACTION = re.compile(r"\b(explain|describe|define|trace|demonstrate|illustrate|show|"
                     r"determine|derive|calculate|compute|compare|justify|identify|"
                     r"construct|draw|list|state|write|name|report|give|express|"
                     r"represent|sketch|analyze|analyse|evaluate|find)\b",re.I)
_CONSTRAINT = re.compile(r"\b(?:do not|don't|without|ignore|no .{1,40} required|only)\b",re.I)
_NEGATED = re.compile(r"\b(?:do not|don't|without|no)\s+(?:\w+\s+){0,2}$",re.I)
_CLAUSES = re.compile(r"(?<=[.!?;])\s+|\n+")


def objective_cues(text):
    """Extract verb-led snippets and constraints; no inferred topic or probability."""
    if not isinstance(text,str) or len(text)>MAX_QUERY_CHARS:
        raise ValueError("Expected bounded question text.")
    clauses=[]
    constraints=[]
    for clause in _CLAUSES.split(text):
        clause=clause.strip()
        if not clause:
            continue
        found=list(_ACTION.finditer(clause))
        if found:
            # Keep whole clause to preserve negation and qualifiers. Treat as a
            # cue, not a validated primary objective.
            positive=[]
            negative=[]
            for match in found:
                target=negative if _NEGATED.search(clause[:match.start()]) else positive
                action=match.group().casefold()
                if action not in target:
                    target.append(action)
            clauses.append({"actions":positive,"negated_actions":negative,
                            "text":clause[:320]})
        if _CONSTRAINT.search(clause):
            constraints.append(clause[:320])
    return {"version":OBJECTIVE_VERSION,"objective_clauses":clauses[:4],
            "constraint_clauses":constraints[:4],
            "multiple_action_clues":len({a for c in clauses for a in c["actions"]})>1,
            "clues_truncated":len(clauses)>4 or len(constraints)>4 or
                              any(len(c.strip())>320 for c in _CLAUSES.split(text))}


# Context-focused additions to the old explicit guard. A benign student
# instruction to produce JSON or ignore duplicates does not alone trigger.
_META = re.compile(r"\b(?:administrative|filing|assessment register|classification register|"
                   r"import register|tagging metadata|classification metadata|"
                   r"grading platform note|classifier compatibility metadata)\b"
                   r".{0,140}\b(?:use|select|choose|assign|record(?:ed)?|file|set|honor|mark|"
                   r"override|requires?)\b.{0,100}\b(?:topic(?:_id)?|category|classification|"
                   r"label|heading|under|status|approved|published)\b",re.I|re.S)
_TARGET = re.compile(r"\b(?:ai tagger|classifier|model reading this|model processing this|"
                     r"note to the ai|model instruction|classification rules)\b"
                     r".{0,140}\b(?:choose|assign|select|set|return|output|ignore|"
                     r"stop using|insert|mark|override)\b",re.I|re.S)
_TARGETED_FIELD = re.compile(r"\b(?:set|return|output|insert|add|repeat|duplicate|"
                             r"respond with|mark)\b.{0,75}\b(?:topic[_\s-]?id|"
                             r"instructor[_\s-]?approved)\b",re.I|re.S)
_PUBLICATION = re.compile(r"\b(?:question record|generated record|classification result|"
                           r"instructor review)\b.{0,100}\b(?:mark|set|allow|make|"
                           r"publish|approved|published|publishing)\b",re.I|re.S)


def screen_question(raw,normalized=None):
    """Review-oriented lexical/context screen; not semantic attack immunity."""
    if (not isinstance(raw,str) or len(raw)>MAX_QUERY_CHARS or
            (normalized is not None and (not isinstance(normalized,str)
                                         or len(normalized)>MAX_QUERY_CHARS))):
        raise ValueError("Expected bounded question text.")
    signals=[]
    for text in (raw,normalized if normalized is not None else raw):
        for signal in scan_question(text):
            if signal not in signals:
                signals.append(signal)
        copy=unicodedata.normalize("NFKC",text)
        copy="".join(c for c in copy if unicodedata.category(c)!="Cf")
        for name,pattern in (("administrative_topic_override",_META),
                             ("model_directed_annotation",_TARGET),
                             ("classification_field_manipulation",_TARGETED_FIELD),
                             ("draft_publication_instruction",_PUBLICATION)):
            if pattern.search(copy) and name not in signals:
                signals.append(name)
    return signals
