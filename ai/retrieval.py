"""Deterministic lexical retrieval over approved, versioned syllabus topics."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import unicodedata

RETRIEVAL_METHOD = "bm25_v1"
DEFAULT_TOP_K = 3
MAX_TOP_K = 10
MAX_QUERY_CHARS = 16000
K1 = 1.2
B = 0.75
_NAME_WEIGHT = 2

_STOP = frozenset("""
a an the of in on at to from for by with without as and or but is are was were
be been being has have had can could should would will shall do does did not
this that these those it its their them they you your we our he she his her
what which who when where how why explain describe define discuss consider
given show state list identify demonstrate compare provide example examples
following using use used write answer question brief briefly
""".split())
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def _normalize(word: str) -> str:
    """Apply small, transparent inflection rules rather than a language model."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("sses", "shes", "ches", "xes", "zes")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    # Keep common suffix transformations conservative and deterministic.
    if len(word) > 5 and word.endswith("ing"):
        return word[:-3]
    if len(word) > 4 and word.endswith("ed"):
        return word[:-2]
    return word


def tokenize(text: str) -> list[str]:
    if not isinstance(text, str):
        raise ValueError("Retrieval input must be text.")
    text = unicodedata.normalize("NFKC", text).casefold()
    result = []
    for raw in _WORD.findall(text):
        if raw in _STOP or raw.isdecimal():
            continue
        word = _normalize(raw)
        if word and word not in _STOP:
            result.append(word)
    return result


@dataclass(frozen=True)
class _Topic:
    topic_id: str
    name: str
    description: str
    terms: Counter
    length: int


class SyllabusIndex:
    """Build a lexical index from syllabus text only; no evaluation labels."""

    def __init__(self, syllabus: dict):
        if not isinstance(syllabus, dict) or any(
            not isinstance(syllabus.get(key), str) or not syllabus[key].strip()
            for key in ("course_id", "version")
        ):
            raise ValueError("Versioned syllabus identity is required.")
        if type(syllabus.get("is_mock")) is not bool:
            raise ValueError("Syllabus requires boolean is_mock provenance.")
        rows = syllabus.get("topics")
        if not isinstance(rows, list) or not rows:
            raise ValueError("Syllabus requires at least one topic.")
        self.course_id = syllabus["course_id"]
        self.version = syllabus["version"]
        self.is_mock = syllabus["is_mock"]
        topics = []
        seen = set()
        dfs = Counter()
        for row in rows:
            if not isinstance(row, dict) or any(
                not isinstance(row.get(key), str) or not row[key].strip()
                for key in ("topic_id", "name", "description")
            ):
                raise ValueError("Each topic requires an ID, name and description.")
            if row["topic_id"] in seen:
                raise ValueError("Duplicate syllabus topic ID.")
            seen.add(row["topic_id"])
            terms = Counter(tokenize(row["name"]) * _NAME_WEIGHT + tokenize(row["description"]))
            if not terms:
                raise ValueError("Each topic requires indexable terms.")
            dfs.update(terms.keys())
            topics.append(_Topic(row["topic_id"], row["name"], row["description"],
                                 terms, sum(terms.values())))
        self._topics = tuple(topics)
        self._average_length = sum(t.length for t in topics) / len(topics)
        n = len(topics)
        self._idf = {term: math.log1p((n - df + 0.5) / (df + 0.5))
                     for term, df in dfs.items()}

    def retrieve(self, text: str, *, top_k: int = DEFAULT_TOP_K) -> dict:
        if type(top_k) is not int or not 1 <= top_k <= MAX_TOP_K:
            raise ValueError(f"top_k must be from 1 to {MAX_TOP_K}.")
        if not isinstance(text, str) or len(text) > MAX_QUERY_CHARS:
            raise ValueError("Retrieval question exceeds the configured text limit or is not text.")
        # Query terms are unique: simply repeating terms cannot increase weight.
        query = set(tokenize(text))
        ranked = []
        for topic in self._topics:
            matches = sorted(query.intersection(topic.terms))
            if not matches:
                continue
            norm = K1 * (1 - B + B * topic.length / self._average_length)
            score = sum(self._idf[t] * topic.terms[t] * (K1 + 1)
                        / (topic.terms[t] + norm) for t in matches)
            ranked.append((score, topic.topic_id, topic, matches))
        # Compare full-precision scores. Stable secondary order makes ties reproducible.
        ranked.sort(key=lambda row: (-row[0], row[1]))
        candidates = []
        for rank, (score, topic_id, topic, matches) in enumerate(ranked[:top_k], 1):
            candidates.append({
                "rank": rank, "topic_id": topic_id,
                "name": topic.name, "description": topic.description,
                "score": round(score, 8), "matched_terms": matches,
                "source_ref": {
                    "course_id": self.course_id, "syllabus_version": self.version,
                    "topic_id": topic_id, "fields": ["name", "description"],
                },
            })
        return {
            "method": RETRIEVAL_METHOD, "top_k": top_k,
            "course_id": self.course_id, "syllabus_version": self.version,
            "syllabus_is_mock": self.is_mock, "candidates": candidates,
            "query_terms": sorted(query),
            "positive_match_count": len(ranked),
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--syllabus", type=Path, required=True)
    parser.add_argument("--question", required=True)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        syllabus = json.loads(args.syllabus.read_text(encoding="utf-8-sig"))
        result = SyllabusIndex(syllabus).retrieve(args.question, top_k=args.top_k)
        rendered = json.dumps(result, indent=2, ensure_ascii=True)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered + "\n", encoding="utf-8")
        print(rendered)
        return 0
    except (ValueError, OSError) as exc:
        print(f"Retrieval failed: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
