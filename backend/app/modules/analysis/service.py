from __future__ import annotations

from datetime import UTC, datetime
from math import ceil
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.client import AIClient
from app.ai.prompts.feedback_analysis import PROMPT_VERSION as FEEDBACK_PROMPT_VERSION
from app.ai.prompts.requirement_generation import PROMPT_VERSION as GENERATION_PROMPT_VERSION
from app.ai.prompts.requirement_validation import PROMPT_VERSION as VALIDATION_PROMPT_VERSION
from app.core.exceptions import (
    AnalysisRunNotFound,
    ConsistencyFindingNotFound,
    CrossProjectReferenceError,
    EmptyAnalysisInput,
    FeedbackNotFound,
    IdempotencyConflict,
    InvalidStateTransition,
    NeedNotFound,
)
from app.db.models import AnalysisRun, ConsistencyFinding, Feedback, Requirement, UserNeed
from app.db.models.enums import (
    AnalysisStatus,
    AnalysisType,
    FeedbackStatus,
    IssueStatus,
    ProjectRole,
    RequirementStatus,
    UserNeedStatus,
)
from app.modules.analysis.input_guards import (
    ensure_no_requirements,
    lock_enqueue,
    lock_inputs,
    reserved_ids,
)
from app.modules.analysis.need_matching.policy import capture_matching_snapshot
from app.modules.analysis.need_matching.scoring import MatchingPolicy
from app.modules.analysis.repository import AnalysisRunRepository
from app.modules.analysis.schemas import (
    FeedbackAnalysisMode,
    FeedbackAnalysisRequest,
    RequirementGenerationRequest,
)
from app.modules.analysis.validation_evidence import RETRIEVAL_ALGORITHM_VERSION
from app.modules.feedback.eligibility import eligible_feedback, ensure_eligible
from app.modules.projects.service import ProjectService
from app.modules.requirements.service import RequirementService


