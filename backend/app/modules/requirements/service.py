from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import (
    ApprovalReasonRequired,
    CrossProjectReferenceError,
    InvalidStateTransition,
    NeedNotFound,
    RequirementIssueNotFound,
    RequirementNotFound,
)
from app.db.models import AnalysisRun, NeedRequirementLink, Requirement, UserNeed
from app.db.models.enums import (
    GeneratedByType,
    IssueSeverity,
    IssueStatus,
    ProjectRole,
    RequirementSourceType,
    RequirementStatus,
    RequirementType,
    ReviewDecision,
    ReviewSubjectType,
    UserNeedStatus,
)
from app.modules.projects.service import ProjectService
from app.modules.requirements import versions
from app.modules.requirements.repository import RequirementRepository
from app.modules.requirements.schemas import (
    RequirementApprovalRequest,
    RequirementCreate,
    RequirementUpdate,
)
from app.modules.requirements.validation_snapshot import validation_is_current
from app.modules.review_decisions.service import ReviewDecisionService, snapshot_requirement


class RequirementService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.repository = RequirementRepository(session)
        self.projects = ProjectService(session)

    def create(self, project_id: UUID, payload: RequirementCreate, user_id: UUID) -> Requirement:
        self.projects.get(project_id, user_id, ProjectRole.EDITOR)
        from app.modules.documents.service import DocumentService

        if payload.source_document_id:
            DocumentService(self.session).get(project_id, payload.source_document_id, user_id)
        requirement = self.create_candidate(
            project_id=project_id,
            title=payload.title,
            description=payload.description,
            requirement_type=payload.type,
            need_ids=payload.need_ids,
            generated_by=GeneratedByType.HUMAN,
            confidence=None,
            source_type=payload.source_type,
            source_reference=(
                f"DOC:{payload.source_document_id}"
                if payload.source_document_id
                else payload.source_reference
            ),
            additional_context=payload.additional_context,
            actor_id=user_id,
        )
        if payload.source_document_id:
            DocumentService(self.session).attach_requirement(
                project_id, requirement, payload.source_document_id, user_id
            )
        self.session.commit()
        self.session.refresh(requirement)
        return requirement

    def create_candidate(
        self,
        project_id: UUID,
        title: str,
        description: str,
        requirement_type: RequirementType,
        need_ids: list[UUID],
        generated_by: GeneratedByType,
        confidence: Decimal | float | None,
        source_type: RequirementSourceType = RequirementSourceType.AI_FROM_USER_NEED,
        source_reference: str | None = None,
        additional_context: str | None = None,
        source_analysis_run_id: UUID | None = None,
        actor_id: UUID | None = None,
        initiated_by: UUID | None = None,
    ) -> Requirement:
        needs = self._get_source_needs(project_id, need_ids)
        requirement = self.repository.create(
            Requirement(
                project_id=project_id,
                title=title.strip(),
                description=description.strip(),
                type=requirement_type,
                status=RequirementStatus.NEEDS_REVIEW,
                generated_by=generated_by,
                source_type=source_type,
                source_reference=source_reference,
                additional_context=additional_context,
                source_analysis_run_id=source_analysis_run_id,
                confidence=confidence,
            )
        )
        self.session.flush()
        for need in needs:
            self.session.add(NeedRequirementLink(need_id=need.id, requirement_id=requirement.id))
        self.session.flush()
        versions.append_version(
            self.session,
            requirement,
            "AI_GENERATION" if generated_by is GeneratedByType.AI else "MANUAL_CREATE",
            actor_id=actor_id,
            initiated_by=initiated_by or actor_id,
            run_id=source_analysis_run_id if generated_by is GeneratedByType.AI else None,
            need_ids=[need.id for need in needs],
            changed_fields=list(versions.TRACKED_FIELDS),
        )
        return requirement

    def _get_source_needs(self, project_id: UUID, need_ids: list[UUID]) -> list[UserNeed]:
        unique_ids = list(dict.fromkeys(need_ids))
        if not unique_ids:
            return []
        needs = list(
            self.session.scalars(
                select(UserNeed)
                .where(UserNeed.id.in_(unique_ids))
                .order_by(UserNeed.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        )
        if len(needs) != len(unique_ids):
            raise NeedNotFound("One or more user needs were not found")
        if any(need.project_id != project_id for need in needs):
            raise CrossProjectReferenceError(
                "User need and requirement must belong to the same project"
            )
        if any(need.status is not UserNeedStatus.CONFIRMED for need in needs):
            raise InvalidStateTransition("Requirements can only reference confirmed user needs")
        return needs

    def get(
        self,
        requirement_id: UUID,
        with_traceability: bool = False,
        project_id: UUID | None = None,
        user_id: UUID | None = None,
        minimum_role: ProjectRole = ProjectRole.VIEWER,
        for_update: bool = False,
    ) -> Requirement:
        requirement = self.repository.get(requirement_id, with_traceability, for_update)
        if requirement is None or (project_id is not None and requirement.project_id != project_id):
            raise RequirementNotFound("Requirement not found")
        if user_id is not None:
            self.projects.get(requirement.project_id, user_id, minimum_role)
        return requirement

    def list(
        self,
        project_id: UUID,
        page: int,
        page_size: int,
        status: RequirementStatus | None,
        requirement_type: RequirementType | None,
        search: str | None,
        has_open_issues: bool | None,
        user_id: UUID,
    ) -> tuple[list[Requirement], int]:
        self.projects.get(project_id, user_id)
        return self.repository.list(
            project_id,
            page,
            page_size,
            status,
            requirement_type,
            search,
            has_open_issues,
        )

    def update(
        self,
        project_id: UUID,
        requirement_id: UUID,
        payload: RequirementUpdate,
        user_id: UUID,
        if_match: str | None = None,
    ) -> Requirement:
        requirement = self.get(
            requirement_id,
            project_id=project_id,
            user_id=user_id,
            minimum_role=ProjectRole.EDITOR,
            for_update=True,
        )
        if requirement.status not in {RequirementStatus.DRAFT, RequirementStatus.NEEDS_REVIEW}:
            raise InvalidStateTransition("Only draft or review requirements can be edited")
        before = versions.snapshot(requirement)
        versions.ensure_consistent(requirement, getattr(requirement, "_version_head", None), before)
        versions.check_precondition(requirement, if_match, required=True)
        changes = payload.model_dump(exclude_unset=True)
        document_id = changes.pop("source_document_id", None)
        if document_id:
            from app.modules.documents.service import DocumentService

            DocumentService(self.session).get(project_id, document_id, user_id)
            changes["source_reference"] = f"DOC:{document_id}"
        changed = [key for key, value in changes.items() if getattr(requirement, key) != value]
        if not changed:
            if document_id:
                DocumentService(self.session).attach_requirement(
                    project_id, requirement, document_id, user_id
                )
            self.session.commit()
            return requirement
        versions.capture_legacy(self.session, requirement, user_id)
        for field, value in changes.items():
            setattr(requirement, field, value)
        versions.append_version(
            self.session,
            requirement,
            "HUMAN_EDIT",
            actor_id=user_id,
            initiated_by=user_id,
            changed_fields=sorted(changed),
        )
        if document_id:
            DocumentService(self.session).attach_requirement(
                project_id, requirement, document_id, user_id
            )
        requirement.updated_at = datetime.now(UTC)
        self.session.commit()
        self.session.refresh(requirement)
        return requirement

    def reopen(
        self, project_id: UUID, requirement_id: UUID, user_id: UUID, if_match=None
    ) -> Requirement:
        requirement = self.get(
            requirement_id,
            project_id=project_id,
            user_id=user_id,
            minimum_role=ProjectRole.EDITOR,
            for_update=True,
        )
        if requirement.status is not RequirementStatus.APPROVED:
            raise InvalidStateTransition("Only approved requirements can be reopened")
        versions.check_precondition(requirement, if_match)
        versions.capture_legacy(self.session, requirement, user_id)
        proposal_snapshot = snapshot_requirement(requirement)
        approved_event = ReviewDecisionService.latest_decision_for_subject(
            self.session,
            project_id=requirement.project_id,
            subject_type=ReviewSubjectType.REQUIREMENT,
            subject_id=requirement.id,
            decision=ReviewDecision.APPROVED,
        )
        previous_status = requirement.status.value
        requirement.status = RequirementStatus.NEEDS_REVIEW
        requirement.updated_at = datetime.now(UTC)
        requirement.acknowledged_outdated_validation = False
        requirement.acknowledged_open_high_issues = False
        requirement.reviewed_by_id = None
        requirement.reviewed_at = None
        ReviewDecisionService.record(
            self.session,
            project_id=requirement.project_id,
            subject_type=ReviewSubjectType.REQUIREMENT,
            subject_id=requirement.id,
            decision=ReviewDecision.REOPENED,
            previous_status=previous_status,
            new_status=requirement.status.value,
            reviewer_id=user_id,
            source_analysis_run_id=requirement.source_analysis_run_id,
            ai_confidence_snapshot=requirement.confidence,
            proposal_snapshot=proposal_snapshot,
            validation_analysis_run_id=(
                approved_event.validation_analysis_run_id if approved_event else None
            ),
            validation_status_snapshot=(
                approved_event.validation_status_snapshot if approved_event else None
            ),
        )
        self.session.commit()
        self.session.refresh(requirement)
        return requirement

    def approve(
        self,
        project_id: UUID,
        requirement_id: UUID,
        payload: RequirementApprovalRequest,
        user_id: UUID,
        if_match=None,
    ) -> Requirement:
        requirement = self.get(
            requirement_id, True, project_id, user_id, ProjectRole.EDITOR, for_update=True
        )
        if requirement.status is not RequirementStatus.NEEDS_REVIEW:
            raise InvalidStateTransition("Only requirements awaiting review can be approved")
        versions.check_precondition(requirement, if_match)
        outdated, validation_run_id = self.validation_state(requirement)
        has_open_high = any(
            issue.status is IssueStatus.OPEN and issue.severity is IssueSeverity.HIGH
            for issue in requirement.issues
        )
        if outdated:
            raise InvalidStateTransition("Requirement must be revalidated before approval")
        if has_open_high and not payload.acknowledge_open_high_issues:
            raise InvalidStateTransition("Open high-severity issues must be acknowledged")
        note = (payload.review_note or "").strip() or None
        if has_open_high and note is None:
            raise ApprovalReasonRequired(
                "A non-blank review note is required to approve with open high-severity issues",
                details={"requirement_id": str(requirement.id), "reason": "open_high_issues"},
            )
        requirement.acknowledged_outdated_validation = outdated
        requirement.acknowledged_open_high_issues = has_open_high
        requirement.review_note = note
        return self._transition(
            requirement,
            RequirementStatus.APPROVED,
            user_id,
            ReviewDecision.APPROVED,
            note,
            validation_analysis_run_id=validation_run_id,
            validation_status_snapshot="CURRENT",
        )

    def reject(
        self, project_id: UUID, requirement_id: UUID, user_id: UUID, if_match=None
    ) -> Requirement:
        requirement = self.get(
            requirement_id,
            project_id=project_id,
            user_id=user_id,
            minimum_role=ProjectRole.EDITOR,
            for_update=True,
        )
        versions.check_precondition(requirement, if_match)
        outdated, validation_run_id = self.validation_state(requirement)
        validation_status = (
            "NOT_RUN" if validation_run_id is None else "OUTDATED" if outdated else "CURRENT"
        )
        return self._transition(
            requirement,
            RequirementStatus.REJECTED,
            user_id,
            ReviewDecision.REJECTED,
            validation_analysis_run_id=validation_run_id,
            validation_status_snapshot=validation_status,
        )

    def archive(self, project_id: UUID, requirement_id: UUID, user_id: UUID) -> Requirement:
        requirement = self.get(
            requirement_id,
            project_id=project_id,
            user_id=user_id,
            minimum_role=ProjectRole.EDITOR,
            for_update=True,
        )
        if requirement.status is RequirementStatus.ARCHIVED:
            raise InvalidStateTransition("Requirement is already archived")
        requirement.status = RequirementStatus.ARCHIVED
        self.session.commit()
        self.session.refresh(requirement)
        return requirement

    def _transition(
        self,
        requirement: Requirement,
        target: RequirementStatus,
        user_id: UUID,
        decision: ReviewDecision,
        review_note: str | None = None,
        validation_analysis_run_id: UUID | None = None,
        validation_status_snapshot: str | None = None,
    ) -> Requirement:
        if requirement.status is not RequirementStatus.NEEDS_REVIEW:
            raise InvalidStateTransition(
                "Only requirements awaiting review can be approved or rejected"
            )
        versions.capture_legacy(self.session, requirement, user_id)
        proposal_snapshot = snapshot_requirement(requirement)
        if decision is ReviewDecision.APPROVED:
            proposal_snapshot["approval_context"] = {
                "acknowledged_open_high_issues": requirement.acknowledged_open_high_issues,
                "validation_override_permitted": False,
                "open_high_issue_ids": sorted(
                    str(issue.id)
                    for issue in requirement.issues
                    if issue.status is IssueStatus.OPEN and issue.severity is IssueSeverity.HIGH
                ),
            }
        previous_status = requirement.status.value
        requirement.status = target
        requirement.reviewed_by_id = user_id
        requirement.reviewed_at = datetime.now(UTC)
        ReviewDecisionService.record(
            self.session,
            project_id=requirement.project_id,
            subject_type=ReviewSubjectType.REQUIREMENT,
            subject_id=requirement.id,
            decision=decision,
            previous_status=previous_status,
            new_status=target.value,
            reviewer_id=user_id,
            source_analysis_run_id=requirement.source_analysis_run_id,
            ai_confidence_snapshot=requirement.confidence,
            proposal_snapshot=proposal_snapshot,
            validation_analysis_run_id=validation_analysis_run_id,
            validation_status_snapshot=validation_status_snapshot,
            review_note=review_note,
        )
        self.session.commit()
        self.session.refresh(requirement)
        return requirement

    def list_issues(self, project_id: UUID, requirement_id: UUID, user_id: UUID):
        self.get(requirement_id, project_id=project_id, user_id=user_id)
        return self.repository.list_issues(requirement_id)

    def transition_issue(
        self,
        project_id: UUID,
        requirement_id: UUID,
        issue_id: UUID,
        target: IssueStatus,
        user_id: UUID,
    ):
        self.get(
            requirement_id,
            project_id=project_id,
            user_id=user_id,
            minimum_role=ProjectRole.EDITOR,
            for_update=True,
        )
        issue = self.repository.get_issue(issue_id)
        if issue is None or issue.requirement_id != requirement_id:
            raise RequirementIssueNotFound("Requirement issue not found")
        if issue.status is not IssueStatus.OPEN:
            raise InvalidStateTransition("Only open issues can be resolved or dismissed")
        issue.status = target
        issue.resolved_at = datetime.now(UTC)
        issue.resolved_by_id = user_id
        self.session.commit()
        self.session.refresh(issue)
        return issue

    def validation_state(self, requirement: Requirement) -> tuple[bool, UUID | None]:
        run = self.repository.latest_validation_run(requirement.project_id, requirement.id)
        return not self.validation_is_current(requirement, run), run.id if run else None

    def validation_is_current(self, requirement: Requirement, run: AnalysisRun | None) -> bool:
        return validation_is_current(
            requirement, run, self.repository.latest_reopened_at(requirement)
        ) and versions.valid_run_binding(self.session, requirement, run)
