"""BA resolution of grouping proposals is distinct from Confirm/Reject of a User Need."""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select

from app.core.exceptions import InvalidStateTransition, NeedNotFound, NotFoundError
from app.db.models import AnalysisRun, FeedbackMatchingProposal, Project, UserNeed
from app.db.models.enums import AnalysisStatus, AnalysisType, FeedbackStatus, ProjectRole
from app.modules.analysis.input_guards import lock_enqueue
from app.modules.analysis.need_matching.pipeline import (
    ELIGIBLE,
    load_matching_input,
    need_candidate,
)
from app.modules.analysis.need_matching.policy import feedback_snapshot, need_snapshot
from app.modules.analysis.need_matching.scoring import score_pair
from app.modules.analysis.need_matching.semantics import extract_frame
from app.modules.feedback.eligibility import ensure_eligible
from app.modules.needs.service import UserNeedService
from app.modules.projects.service import ProjectService


class MatchingProposalService:
    def __init__(self, session):
        self.session = session
        self.projects = ProjectService(session)

    def get(self, project_id, proposal_id, user_id, *, role=ProjectRole.VIEWER):
        self.projects.get(project_id, user_id, role)
        row = self.session.scalar(
            select(FeedbackMatchingProposal).where(
                FeedbackMatchingProposal.id == proposal_id,
                FeedbackMatchingProposal.project_id == project_id,
            )
        )
        if row is None:
            raise NotFoundError("Matching proposal not found")
        return row

    def list(self, project_id, user_id, page, page_size, status, run_id, feedback_id):
        self.projects.get(project_id, user_id)
        filters = [FeedbackMatchingProposal.project_id == project_id]
        for column, value in (
            (FeedbackMatchingProposal.status, status),
            (FeedbackMatchingProposal.analysis_run_id, run_id),
            (FeedbackMatchingProposal.feedback_id, feedback_id),
        ):
            if value is not None:
                filters.append(column == value)
        query = (
            select(FeedbackMatchingProposal)
            .where(*filters)
            .order_by(
                FeedbackMatchingProposal.created_at.desc(), FeedbackMatchingProposal.id.desc()
            )
        )
        rows = list(self.session.scalars(query.offset((page - 1) * page_size).limit(page_size)))
        total = (
            self.session.scalar(
                select(func.count()).select_from(FeedbackMatchingProposal).where(*filters)
            )
            or 0
        )
        return rows, total

    def resolve(self, project_id, proposal_id, payload, user_id):
        initial = self.get(project_id, proposal_id, user_id, role=ProjectRole.EDITOR)
        # Same order as publication: Feedback -> Project -> Need -> proposal. No network calls.
        feedback = ensure_eligible(self.session, [initial.feedback_id])[0]
        lock_enqueue(self.session, project_id)
        self.session.get(Project, project_id, populate_existing=True)
        self.projects.get(project_id, user_id, ProjectRole.EDITOR)
        need = None
        if payload.need_id is not None:
            need = self.session.scalar(
                select(UserNeed)
                .where(UserNeed.id == payload.need_id, UserNeed.project_id == project_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if need is None:
                raise NeedNotFound("User need not found")
        row = self.session.scalar(
            select(FeedbackMatchingProposal)
            .where(
                FeedbackMatchingProposal.id == proposal_id,
                FeedbackMatchingProposal.project_id == project_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row.status != "PENDING_REVIEW":
            raise InvalidStateTransition("Matching proposal has already been resolved")
        run = self.session.get(AnalysisRun, row.analysis_run_id)
        if (
            run is None
            or run.project_id != project_id
            or run.analysis_type is not AnalysisType.FEEDBACK_ANALYSIS
            or run.status is not AnalysisStatus.COMPLETED
        ):
            raise InvalidStateTransition("Only completed analysis proposals can be reviewed")
        if payload.resolution != "NO_NEED" and (
            feedback.status is not FeedbackStatus.ANALYZED
            or feedback_snapshot(feedback) != row.matching_snapshot["feedback"]
        ):
            raise InvalidStateTransition(
                "Archived or changed feedback cannot acquire new evidence links"
            )
        _, policy = load_matching_input(run)
        resolution_data = {"resolution": payload.resolution}
        service = UserNeedService(self.session)
        if payload.resolution == "LINK_EXISTING":
            if need.status not in ELIGIBLE:
                raise InvalidStateTransition(
                    "Only candidate or confirmed needs can receive evidence"
                )
            pair = score_pair(
                extract_frame(row.matching_snapshot["feedback"]["content"]),
                need_candidate(need_snapshot(need)),
            )
            if pair.exclusions:
                raise InvalidStateTransition(
                    "Selected need conflicts with the feedback", {"vetoes": list(pair.exclusions)}
                )
            resolution_data["review_evaluation"] = pair.snapshot()
            service.link_feedback(need, [feedback.id])
        elif payload.resolution == "CREATE_NEW":
            sibling = (
                self.session.scalar(
                    select(FeedbackMatchingProposal.id).where(
                        FeedbackMatchingProposal.analysis_run_id == row.analysis_run_id,
                        FeedbackMatchingProposal.signal_index == row.signal_index,
                        FeedbackMatchingProposal.resolution == "CREATE_NEW",
                    )
                )
                if row.signal_index >= 0
                else None
            )
            if sibling:
                raise InvalidStateTransition(
                    "This AI group already created a need; select LINK_EXISTING"
                )
            signal = row.matching_snapshot.get("llm_candidate") or {}
            title = payload.title if payload.title is not None else signal.get("title")
            description = (
                payload.description
                if payload.description is not None
                else signal.get("description")
            )
            if not title or not description:
                raise InvalidStateTransition(
                    "Provide a title and description for the new candidate"
                )
            original = title == signal.get("title") and description == signal.get("description")
            confidence = signal.get("confidence") if original else None
            need = service.create_candidate(
                project_id,
                title,
                description,
                [feedback.id],
                Decimal(str(confidence)) if confidence is not None else None,
                # A BA-authored Need after NO_NEED is manual, not an AI proposal for Gap 5 stats.
                row.analysis_run_id if signal else None,
            )
        if need:
            resolution_data["need"] = need_snapshot(need)
        row.status = "NO_NEED" if payload.resolution == "NO_NEED" else "APPLIED"
        row.resolution = payload.resolution
        row.final_need_id = need.id if need else None
        row.reviewed_by_id, row.resolved_at = user_id, datetime.now(UTC)
        row.review_note, row.resolution_snapshot = payload.review_note, resolution_data
        self.session.commit()
        self.session.refresh(row)
        return row
