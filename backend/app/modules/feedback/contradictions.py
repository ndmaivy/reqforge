"""CON-01: bounded, read-only Feedback-to-Feedback warnings, NOT Need matching vetoes."""

import re
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass
from itertools import islice
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import ListResponse
from app.db.models import Feedback
from app.db.models.enums import FeedbackStatus
from app.modules.analysis.need_matching.semantics import extract_frame, normalize
from app.modules.projects.service import ProjectService

ALGORITHM_VERSION = "feedback_opposition_vi_en_v1"


class ContradictionFeedback(BaseModel):
    id: UUID
    content: str
    status: FeedbackStatus
    excluded: bool = False


class ContradictionEvidence(BaseModel):
    normalized_content: str
    object_concepts: list[str]
    action_family: str
    action_quote: str
    polarity: Literal["REQUESTED", "OPPOSED"]
    directive_quote: str
    context_concepts: list[str]
    goal_concepts: list[str]
    feedback_context: str
    user_segment: str


class ContradictionPair(BaseModel):
    feedback_a: ContradictionFeedback
    feedback_b: ContradictionFeedback
    reason_code: Literal["OPPOSITE_REQUEST", "ENABLE_DISABLE", "SEMANTIC_OPPOSITION"]
    evidence_a: ContradictionEvidence | None = None
    evidence_b: ContradictionEvidence | None = None
    assessment: Literal["HEURISTIC_NEEDS_BA_REVIEW", "LLM_SUGGESTION_NEEDS_BA_REVIEW"] = (
        "HEURISTIC_NEEDS_BA_REVIEW"
    )
    detection_source: Literal["RULE", "LLM"] = "RULE"
    llm_result: dict | None = None
    review: dict | None = None


class ContradictionResponse(ListResponse[ContradictionPair]):
    llm_detection_enabled: bool = False
    external_processing_required: bool = False
    algorithm_version: str = ALGORITHM_VERSION
    scope: Literal["NON_ARCHIVED_PROJECT_FEEDBACK"] = "NON_ARCHIVED_PROJECT_FEEDBACK"
    scanned_feedback_count: int
    recognized_feedback_count: int
    pending_pair_count: int = 0
    ordering: Literal["PENDING_THEN_RESOLVED_UUID"] = "PENDING_THEN_RESOLVED_UUID"


@dataclass(frozen=True)
class Intent:
    signature: tuple
    evidence: ContradictionEvidence


def recognize_intent(content: str, context: str | None = None, segment: str | None = None):
    """Abstain on questions, compound requests, unknown terms or unbound negation.

    Reuse Gap 2's accent/Unicode normalization and bounded grounded vocabulary without
    changing it. Permission negation is parsed here, not inferred from a matching veto.
    This intentionally favors missed warnings over equating keyword overlap to conflict.
    """
    # Avoid a greedy sentence regex: long punctuation-only input must remain linear.
    core = content.rstrip().rstrip(".!")
    if re.search(r"[?;:\n\"“”]", content) or "." in core or "!" in core:
        return None
    text = normalize(content)
    if re.search(
        r"\b(?:khong the|chua|cannot|khong phai|khong chi|not only|"
        r"neu|khi|if|when|nhung|hoac|va|and|or|but|chi|only)\b",
        text,
    ):
        return None
    body = re.sub(
        r"^(?:toi muon|toi can|he thong phai|he thong nen|vui long|"
        r"i want to|the system must|please) ",
        "",
        text,
    )
    polarity = 1
    cue = ""
    for prefix, sign in (
        ("khong cho phep", -1),
        ("do not allow", -1),
        ("must not allow", -1),
        ("toi khong muon", -1),
        ("khong muon", -1),
        ("khong duoc", -1),
        ("do not", -1),
        ("disallow", -1),
        ("prohibit", -1),
        ("cho phep", 1),
        ("allow", 1),
        ("khong", -1),
        ("cam", -1),
        ("dung", -1),
        ("not", -1),
        ("can", 1),
        ("nen", 1),
        ("phai", 1),
    ):
        if body.startswith(prefix + " "):
            body = body[len(prefix) + 1 :]
            polarity, cue = sign, prefix
            break
    body = re.sub(r"^(?:nguoi dung|users|user) ", "", body)
    frame = extract_frame(body)
    if body == "thong bao" and cue in {"cho phep", "khong cho phep"}:
        # A bounded CON-only permission grammar: the directive itself is the action.
        # Do not invent an enable verb or broaden the shared Gap 2 semantic extractor.
        family = "notification_permission"
        action_quote = cue
    else:
        if frame.uncertainties or len(frame.actions) != 1 or len(frame.objects) != 1:
            return None
        action = frame.actions[0]
        # A single primary action must start the request, not merely occur in a narrative.
        if not body.startswith(action.quote + " "):
            return None
        family = action.concept
        action_quote = action.quote
        if family in {"enable", "disable"}:
            polarity *= -1 if family == "disable" else 1
            family = "toggle"
    objects = sorted({item.concept for item in frame.objects})
    contexts = sorted({item.concept for item in frame.contexts})
    goals = sorted({item.concept for item in frame.goals})
    external_context, user_segment = normalize(context or ""), normalize(segment or "")
    evidence = ContradictionEvidence(
        normalized_content=text,
        object_concepts=objects,
        action_family=family,
        action_quote=action_quote,
        polarity="REQUESTED" if polarity == 1 else "OPPOSED",
        directive_quote=cue,
        context_concepts=contexts,
        goal_concepts=goals,
        feedback_context=external_context,
        user_segment=user_segment,
    )
    return Intent(
        (tuple(objects), family, tuple(contexts), tuple(goals), external_context, user_segment),
        evidence,
    )


