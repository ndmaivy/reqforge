"""Quantitative grouping publication. All writes belong to the dispatcher's fenced transaction."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select

from app.core.exceptions import (
    AIOutputValidationError,
    CrossProjectReferenceError,
    InvalidStateTransition,
)
from app.db.models import FeedbackMatchingProposal, Project, UserNeed
from app.db.models.enums import UserNeedStatus
from app.modules.analysis.input_guards import active_project, lock_enqueue, lock_inputs
from app.modules.analysis.need_matching.policy import need_snapshot
from app.modules.analysis.need_matching.scoring import (
    ALGORITHM_VERSION,
    MatchingPolicy,
    NeedCandidate,
    match_feedback,
    rank_candidates,
)
from app.modules.analysis.need_matching.semantics import EXTRACTOR_VERSION
from app.modules.needs.service import UserNeedService

ELIGIBLE = {UserNeedStatus.CANDIDATE, UserNeedStatus.CONFIRMED}


def load_matching_input(run):
    data = run.input_snapshot or {}
    if (
        data.get("matching_algorithm_version") != ALGORITHM_VERSION
        or data.get("matching_extractor_version") != EXTRACTOR_VERSION
        or "matching_context" not in data
    ):
        raise InvalidStateTransition(
            "A new analysis with a versioned matching snapshot is required"
        )
    values = dict(data["matching_policy"])
    for key in ("match_threshold", "review_threshold", "minimum_margin"):
        values[key] = Decimal(values[key])
    policy = MatchingPolicy(**values)
    if policy.version != "conservative_match_v1":
        raise InvalidStateTransition("Unsupported matching policy version")
    return data["matching_context"], policy


def need_candidate(data):
    return NeedCandidate(UUID(data["id"]), data["title"] + "\n" + data["description"])


def verify_analysis_output(outputs, feedback_ids, eligible_need_ids, project_need_ids):
    for output, batch_ids in outputs:
        result_ids = [item.feedback_id for item in output.feedback_results]
        if len(result_ids) != len(batch_ids) or set(result_ids) != set(batch_ids):
            raise AIOutputValidationError("AI must return exactly one result per feedback item")
        noise = {item.feedback_id for item in output.feedback_results if item.is_noise}
        for item in output.feedback_results:
            if not set(item.similar_feedback_ids).issubset(feedback_ids):
                raise AIOutputValidationError("AI returned an unknown similar feedback id")
        for candidate in output.candidate_needs:
            if not set(candidate.source_feedback_ids).issubset(batch_ids):
                raise AIOutputValidationError("AI candidate need references unknown feedback")
            if set(candidate.source_feedback_ids) & noise:
                raise AIOutputValidationError("AI cannot both discard and group the same feedback")
            identifier = candidate.matched_existing_need_id
            if identifier is not None and identifier not in eligible_need_ids:
                if identifier not in project_need_ids:
                    raise CrossProjectReferenceError("AI matched a need outside the project")
                raise AIOutputValidationError("AI matched a need outside its eligible snapshot")


class MatchingPublication:
    def __init__(self, session, run, context, policy):
        self.session, self.run, self.context, self.policy = session, run, context, policy
        self.needs = UserNeedService(session)
        self.candidates = [need_candidate(item) for item in context["existing_needs"]]
        self.original = {UUID(item["id"]): item for item in context["existing_needs"]}
        self.feedback = {UUID(item["id"]): item for item in context["feedback"]}
        self.proposals = []
        self.mappings = {}
        self.created = {}  # One new Need per AI group, with potentially several source Feedback.

    def apply(self, outputs):
        # Inputs are already locked. No network I/O after this publication gate.
        # Enqueue checks active reservations before waiting on those same input rows.
        lock_enqueue(self.session, self.run.project_id)
        self.session.get(Project, self.run.project_id, populate_existing=True)
        active_project(self.session, self.run.project_id)
        identifiers = list(
            self.session.scalars(
                select(UserNeed.id)
                .where(UserNeed.project_id == self.run.project_id)
                .order_by(UserNeed.id)
            )
        )
        rows = lock_inputs(self.session, UserNeed, identifiers)
        live = {row.id: row for row in rows if row.status in ELIGIBLE}
        drift = set(live) != set(self.original) or any(
            (row.title, row.description)
            != (self.original[key]["title"], self.original[key]["description"])
            for key, row in live.items()
            if key in self.original
        )
        classified = {}
        signals = []
        for output, _ in outputs:
            classified.update({item.feedback_id: item for item in output.feedback_results})
            signals.extend(output.candidate_needs)
        covered = set()
        for index, signal in enumerate(signals):
            for feedback_id in sorted(set(signal.source_feedback_ids)):
                covered.add(feedback_id)
                self._publish(feedback_id, index, signal, classified[feedback_id], live, drift)
        for feedback_id in sorted(set(classified) - covered):
            self._publish(feedback_id, -1, None, classified[feedback_id], live, drift)
        return self.proposals, [self.mappings[key] for key in sorted(self.mappings)]

    def _publish(self, feedback_id, index, signal, classification, live, drift):
        feedback = self.feedback[feedback_id]
        result = match_feedback(feedback["content"], self.candidates, self.policy)
        raw = result.snapshot()
        llm_id = signal.matched_existing_need_id if signal else None
        decision, reason = result.decision, result.reason
        if signal is None:
            decision = (
                "NO_MATCH" if classification.is_noise and decision == "NO_MATCH" else "NEEDS_REVIEW"
            )
            reason = (
                "noise_without_need" if decision == "NO_MATCH" else "llm_no_need_requires_review"
            )
        elif decision == "MATCH" and llm_id != result.proposed_need_id:
            decision, reason = "NEEDS_REVIEW", "llm_backend_disagreement"
        elif decision == "NO_MATCH" and llm_id is not None:
            decision, reason = "NEEDS_REVIEW", "llm_match_rejected_by_policy"
        if drift and decision != "NEEDS_REVIEW":
            decision, reason = "NEEDS_REVIEW", "candidate_snapshot_changed"
        # Two newly proposed groups in the same run cannot blindly create near-duplicate Needs.
        other_created = [
            need_candidate(need_snapshot(need))
            for key, need in self.created.items()
            if key != index
        ]
        if signal and decision == "NO_MATCH" and other_created:
            if (
                match_feedback(feedback["content"], other_created, self.policy).decision
                != "NO_MATCH"
            ):
                decision, reason = "NEEDS_REVIEW", "new_group_requires_duplicate_review"
        status, resolution, need = "PENDING_REVIEW", None, None
        if signal and decision == "MATCH":
            need = live[result.proposed_need_id]
            self.needs.link_feedback(need, [feedback_id])
            status, resolution = "APPLIED", "LINK_EXISTING"
        elif signal and decision == "NO_MATCH":
            need = self.created.get(index)
            if need is None:
                confidence = (
                    Decimal(str(signal.confidence)) if signal.confidence is not None else None
                )
                need = self.needs.create_candidate(
                    self.run.project_id,
                    signal.title,
                    signal.description,
                    [feedback_id],
                    confidence,
                    self.run.id,
                )
                self.created[index] = need
            else:
                self.needs.link_feedback(need, [feedback_id])
            status, resolution = "APPLIED", "CREATE_NEW"
        elif signal is None and decision == "NO_MATCH":
            status, resolution = "NO_NEED", "NO_NEED"
        row = FeedbackMatchingProposal(
            id=uuid4(),
            project_id=self.run.project_id,
            analysis_run_id=self.run.id,
            feedback_id=feedback_id,
            signal_index=index,
            llm_proposed_need_id=llm_id,
            proposed_need_id=result.proposed_need_id,
            match_decision=decision,
            matching_score=result.ranked_candidates[0].score if result.ranked_candidates else None,
            reason=reason,
            matching_snapshot={
                "feedback": feedback,
                "evaluation": raw,
                "candidate_scores": [
                    pair.snapshot() for pair in rank_candidates(result.query_frame, self.candidates)
                ],
                "llm_candidate": signal.model_dump(mode="json") if signal else None,
                "classification": classification.model_dump(mode="json"),
            },
            status=status,
            resolution=resolution,
            final_need_id=need.id if need else None,
            resolved_at=datetime.now(UTC) if resolution else None,
            resolution_snapshot=need_snapshot(need)
            if need
            else {"outcome": "NO_NEED"}
            if resolution
            else None,
        )
        self.session.add(row)
        self.proposals.append(row)
        if need:
            self.mappings[feedback_id] = {
                "feedback_id": str(feedback_id),
                "need_id": str(need.id),
                "need_title": need.title,
                "outcome": "MATCH_EXISTING" if resolution == "LINK_EXISTING" else "CREATED_NEW",
            }
        elif resolution:
            self.mappings[feedback_id] = {"feedback_id": str(feedback_id), "outcome": "NO_NEED"}
