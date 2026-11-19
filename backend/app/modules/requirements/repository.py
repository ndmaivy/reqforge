from __future__ import annotations

from uuid import UUID

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import (
    AnalysisRun,
    FeedbackNeedLink,
    NeedRequirementLink,
    Requirement,
    RequirementIssue,
    ReviewDecisionEvent,
    UserNeed,
    ValidationEvidenceLink,
)
from app.db.models.enums import (
    AnalysisStatus,
    AnalysisType,
    IssueStatus,
    RequirementStatus,
    RequirementType,
    ReviewDecision,
    ReviewSubjectType,
)
from app.modules.requirements.versions import attach, read_statement


class RequirementRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, requirement: Requirement) -> Requirement:
        self.session.add(requirement)
        return requirement

    def get(
        self, requirement_id: UUID, with_traceability: bool = False, for_update: bool = False
    ) -> Requirement | None:
        if for_update:
            # Lock first, then read the head in a fresh statement after any wait.
            # A joined SELECT FOR UPDATE can retain the pre-wait MVCC view of a new version.
            locked = self.session.scalar(
                select(Requirement)
                .where(Requirement.id == requirement_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if locked is None:
                return None
        statement = read_statement(
            select(Requirement).where(Requirement.id == requirement_id)
        ).options(selectinload(Requirement.need_links))
        if with_traceability:
            statement = statement.options(
                selectinload(Requirement.need_links)
                .selectinload(NeedRequirementLink.need)
                .selectinload(UserNeed.feedback_links)
                .selectinload(FeedbackNeedLink.feedback),
                selectinload(Requirement.issues),
            )
        row = self.session.execute(statement).first()
        return attach(*row) if row else None

    def list(
        self,
        project_id: UUID,
        page: int,
        page_size: int,
        status: RequirementStatus | None,
        requirement_type: RequirementType | None,
        search: str | None,
        has_open_issues: bool | None,
    ) -> tuple[list[Requirement], int]:
        filters = [Requirement.project_id == project_id]
        if status is not None:
            filters.append(Requirement.status == status)
        if requirement_type is not None:
            filters.append(Requirement.type == requirement_type)
        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                Requirement.title.ilike(pattern) | Requirement.description.ilike(pattern)
            )
        open_issue = exists().where(
            RequirementIssue.requirement_id == Requirement.id,
            RequirementIssue.status == IssueStatus.OPEN,
        )
        if has_open_issues is True:
            filters.append(open_issue)
        elif has_open_issues is False:
            filters.append(~open_issue)
        statement = (
            select(Requirement)
            .where(*filters)
            .options(selectinload(Requirement.need_links))
            .order_by(Requirement.created_at.desc())
        )
        items = list(
            attach(*row)
            for row in self.session.execute(
                read_statement(statement).offset((page - 1) * page_size).limit(page_size)
            )
        )
        total = (
            self.session.scalar(select(func.count()).select_from(Requirement).where(*filters)) or 0
        )
        return items, total

    def list_issues(self, requirement_id: UUID) -> list[RequirementIssue]:
        statement = (
            select(RequirementIssue)
            .where(RequirementIssue.requirement_id == requirement_id)
            .order_by(RequirementIssue.created_at.desc())
        )
        return list(self.session.scalars(statement))

    def get_issue(self, issue_id: UUID) -> RequirementIssue | None:
        return self.session.get(RequirementIssue, issue_id)

    def latest_validation_run(self, project_id: UUID, requirement_id: UUID) -> AnalysisRun | None:
        statement = (
            select(AnalysisRun)
            .where(
                AnalysisRun.project_id == project_id,
                AnalysisRun.analysis_type == AnalysisType.REQUIREMENT_VALIDATION,
                AnalysisRun.status == AnalysisStatus.COMPLETED,
            )
            .order_by(AnalysisRun.completed_at.desc(), AnalysisRun.id.desc())
        )
        for run in self.session.scalars(statement):
            snapshot = run.input_snapshot or {}
            if snapshot.get("requirement_id") == str(requirement_id):
                return run
        return None

    def latest_reopened_at(self, requirement: Requirement):
        return self.session.scalar(
            select(func.max(ReviewDecisionEvent.decided_at)).where(
                ReviewDecisionEvent.project_id == requirement.project_id,
                ReviewDecisionEvent.subject_type == ReviewSubjectType.REQUIREMENT,
                ReviewDecisionEvent.subject_id == requirement.id,
                ReviewDecisionEvent.decision == ReviewDecision.REOPENED,
            )
        )

    def lock_validation_publication(self, requirement_id: UUID) -> UUID | None:
        # Serialize publishing issues/run completion with Edit/Approve, without
        # holding a row lock during the provider call or replacing evaluated input.
        return self.session.scalar(
            select(Requirement.id).where(Requirement.id == requirement_id).with_for_update()
        )

    def validation_evidence_for_run(
        self, requirement_id: UUID, run: AnalysisRun | None
    ) -> list[ValidationEvidenceLink]:
        """Use the exact run selected for currency, without a second latest-run lookup."""
        if run is None:
            return []
        statement = (
            select(ValidationEvidenceLink)
            .where(
                ValidationEvidenceLink.analysis_run_id == run.id,
                ValidationEvidenceLink.requirement_id == requirement_id,
            )
            .order_by(
                ValidationEvidenceLink.evidence_origin,
                ValidationEvidenceLink.retrieval_rank.asc().nulls_last(),
                ValidationEvidenceLink.feedback_id,
            )
        )
        return list(self.session.scalars(statement))