def detect_pairs(items: list[Feedback], page: int, page_size: int):
    return ranked_pairs(items, page, page_size, set())[:3]


def ranked_pairs(items: list[Feedback], page: int, page_size: int, resolved_pairs: set):
    """Group equivalent recognized scopes; paginate pairs without materializing N² rows.

    No candidate limit/score/LLM. UUID ascending determines both pair identity and order.
    Input is one authorized SQL statement's current non-archived content, not AI history.
    """
    groups = defaultdict(lambda: {"REQUESTED": [], "OPPOSED": []})
    recognized = []
    for item in sorted(items, key=lambda row: row.id.int):
        intent = recognize_intent(item.content, item.context, item.user_segment)
        if intent is not None:
            entry = (item.id.int, item, intent.evidence)
            groups[intent.signature][intent.evidence.polarity].append(entry)
            recognized.append((entry, intent.signature))
    total = sum(len(group["REQUESTED"]) * len(group["OPPOSED"]) for group in groups.values())
    keys = {
        (signature, polarity): [entry[0] for entry in entries]
        for signature, group in groups.items()
        for polarity, entries in group.items()
    }

    by_id = {entry[0]: (entry, signature) for entry, signature in recognized}
    resolved = []
    for a, b in sorted(resolved_pairs):
        if a in by_id and b in by_id:
            ea, sa = by_id[a]
            eb, sb = by_id[b]
            if sa == sb and ea[2].polarity != eb[2].polarity:
                resolved.append((a, b))
    blocked = defaultdict(list)
    for a, b in resolved:
        blocked[a].append(b)

    def build(item, evidence, other, other_evidence):
        return ContradictionPair(
            feedback_a=ContradictionFeedback(
                id=item.id,
                content=item.content,
                status=item.status,
                excluded=item.exclusion is not None,
            ),
            feedback_b=ContradictionFeedback(
                id=other.id,
                content=other.content,
                status=other.status,
                excluded=other.exclusion is not None,
            ),
            reason_code="ENABLE_DISABLE"
            if evidence.action_family == "toggle"
            else "OPPOSITE_REQUEST",
            evidence_a=evidence,
            evidence_b=other_evidence,
        )

    def pending(offset, remaining):
        for (identifier, item, evidence), signature in recognized:
            opposite = "OPPOSED" if evidence.polarity == "REQUESTED" else "REQUESTED"
            entries = groups[signature][opposite]
            identifiers = keys[signature, opposite]
            start = bisect_right(identifiers, identifier)
            blocked_indexes = [bisect_left(identifiers, other) for other in blocked[identifier]]
            count = len(entries) - start - len(blocked_indexes)
            if offset >= count:
                offset -= count
                continue
            start += offset
            offset = 0
            # Translate the pending rank into a physical index without scanning N² pairs.
            for index in blocked_indexes:
                if index <= start:
                    start += 1
            excluded_indexes = set(blocked_indexes)
            for index in range(start, len(entries)):
                if index in excluded_indexes:
                    continue
                _, other, other_evidence = entries[index]
                yield build(item, evidence, other, other_evidence)
                remaining -= 1
                if not remaining:
                    return

    pending_count = total - len(resolved)
    offset = (page - 1) * page_size
    if offset >= total:
        return [], total, len(recognized), pending_count
    output = (
        list(pending(offset, min(page_size, pending_count - offset)))
        if offset < pending_count
        else []
    )
    start = max(0, offset - pending_count)
    for a, b in islice(resolved, start, start + page_size - len(output)):
        (ea, _), (eb, _) = by_id[a], by_id[b]
        output.append(build(ea[1], ea[2], eb[1], eb[2]))
    return output, total, len(recognized), pending_count


