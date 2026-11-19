"""Pure, versioned matching scores and conservative recommendation policy (Gap 2A)."""

import hashlib
import json
from dataclasses import asdict, dataclass
from decimal import Decimal
from fractions import Fraction
from uuid import UUID

from app.modules.analysis.need_matching.semantics import (
    EXTRACTOR_VERSION,
    SemanticFrame,
    extract_frame,
    lexical_features,
)

ALGORITHM_VERSION = "structured_dice_vi_v1"
POLICY_VERSION = "conservative_match_v1"
WEIGHTS = {
    "object": Fraction(35, 100),
    "action": Fraction(40, 100),
    "goal": Fraction(10, 100),
    "context": Fraction(10, 100),
    "lexical": Fraction(5, 100),
}


def _rounded(value: Fraction) -> Decimal:
    # Fixed seven decimals, half-up using integer arithmetic; independent of Decimal context.
    units = (value.numerator * 10_000_000 * 2 + value.denominator) // (2 * value.denominator)
    return Decimal(f"{units // 10_000_000}.{units % 10_000_000:07d}")


def _dice(left: set, right: set) -> Fraction:
    if not left or not right:
        return Fraction(0)
    return Fraction(2 * len(left & right), len(left) + len(right))


def _concepts(atoms) -> set[str]:
    return {atom.concept for atom in atoms}


@dataclass(frozen=True)
class NeedCandidate:
    need_id: UUID
    text: str  # Caller must snapshot title + description, not substitute later live text.


@dataclass(frozen=True)
class MatchingPolicy:
    match_threshold: Decimal
    review_threshold: Decimal
    minimum_margin: Decimal
    candidate_limit: int  # Reporting limit, not a semantic threshold or early scan cutoff.
    calibration_id: str
    version: str = POLICY_VERSION

    def __post_init__(self):
        for value in (self.match_threshold, self.review_threshold, self.minimum_margin):
            if not isinstance(value, Decimal) or not value.is_finite() or not 0 <= value <= 1:
                raise ValueError("Thresholds must be finite Decimal values in [0, 1]")
        if not self.review_threshold < self.match_threshold:
            raise ValueError("review_threshold must be below match_threshold")
        if type(self.candidate_limit) is not int or self.candidate_limit < 1:
            raise ValueError("candidate_limit must be a positive integer")
        if not self.calibration_id:
            raise ValueError(
                "Policy needs a calibration identifier, including experimental policies"
            )

    def snapshot(self) -> dict:
        return {
            key: str(value) if isinstance(value, Decimal) else value
            for key, value in asdict(self).items()
        }


@dataclass(frozen=True)
class PairScore:
    need_id: UUID
    score: Decimal
    weighted_score: Decimal  # Retained for audit even when a contradiction veto sets score=0.
    components: tuple[tuple[str, Decimal], ...]
    exclusions: tuple[str, ...]
    review_reasons: tuple[str, ...]
    candidate_frame: SemanticFrame

    def snapshot(self) -> dict:
        return {
            "need_id": str(self.need_id),
            "score": str(self.score),
            "weighted_score": str(self.weighted_score),
            "components": {key: str(value) for key, value in self.components},
            "exclusions": list(self.exclusions),
            "review_reasons": list(self.review_reasons),
            "candidate_frame": self.candidate_frame.snapshot(),
        }


def score_pair(query: SemanticFrame, candidate: NeedCandidate) -> PairScore:
    target = extract_frame(candidate.text)
    left = [
        _concepts(atoms) for atoms in (query.objects, query.actions, query.goals, query.contexts)
    ]
    right = [
        _concepts(atoms)
        for atoms in (target.objects, target.actions, target.goals, target.contexts)
    ]
    components = {
        name: _dice(a, b)
        for name, a, b in zip(("object", "action", "goal", "context"), left, right, strict=True)
    }
    components["lexical"] = _dice(lexical_features(query.source), lexical_features(target.source))
    weighted = sum((WEIGHTS[name] * value for name, value in components.items()), Fraction(0))
    exclusions = []
    review = list(query.uncertainties + target.uncertainties)
    if left[0] and right[0] and not left[0] & right[0]:
        exclusions.append("different_object")
    elif left[0] != right[0]:
        review.append("incomplete_or_different_object_scope")
    if len(left[1]) == len(right[1]) == 1 and left[1] != right[1]:
        exclusions.append("different_action")
    if query.polarity != "UNKNOWN" and target.polarity != "UNKNOWN":
        if query.polarity != target.polarity:
            exclusions.append("opposite_action_polarity")
    for dimension in sorted({value.split(":")[0] for value in left[3] | right[3]}):
        a = {value for value in left[3] if value.startswith(dimension + ":")}
        b = {value for value in right[3] if value.startswith(dimension + ":")}
        if len(a) > 1 or len(b) > 1:
            review.append("compound_context:" + dimension)
        elif a and b and a != b:
            exclusions.append("conflicting_context:" + dimension)
        elif a != b:
            review.append("missing_context:" + dimension)
    if left[2] and right[2] and left[2] != right[2]:
        review.append("different_explicit_goals")
    return PairScore(
        candidate.need_id,
        _rounded(Fraction(0) if exclusions else weighted),
        _rounded(weighted),
        tuple((key, _rounded(value)) for key, value in components.items()),
        tuple(sorted(set(exclusions))),
        tuple(sorted(set(review))),
        target,
    )


