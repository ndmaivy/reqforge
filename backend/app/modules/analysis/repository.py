from __future__ import annotations

from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import AnalysisRun
from app.db.models.enums import AnalysisStatus, AnalysisType


class AnalysisRunRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(
        self,
        project_id: UUID,
        analysis_type: AnalysisType,
        model: str | None,
        input_snapshot: dict[str, object],
        idempotency_key: str,
        created_by_id: UUID,
        subject_requirement_id: UUID | None = None,
        max_attempts: int = 3,
    ) -> AnalysisRun:
        run = AnalysisRun(
            project_id=project_id,
            analysis_type=analysis_type,
            model=model,
            input_snapshot=input_snapshot,
            idempotency_key=idempotency_key,
            created_by_id=created_by_id,
            subject_requirement_id=subject_requirement_id,
            max_attempts=max_attempts,
            status=AnalysisStatus.PENDING,
        )
        self.session.add(run)
        return run

    def get_by_idempotency(
        self, project_id: UUID, created_by_id: UUID, idempotency_key: str
    ) -> AnalysisRun | None:
        return self.session.scalar(
            select(AnalysisRun).where(
                AnalysisRun.project_id == project_id,
                AnalysisRun.created_by_id == created_by_id,
                AnalysisRun.idempotency_key == idempotency_key,
            )
        )

    def get(self, run_id: UUID) -> AnalysisRun | None:
        return self.session.get(AnalysisRun, run_id)

    def list(
        self,
        project_id: UUID,
        page: int,
        page_size: int,
        analysis_type: AnalysisType | None,
        status: AnalysisStatus | None,
        requirement_id: UUID | None = None,
    ) -> tuple[list[AnalysisRun], int]:
        filters = [AnalysisRun.project_id == project_id]
        if analysis_type is not None:
            filters.append(AnalysisRun.analysis_type == analysis_type)
        if status is not None:
            filters.append(AnalysisRun.status == status)
        if requirement_id is not None:
            filters.extend(
                [
                    AnalysisRun.analysis_type == AnalysisType.REQUIREMENT_VALIDATION,
                    or_(
                        AnalysisRun.subject_requirement_id == requirement_id,
                        and_(
                            AnalysisRun.subject_requirement_id.is_(None),
                            AnalysisRun.input_snapshot["requirement_id"].as_string()
                            == str(requirement_id),
                        ),
                    ),
                ]
            )
        statement = (
            select(AnalysisRun)
            .where(*filters)
            .order_by(AnalysisRun.created_at.desc(), AnalysisRun.id.desc())
        )
        runs = list(self.session.scalars(statement.offset((page - 1) * page_size).limit(page_size)))
        total = (
            self.session.scalar(select(func.count()).select_from(AnalysisRun).where(*filters)) or 0
        )
        return runs, total