class AnalysisService:
    MAX_FEEDBACK_PER_ANALYSIS = 10

    def __init__(self, session: Session, ai_client: AIClient) -> None:
        self.session = session
        self.ai_client = ai_client
        self.repository = AnalysisRunRepository(session)
        self.projects = ProjectService(session)

    def _existing_or_none(
        self,
        project_id: UUID,
        user_id: UUID,
        idempotency_key: str,
        analysis_type: AnalysisType,
        request_data: dict[str, object],
    ) -> AnalysisRun | None:
        existing = self.repository.get_by_idempotency(project_id, user_id, idempotency_key)
        if existing is None:
            return None
        snapshot = existing.input_snapshot or {}
        if existing.analysis_type is not analysis_type or snapshot.get("request") != request_data:
            raise IdempotencyConflict("Idempotency-Key was already used for another request")
        return existing

    def start_feedback_analysis(
        self,
        project_id: UUID,
        payload: FeedbackAnalysisRequest,
        request_id: str,
        batch_size: int,
        user_id: UUID,
        idempotency_key: str,
        max_attempts: int,
        matching_policy: MatchingPolicy,
    ):
        project = self.projects.get(project_id, user_id, ProjectRole.EDITOR)
        lock_enqueue(self.session, project_id)
        batch_size = min(batch_size, self.MAX_FEEDBACK_PER_ANALYSIS)
        request_data = payload.model_dump(mode="json")
        existing = self._existing_or_none(
            project_id,
            user_id,
            idempotency_key,
            AnalysisType.FEEDBACK_ANALYSIS,
            request_data,
        )
        if existing is not None:
            return existing, True
        busy = reserved_ids(
            self.session, project_id, AnalysisType.FEEDBACK_ANALYSIS, "feedback_ids"
        )
        if payload.mode is FeedbackAnalysisMode.NEW_ONLY:
            feedback_ids = list(
                self.session.scalars(
                    select(Feedback.id)
                    .where(
                        Feedback.project_id == project_id,
                        Feedback.status == FeedbackStatus.NEW,
                        eligible_feedback(),
                        Feedback.id.not_in([UUID(item) for item in busy]),
                    )
                    .order_by(Feedback.created_at, Feedback.id)
                    .limit(self.MAX_FEEDBACK_PER_ANALYSIS)
                )
            )
        else:
            feedback_ids = list(dict.fromkeys(payload.feedback_ids or []))
            if len(feedback_ids) > self.MAX_FEEDBACK_PER_ANALYSIS:
                raise InvalidStateTransition(
                    "A single analysis can include at most "
                    f"{self.MAX_FEEDBACK_PER_ANALYSIS} feedback records"
                )
            if busy.intersection(str(item) for item in feedback_ids):
                raise InvalidStateTransition(
                    "Selected feedback is already reserved by an active analysis"
                )
            items = ensure_eligible(self.session, feedback_ids)
            if len(items) != len(feedback_ids):
                raise FeedbackNotFound("One or more feedback records were not found")
            if any(item.project_id != project_id for item in items):
                raise CrossProjectReferenceError(
                    "All selected feedback must belong to the requested project"
                )
            if any(item.status is not FeedbackStatus.NEW for item in items):
                raise InvalidStateTransition("Only new feedback can be analyzed")
        if payload.mode is FeedbackAnalysisMode.NEW_ONLY:
            items = ensure_eligible(self.session, feedback_ids)
            if any(item.status is not FeedbackStatus.NEW for item in items):
                raise InvalidStateTransition("Only new feedback can be analyzed")
        if not feedback_ids:
            raise EmptyAnalysisInput("No feedback is available for analysis")
        run = self.repository.create(
            project_id,
            AnalysisType.FEEDBACK_ANALYSIS,
            self.ai_client.model_name,
            {
                "feedback_ids": [str(item_id) for item_id in feedback_ids],
                "prompt_version": FEEDBACK_PROMPT_VERSION,
                "request_id": request_id,
                "batch_size": batch_size,
                "batch_count": ceil(len(feedback_ids) / batch_size),
                "request": request_data,
                **capture_matching_snapshot(self.session, project, feedback_ids, matching_policy),
            },
            idempotency_key,
            user_id,
            max_attempts=max_attempts,
        )
        self.session.commit()
        self.session.refresh(run)
        return run, False

    def start_requirement_generation(
        self,
        project_id: UUID,
        payload: RequirementGenerationRequest,
        request_id: str,
        user_id: UUID,
        idempotency_key: str,
        max_attempts: int,
    ):
        self.projects.get(project_id, user_id, ProjectRole.EDITOR)
        lock_enqueue(self.session, project_id)
        request_data = payload.model_dump(mode="json")
        existing = self._existing_or_none(
            project_id,
            user_id,
            idempotency_key,
            AnalysisType.REQUIREMENT_GENERATION,
            request_data,
        )
        if existing is not None:
            return existing, True
        need_ids = list(dict.fromkeys(payload.need_ids))
        busy = reserved_ids(
            self.session, project_id, AnalysisType.REQUIREMENT_GENERATION, "need_ids"
        )
        if busy.intersection(str(item) for item in need_ids):
            raise InvalidStateTransition(
                "Selected needs are already reserved by an active generation"
            )
        needs = lock_inputs(self.session, UserNeed, need_ids)
        if len(needs) != len(need_ids):
            raise NeedNotFound("One or more user needs were not found")
        if any(need.project_id != project_id for need in needs):
            raise CrossProjectReferenceError(
                "All selected user needs must belong to the requested project"
            )
        if any(need.status is not UserNeedStatus.CONFIRMED for need in needs):
            raise InvalidStateTransition("Only confirmed user needs can generate requirements")
        ensure_no_requirements(self.session, need_ids)
        run = self.repository.create(
            project_id,
            AnalysisType.REQUIREMENT_GENERATION,
            self.ai_client.model_name,
            {
                "need_ids": [str(need_id) for need_id in need_ids],
                "prompt_version": GENERATION_PROMPT_VERSION,
                "request_id": request_id,
                "request": request_data,
            },
            idempotency_key,
            user_id,
            max_attempts=max_attempts,
        )
        self.session.commit()
        self.session.refresh(run)
        return run, False

    def start_requirement_validation(
        self,
        project_id: UUID,
        requirement_id: UUID,
        request_id: str,
        user_id: UUID,
        idempotency_key: str,
        max_attempts: int,
        validation_evidence_candidate_limit: int = 10,
    ):
        requirement = RequirementService(self.session).get(
            requirement_id,
            project_id=project_id,
            user_id=user_id,
            minimum_role=ProjectRole.EDITOR,
        )
        if requirement.status is RequirementStatus.ARCHIVED:
            raise InvalidStateTransition("Archived requirements cannot be validated")
        request_data = {"requirement_id": str(requirement_id)}
        existing = self._existing_or_none(
            project_id,
            user_id,
            idempotency_key,
            AnalysisType.REQUIREMENT_VALIDATION,
            request_data,
        )
        if existing is not None:
            return existing, True
        run = self.repository.create(
            requirement.project_id,
            AnalysisType.REQUIREMENT_VALIDATION,
            self.ai_client.model_name,
            {
                "requirement_id": str(requirement_id),
                "prompt_version": VALIDATION_PROMPT_VERSION,
                "request_id": request_id,
                "request": request_data,
                "retrieval_algorithm_version": RETRIEVAL_ALGORITHM_VERSION,
                "validation_evidence_candidate_limit": validation_evidence_candidate_limit,
            },
            idempotency_key,
            user_id,
            subject_requirement_id=requirement_id,
            max_attempts=max_attempts,
        )
        self.session.commit()
        self.session.refresh(run)
        return run, False

    def start_consistency(
        self,
        project_id: UUID,
        request_id: str,
        user_id: UUID,
        idempotency_key: str,
        max_attempts: int,
    ):
        self.projects.get(project_id, user_id, ProjectRole.EDITOR)
        has_confirmed_need = self.session.scalar(
            select(UserNeed.id).where(
                UserNeed.project_id == project_id,
                UserNeed.status == UserNeedStatus.CONFIRMED,
            )
        )
        has_requirement = self.session.scalar(
            select(Requirement.id).where(
                Requirement.project_id == project_id,
                Requirement.status != RequirementStatus.ARCHIVED,
            )
        )
        if has_confirmed_need is None and has_requirement is None:
            raise EmptyAnalysisInput(
                "Consistency check requires a confirmed need or non-archived requirement"
            )
        request_data: dict[str, object] = {}
        existing = self._existing_or_none(
            project_id,
            user_id,
            idempotency_key,
            AnalysisType.CONSISTENCY_CHECK,
            request_data,
        )
        if existing is not None:
            return existing, True
        run = self.repository.create(
            project_id,
            AnalysisType.CONSISTENCY_CHECK,
            "deterministic-v1",
            {"request_id": request_id, "request": request_data},
            idempotency_key,
            user_id,
            max_attempts=max_attempts,
        )
        self.session.commit()
        self.session.refresh(run)
        return run, False

    def get(self, project_id: UUID, run_id: UUID, user_id: UUID):
        run = self.repository.get(run_id)
        if run is None or run.project_id != project_id:
            raise AnalysisRunNotFound("Analysis run not found")
        self.projects.get(project_id, user_id)
        return run

    def list(
        self,
        project_id: UUID,
        page: int,
        page_size: int,
        analysis_type: AnalysisType | None,
        status: AnalysisStatus | None,
        user_id: UUID,
        *,
        requirement_id: UUID | None = None,
    ):
        self.projects.get(project_id, user_id)
        if requirement_id is not None:
            from app.core.exceptions import DomainError, RequirementNotFound

            requirement = self.session.get(Requirement, requirement_id)
            if requirement is None or requirement.project_id != project_id:
                raise RequirementNotFound("Requirement not found")
            if analysis_type not in (None, AnalysisType.REQUIREMENT_VALIDATION):
                error = DomainError("requirement_id filters validation runs only")
                error.status_code = 422
                error.code = "INVALID_ANALYSIS_FILTER"
                raise error
        return self.repository.list(
            project_id, page, page_size, analysis_type, status, requirement_id
        )

    def list_findings(self, project_id: UUID, user_id: UUID) -> list[ConsistencyFinding]:
        from app.modules.analysis.finding_history import attach_history

        self.projects.get(project_id, user_id)
        return attach_history(
            list(
                self.session.scalars(
                    select(ConsistencyFinding)
                    .where(ConsistencyFinding.project_id == project_id)
                    .order_by(ConsistencyFinding.created_at.desc(), ConsistencyFinding.id.desc())
                )
            )
        )

    def transition_finding(
        self,
        project_id: UUID,
        finding_id: UUID,
        target: IssueStatus,
        user_id: UUID,
        reason: str | None = None,
    ) -> ConsistencyFinding:
        self.projects.get(project_id, user_id, ProjectRole.EDITOR)
        finding = self.session.scalar(
            select(ConsistencyFinding)
            .where(ConsistencyFinding.id == finding_id, ConsistencyFinding.project_id == project_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if finding is None or finding.project_id != project_id:
            raise ConsistencyFindingNotFound("Consistency finding not found")
        if finding.status is not IssueStatus.OPEN:
            raise InvalidStateTransition("Only open findings can be resolved or dismissed")
        if target not in {IssueStatus.DISMISSED, IssueStatus.RESOLVED}:
            raise InvalidStateTransition("Unsupported finding transition")
        if target is IssueStatus.DISMISSED and not (reason or "").strip():
            raise InvalidStateTransition("Dismiss reason is required")
        if reason is not None and len(reason) > 2000:
            raise InvalidStateTransition("Dismiss reason must not exceed 2000 characters")
        finding.status = target
        finding.resolved_by_id = user_id
        finding.resolution_note = reason.strip() if reason else None
        finding.resolved_at = finding.updated_at = datetime.now(UTC)
        from app.modules.analysis.finding_history import attach_history

        previous = (
            list(
                self.session.scalars(
                    select(ConsistencyFinding)
                    .where(
                        ConsistencyFinding.project_id == project_id,
                        ConsistencyFinding.evaluation_fingerprint == finding.evaluation_fingerprint,
                        ConsistencyFinding.id != finding.id,
                        ConsistencyFinding.status == IssueStatus.DISMISSED,
                    )
                    .order_by(ConsistencyFinding.created_at.desc(), ConsistencyFinding.id.desc())
                )
            )
            if finding.evaluation_fingerprint
            else []
        )
        attach_history([finding, *previous])
        self.session.commit()
        self.session.refresh(finding)
        return finding