@dataclass(frozen=True)
class MatchResult:
    decision: str  # MATCH / NEEDS_REVIEW / NO_MATCH: recommendations, never lifecycle states.
    proposed_need_id: UUID | None
    reason: str
    ranked_candidates: tuple[PairScore, ...]
    total_candidates: int
    query_frame: SemanticFrame
    policy: MatchingPolicy
    input_fingerprint: str
    algorithm_version: str = ALGORITHM_VERSION

    def snapshot(self) -> dict:
        return {
            "decision": self.decision,
            "proposed_need_id": str(self.proposed_need_id) if self.proposed_need_id else None,
            "reason": self.reason,
            "algorithm_version": self.algorithm_version,
            "policy": self.policy.snapshot(),
            "input_fingerprint": self.input_fingerprint,
            "query_frame": self.query_frame.snapshot(),
            "total_candidates": self.total_candidates,
            "ranked_candidates": [pair.snapshot() for pair in self.ranked_candidates],
        }


def decide(ranked: tuple[PairScore, ...], policy: MatchingPolicy) -> tuple[str, UUID | None, str]:
    viable = [pair for pair in ranked if not pair.exclusions]
    if not viable:
        if any(
            "unknown_action" in pair.review_reasons or "unknown_object" in pair.review_reasons
            for pair in ranked
        ):
            return "NEEDS_REVIEW", None, "insufficient_semantic_information"
        return "NO_MATCH", None, "no_compatible_candidate"
    best = viable[0]
    if best.review_reasons:
        return (
            "NEEDS_REVIEW",
            best.need_id if best.score > 0 else None,
            "incomplete_or_uncertain_semantics",
        )
    if best.score >= policy.match_threshold:
        if len(viable) > 1 and Fraction(best.score) - Fraction(viable[1].score) <= Fraction(
            policy.minimum_margin
        ):
            return "NEEDS_REVIEW", best.need_id, "top_candidates_too_close"
        return "MATCH", best.need_id, "score_and_semantic_guards_passed"
    if best.score >= policy.review_threshold:
        return "NEEDS_REVIEW", best.need_id, "score_in_review_region"
    return "NO_MATCH", None, "score_below_review_threshold"


def rank_candidates(query: SemanticFrame, candidates: list[NeedCandidate]) -> tuple[PairScore, ...]:
    identifiers = [candidate.need_id for candidate in candidates]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("Candidate identifiers must be unique")
    return tuple(
        sorted(
            (score_pair(query, candidate) for candidate in candidates),
            key=lambda pair: (-Fraction(pair.score), pair.need_id.int),
        )
    )


def match_feedback(
    text: str, candidates: list[NeedCandidate], policy: MatchingPolicy
) -> MatchResult:
    """Caller supplies an authorized, eligible snapshot. No DB, AI, lifecycle or writes here."""
    query = extract_frame(text)
    ranked = rank_candidates(query, candidates)
    # Compare top two BEFORE applying the display limit, even if candidate_limit=1.
    decision, identifier, reason = decide(ranked, policy)
    snapshot = {
        "text": text,
        "candidates": [
            asdict(candidate) for candidate in sorted(candidates, key=lambda item: item.need_id.int)
        ],
        "policy": policy.snapshot(),
        "algorithm_version": ALGORITHM_VERSION,
        "extractor_version": EXTRACTOR_VERSION,
    }
    fingerprint = hashlib.sha256(
        json.dumps(snapshot, ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()
    return MatchResult(
        decision,
        identifier,
        reason,
        ranked[: policy.candidate_limit],
        len(ranked),
        query,
        policy,
        fingerprint,
    )