class ContradictionService:
    def __init__(self, session: Session, llm_enabled=False, external_required=False):
        self.session = session
        self.llm_enabled, self.external_required = llm_enabled, external_required

    def list(self, project_id: UUID, user_id: UUID, page: int, page_size: int):
        ProjectService(self.session).get(project_id, user_id)
        items = list(
            self.session.scalars(
                select(Feedback).where(
                    Feedback.project_id == project_id,
                    Feedback.status != FeedbackStatus.ARCHIVED,
                )
            )
        )
        from app.db.models import FeedbackConflictCase

        cases = list(
            self.session.scalars(
                select(FeedbackConflictCase).where(FeedbackConflictCase.project_id == project_id)
            )
        )
        resolved = {
            (case.feedback_a_id.int, case.feedback_b_id.int)
            for case in cases
            if case.status == "RESOLVED"
        }
        pairs, total, recognized, pending_count = ranked_pairs(items, page, page_size, resolved)
        if self.llm_enabled:
            pairs, total, pending_count = hybrid_page(
                self.session,
                project_id,
                items,
                resolved,
                page,
                page_size,
                pairs,
                total,
                pending_count,
            )
        by_pair = {(case.feedback_a_id, case.feedback_b_id): case for case in cases}
        from app.modules.feedback.conflict_reviews import ConflictReviewService

        reviews = ConflictReviewService(self.session, self.llm_enabled)
        for pair in pairs:
            case = by_pair.get((pair.feedback_a.id, pair.feedback_b.id))
            if case is not None:
                pair.review = reviews._metadata(case)
        return ContradictionResponse(
            llm_detection_enabled=self.llm_enabled,
            external_processing_required=self.external_required,
            data=pairs,
            meta={"page": page, "page_size": page_size, "total": total},
            scanned_feedback_count=len(items),
            recognized_feedback_count=recognized,
            pending_pair_count=pending_count,
        )


def llm_pair(items_by_id, result):
    return ContradictionPair(
        **{
            f"feedback_{side}": ContradictionFeedback(
                id=item.id,
                content=item.content,
                status=item.status,
                excluded=item.exclusion is not None,
            )
            for side, item in (
                ("a", items_by_id[result["a_id"]]),
                ("b", items_by_id[result["b_id"]]),
            )
        },
        reason_code="SEMANTIC_OPPOSITION",
        assessment="LLM_SUGGESTION_NEEDS_BA_REVIEW",
        detection_source="LLM",
        llm_result=result,
    )


def hybrid_page(session, project_id, items, resolved, page, size, rules, total, pending):
    """Insert persisted LLM-only pairs by rank without materializing rule N² pairs."""
    from app.modules.feedback.contradiction_candidates import feedback_text
    from app.modules.feedback.hybrid_detection import current_llm_results, rule_opposes

    by_id = {str(item.id): item for item in items}
    extra = [
        llm_pair(by_id, result)
        for (a, b), result in current_llm_results(session, project_id, items).items()
        if not rule_opposes(feedback_text(by_id[a]), feedback_text(by_id[b]))
    ]
    if not extra:
        return rules, total, pending

    def key(pair):
        a, b = pair.feedback_a.id.int, pair.feedback_b.id.int
        return ((a, b) in resolved, a, b)

    extra.sort(key=key)
    positions, cache = {}, {}
    for i, pair in enumerate(extra):
        lo, hi = 0, total
        while lo < hi:
            mid = (lo + hi) // 2
            if mid not in cache:
                cache[mid] = key(ranked_pairs(items, mid + 1, 1, resolved)[0][0])
            if cache[mid] < key(pair):
                lo = mid + 1
            else:
                hi = mid
        positions[lo + i] = pair
    offset = (page - 1) * size
    combined_total = total + len(extra)
    new_pending = pending + sum(not key(pair)[0] for pair in extra)
    if offset >= combined_total:
        return [], combined_total, new_pending
    rule_start = offset - sum(pos < offset for pos in positions)
    first_page = rule_start // size + 1
    window = ranked_pairs(items, first_page, size, resolved)[0]
    window += ranked_pairs(items, first_page + 1, size, resolved)[0]
    iterator = iter(window[rule_start % size :])
    output = [
        positions[pos] if pos in positions else next(iterator)
        for pos in range(offset, min(offset + size, combined_total))
    ]
    return output, combined_total, new_pending
