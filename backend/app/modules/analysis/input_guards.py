"""Transactional eligibility and active-run reservations for analysis inputs."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import InvalidStateTransition
from app.db.models import AnalysisRun, NeedRequirementLink, Project
from app.db.models.enums import AnalysisStatus, AnalysisType, ProjectStatus


def active_project(session: Session, project_id: UUID) -> Project:
    project = session.get(Project, project_id)
    if project is None or project.status is ProjectStatus.ARCHIVED:
        raise InvalidStateTransition("Analysis requires an active project")
    return project


def lock_enqueue(session: Session, project_id: UUID) -> None:
    # NO KEY UPDATE serializes enqueues but remains compatible with worker FK inserts.
    session.scalar(
        select(Project.id).where(Project.id == project_id).with_for_update(key_share=True)
    )


def lock_inputs(session: Session, model, identifiers):
    return list(
        session.scalars(
            select(model)
            .where(model.id.in_(identifiers))
            .order_by(model.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )


def reserved_ids(
    session: Session, project_id: UUID, operation: AnalysisType, field: str
) -> set[str]:
    snapshots = session.scalars(
        select(AnalysisRun.input_snapshot).where(
            AnalysisRun.project_id == project_id,
            AnalysisRun.analysis_type == operation,
            AnalysisRun.status.in_([AnalysisStatus.PENDING, AnalysisStatus.RUNNING]),
        )
    )
    return {str(item) for snapshot in snapshots for item in (snapshot or {}).get(field, [])}


def ensure_no_requirements(session: Session, need_ids) -> None:
    if (
        session.scalar(
            select(NeedRequirementLink.need_id)
            .where(NeedRequirementLink.need_id.in_(need_ids))
            .limit(1)
        )
        is not None
    ):
        raise InvalidStateTransition("A selected user need already has a linked requirement")
