from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from openpyxl import load_workbook
from pydantic import ValidationError
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import FeedbackNotFound, ImportFileError, InvalidStateTransition
from app.db.models import Feedback, FeedbackNeedLink, FeedbackSimilarityLink, ValidationEvidenceLink
from app.db.models.enums import FeedbackStatus, ProjectRole
from app.modules.feedback.normalizer import normalize_feedback_content
from app.modules.feedback.repository import FeedbackRepository
from app.modules.feedback.schemas import FeedbackCreate, FeedbackUpdate
from app.modules.projects.service import ProjectService


class FeedbackService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.repository = FeedbackRepository(session)
        self.projects = ProjectService(session)

    def create(self, project_id: UUID, payload: FeedbackCreate, user_id: UUID) -> Feedback:
        self.projects.get(project_id, user_id, ProjectRole.EDITOR)
        values = payload.model_dump()
        values["content"] = normalize_feedback_content(values["content"])
        feedback = self.repository.create(
            Feedback(project_id=project_id, submitted_by_id=user_id, **values)
        )
        self.session.commit()
        self.session.refresh(feedback)
        return feedback

    def get(
        self,
        project_id: UUID,
        feedback_id: UUID,
        user_id: UUID,
        minimum_role: ProjectRole = ProjectRole.VIEWER,
    ) -> Feedback:
        feedback = self.repository.get(feedback_id)
        if feedback is None or feedback.project_id != project_id:
            raise FeedbackNotFound("Feedback not found")
        self.projects.get(project_id, user_id, minimum_role)
        return feedback

    def list(
        self,
        project_id: UUID,
        page: int,
        page_size: int,
        status: FeedbackStatus | None = None,
        source: str | None = None,
        category: str | None = None,
        user_segment: str | None = None,
        is_noise: bool | None = None,
        search: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        user_id: UUID | None = None,
    ) -> tuple[list[Feedback], int]:
        self.projects.get(project_id, user_id)
        return self.repository.list(
            project_id,
            page,
            page_size,
            status,
            source,
            category,
            user_segment,
            is_noise,
            search,
            date_from,
            date_to,
        )

    def update(
        self, project_id: UUID, feedback_id: UUID, payload: FeedbackUpdate, user_id: UUID
    ) -> Feedback:
        feedback = self.get(project_id, feedback_id, user_id, ProjectRole.EDITOR)
        self.session.refresh(feedback, with_for_update=True)
        if feedback.status is not FeedbackStatus.NEW:
            raise InvalidStateTransition("Only new feedback can be edited")
        for field, value in payload.model_dump(exclude_unset=True).items():
            if field == "content" and value is not None:
                value = normalize_feedback_content(value)
            setattr(feedback, field, value)
        self.session.commit()
        self.session.refresh(feedback)
        return feedback

    def import_file(
        self,
        project_id: UUID,
        filename: str | None,
        content: bytes,
        user_id: UUID,
    ) -> list[Feedback]:
        self.projects.get(project_id, user_id, ProjectRole.EDITOR)
        suffix = Path(filename or "").suffix.lower()
        if suffix == ".csv":
            rows = self._read_csv(content)
        elif suffix == ".xlsx":
            rows = self._read_xlsx(content)
        else:
            raise ImportFileError("Only .csv and .xlsx files are supported")
        if not rows:
            raise ImportFileError("The import file contains no data rows")
        created: list[Feedback] = []
        errors: list[dict[str, object]] = []
        for row_number, row in enumerate(rows, start=2):
            if self._is_empty_row(row):
                continue
            try:
                payload = FeedbackCreate.model_validate(
                    {
                        "content": row.get("content"),
                        "source": row.get("source") or None,
                        "feedback_date": row.get("feedback_date") or None,
                        "user_segment": row.get("user_segment") or None,
                        "context": row.get("context") or None,
                        "notes": row.get("notes") or None,
                    }
                )
                values = payload.model_dump()
                values["content"] = normalize_feedback_content(values["content"])
                created.append(self.repository.create(Feedback(project_id=project_id, **values)))
            except ValidationError as exc:
                errors.append({"row": row_number, "errors": exc.errors()})
        if errors:
            self.session.rollback()
            raise ImportFileError("One or more import rows are invalid", {"rows": errors})
        if not created:
            raise ImportFileError("The import file contains no valid feedback rows")
        self.session.commit()
        for item in created:
            self.session.refresh(item)
        return created

    @staticmethod
    def _is_empty_row(row: dict[str, object]) -> bool:
        return all(value is None or not str(value).strip() for value in row.values())

    @staticmethod
    def _read_csv(content: bytes) -> list[dict[str, object]]:
        try:
            text = content.decode("utf-8-sig")
            reader = csv.DictReader(io.StringIO(text))
            if reader.fieldnames is None or "content" not in reader.fieldnames:
                raise ImportFileError("Import file must contain a 'content' column")
            return [dict(row) for row in reader]
        except UnicodeDecodeError as exc:
            raise ImportFileError("CSV file must use UTF-8 encoding") from exc

    @staticmethod
    def _read_xlsx(content: bytes) -> list[dict[str, object]]:
        try:
            workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            sheet = workbook.active
            iterator = sheet.iter_rows(values_only=True)
            headers = [str(value).strip() if value is not None else "" for value in next(iterator)]
            if "content" not in headers:
                raise ImportFileError("Import file must contain a 'content' column")
            return [dict(zip(headers, values, strict=False)) for values in iterator]
        except StopIteration:
            return []
        except ImportFileError:
            raise
        except Exception as exc:
            raise ImportFileError("The XLSX file could not be read") from exc

    def archive(self, project_id: UUID, feedback_id: UUID, user_id: UUID) -> Feedback:
        feedback = self.get(project_id, feedback_id, user_id, ProjectRole.EDITOR)
        self.session.refresh(feedback, with_for_update=True)
        if feedback.status is FeedbackStatus.ARCHIVED:
            raise InvalidStateTransition("Feedback is already archived")
        feedback.status = FeedbackStatus.ARCHIVED
        feedback.archived_at = datetime.now(UTC)
        feedback.archived_by_id = user_id
        self.session.commit()
        self.session.refresh(feedback)
        return feedback

    def delete(self, project_id: UUID, feedback_id: UUID, user_id: UUID) -> None:
        feedback = self.get(project_id, feedback_id, user_id, ProjectRole.EDITOR)
        self.session.refresh(feedback, with_for_update=True)
        if feedback.status is not FeedbackStatus.NEW:
            raise InvalidStateTransition(
                "Feedback that has been analyzed or archived cannot be deleted; archive it instead"
            )
        if (
            self.session.scalar(
                select(FeedbackNeedLink).where(FeedbackNeedLink.feedback_id == feedback_id).limit(1)
            )
            is not None
            or self.session.scalar(
                select(ValidationEvidenceLink)
                .where(ValidationEvidenceLink.feedback_id == feedback_id)
                .limit(1)
            )
            is not None
        ):
            raise InvalidStateTransition(
                "Feedback used as evidence cannot be deleted; archive it instead"
            )
        self.session.delete(feedback)
        self.session.commit()

    def similar(
        self, project_id: UUID, feedback_id: UUID, user_id: UUID
    ) -> list[tuple[Feedback, FeedbackSimilarityLink]]:
        self.get(project_id, feedback_id, user_id)
        links = list(
            self.session.scalars(
                select(FeedbackSimilarityLink).where(
                    or_(
                        FeedbackSimilarityLink.feedback_low_id == feedback_id,
                        FeedbackSimilarityLink.feedback_high_id == feedback_id,
                    )
                )
            )
        )
        result = []
        for link in links:
            other_id = (
                link.feedback_high_id
                if link.feedback_low_id == feedback_id
                else link.feedback_low_id
            )
            other = self.repository.get(other_id)
            if other is not None and other.project_id == project_id:
                result.append((other, link))
        return sorted(result, key=lambda item: item[1].score, reverse=True)
