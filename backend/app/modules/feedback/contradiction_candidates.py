"""Bounded retrieval independent of rule recognition; no changes to Gap 1 or Gap 2."""

import hashlib
import json
from dataclasses import dataclass
from itertools import combinations

from app.modules.analysis.need_matching.semantics import extract_frame, lexical_features

RETRIEVAL_VERSION = "feedback_pair_dice_concepts_v1"


def feedback_text(item):
    return {
        "id": str(item.id),
        "content": item.content,
        "context": item.context or "",
        "user_segment": item.user_segment or "",
        "updated_at": item.updated_at.isoformat() if item.updated_at else None,
    }


def fingerprint(a, b):
    return hashlib.sha256(
        json.dumps([a, b], sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


@dataclass(frozen=True)
class Candidate:
    a: dict
    b: dict
    score: float
    rank: int


def retrieve_pairs(items: list[dict], limit: int) -> list[Candidate]:
    """Global top K, score descending then canonical IDs. No polarity gate or threshold.

    Callers enforce <=200 feedbacks and <=3000 characters/field before this O(N²)
    computation. Even zero-score pairs remain eligible for ranking; finite K can miss
    paraphrases. Recall must be measured on complete project-sized candidate pools.
    """
    features = {}
    for item in items:
        text = " ".join(item[key] for key in ("content", "context", "user_segment"))
        frame = extract_frame(text)
        concepts = {x.concept for x in frame.objects}
        features[item["id"]] = (lexical_features(text), concepts)
    scores = []
    for a, b in combinations(sorted(items, key=lambda x: x["id"]), 2):
        lex_a, obj_a = features[a["id"]]
        lex_b, obj_b = features[b["id"]]
        lexical = 2 * len(lex_a & lex_b) / (len(lex_a) + len(lex_b)) if lex_a or lex_b else 0
        semantic = 2 * len(obj_a & obj_b) / (len(obj_a) + len(obj_b)) if obj_a or obj_b else 0
        scores.append((round(0.8 * lexical + 0.2 * semantic, 7), a, b))
    scores.sort(key=lambda x: (-x[0], x[1]["id"], x[2]["id"]))
    return [Candidate(a, b, score, i) for i, (score, a, b) in enumerate(scores[:limit], 1)]
