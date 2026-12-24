from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from openpyxl import load_workbook
from pydantic import ValidationError
from sqlalchemy import or_, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.exceptions import (
    FeedbackNotFound,
    ImportFileError,
    ImportUndoBlocked,
    InvalidFeedbackFilter,
    InvalidStateTransition,
)
from app.db.models import (
    Feedback,
    FeedbackImportBatch,
    FeedbackNeedLink,
    FeedbackSimilarityLink,
    Project,
    ValidationEvidenceLink,
)
from app.db.models.enums import FeedbackStatus, ProjectRole
from app.modules.documents.service import DocumentService
from app.modules.feedback.filtering import utc_window
from app.modules.feedback.import_batches import ImportBatchService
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
        document_id = values.pop("source_document_id", None)
        if document_id:
            self.session.scalar(
                select(Project.id).where(Project.id == project_id).with_for_update()
            )
            self.projects.get(project_id, user_id, ProjectRole.EDITOR)
        values["content"] = normalize_feedback_content(values["content"])
        feedback = self.repository.create(
            Feedback(project_id=project_id, submitted_by_id=user_id, **values)
        )
        if document_id:
            self.session.flush()
            DocumentService(self.session).attach_feedback(
                project_id, feedback, document_id, user_id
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

    def describe_origin(self, feedback: Feedback) -> dict:
        """Read-only projection of saved provenance for an already authorized Feedback.

        The editable source/channel and created_at never prove an import or its time.
        Original membership gives an ordinal, not the physical CSV/worksheet row.
        """
        if feedback.import_batch_id is not None:
            batch = self.session.scalar(
                select(FeedbackImportBatch).where(
                    FeedbackImportBatch.id == feedback.import_batch_id,
                    FeedbackImportBatch.project_id == feedback.project_id,
                    FeedbackImportBatch.status == "ACTIVE",
                )
            )
            if batch is None:
                return {"kind": "UNKNOWN"}
            positions = [
                index + 1
                for index, identifier in enumerate(batch.feedback_ids)
                if identifier == str(feedback.id)
            ]
            if len(positions) != 1:
                return {"kind": "UNKNOWN"}
            origin = {"kind": "FILE_IMPORT", "import_batch": batch, "batch_position": positions[0]}
            saved = next(
                (
                    row
                    for row in (batch.source_snapshot or {}).get("rows", [])
                    if row.get("feedback_id") == str(feedback.id)
                ),
                None,
            )
            if saved:
                origin.update(
                    location=saved.get("location"),
                    extracted_content=saved.get("extracted_content"),
                    was_edited=saved.get("was_edited"),
                )
            return origin
        if feedback.public_form_id is not None or (feedback.public_submission_key or "").strip():
            return {"kind": "PUBLIC_FORM"}
        # Audited writes: manual create sets submitted_by_id; pre-batch import did not.
        # Public submissions do not set it. Never guess MANUAL from missing batch alone.
        if feedback.submitted_by_id is not None:
            return {"kind": "MANUAL"}
        return {"kind": "UNKNOWN"}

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
        *,
        recorded_from: datetime | None = None,
        recorded_before: datetime | None = None,
        import_batch_id: UUID | None = None,
        origin_kind: str | None = None,
        tab: str | None = None,
        channel: str | None = None,
    ) -> tuple[list[Feedback], int]:
        self.projects.get(project_id, user_id)
        recorded_from, recorded_before = utc_window(recorded_from, recorded_before)
        if import_batch_id is not None:
            ImportBatchService(self.session).get(project_id, import_batch_id, user_id)
            if origin_kind not in (None, "FILE_IMPORT"):
                raise InvalidFeedbackFilter(
                    "Import batch cannot be combined with a non-file origin"
                )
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
            recorded_from,
            recorded_before,
            import_batch_id,
            origin_kind,
            tab,
            channel,
        )

    def update(
        self, project_id: UUID, feedback_id: UUID, payload: FeedbackUpdate, user_id: UUID
    ) -> Feedback:
        feedback = self.get(project_id, feedback_id, user_id, ProjectRole.EDITOR)
        self.session.refresh(feedback, with_for_update=True)
        if feedback.exclusion is not None:
            raise InvalidStateTransition("Excluded feedback is preserved and cannot be edited")
        if feedback.status is not FeedbackStatus.NEW:
            raise InvalidStateTransition("Only new feedback can be edited")
        changes = payload.model_dump(exclude_unset=True)
        document_requested = "source_document_id" in changes
        document_id = changes.pop("source_document_id", None)
        documents = DocumentService(self.session)
        anchor = documents.feedback_anchor(project_id, feedback_id) if document_requested else None
        if anchor and anchor.document_id != document_id:
            raise InvalidStateTransition(
                "Saved source evidence cannot be replaced or removed",
                {"reason": "source_document_immutable"},
            )
        new_document = document_requested and document_id is not None and anchor is None
        if new_document or (
            "source_metadata" in changes and changes["source_metadata"] != feedback.source_metadata
        ):
            try:
                # Full Project gate also serializes new AnalysisRun FK inserts. NOWAIT
                # avoids waiting in the reverse Feedback->Project lock order.
                self.session.scalar(
                    select(Project.id).where(Project.id == project_id).with_for_update(nowait=True)
                )
                self.projects.get(project_id, user_id, ProjectRole.EDITOR)
                editable, reason = self.source_metadata_edit_state(feedback)
                if not editable:
                    raise InvalidStateTransition(
                        "Source metadata is read-only after AI use "
                        "or when unused status cannot be verified",
                        {"reason": reason, "feedback_id": str(feedback_id)},
                    )
            except DBAPIError as exc:
                self.session.rollback()
                if getattr(exc.orig, "sqlstate", None) in {"55P03", "40P01"}:
                    raise InvalidStateTransition(
                        "Feedback metadata is busy; reload before retrying", {"reason": "busy"}
                    ) from exc
                raise
        for field, value in changes.items():
            if field == "content" and value is not None:
                value = normalize_feedback_content(value)
            setattr(feedback, field, value)
        if new_document:
            documents.attach_feedback(project_id, feedback, document_id, user_id)
        self.session.commit()
        self.session.refresh(feedback)
        return feedback

    def source_metadata_edit_state(self, feedback):
        """Read-only eligibility hint. PATCH rechecks while holding publication locks.

        Live content edits retain Gap1's existing snapshot policy. Newly exposed source
        metadata edits require unused NEW feedback, including NEW retrieved by Validation.
        Review decisions alone do not constitute AI/Need/Requirement consumption.
        """
        if feedback.exclusion is not None:
            return False, "already_excluded"
        if feedback.status is not FeedbackStatus.NEW:
            return False, "not_new"
        try:
            ImportBatchService(self.session)._guard_history(
                feedback.project_id,
                {str(feedback.id)},
                ignore_tables=frozenset(
                    {
                        "feedback_conflict_cases",
                        "feedback_conflict_review_events",
                        "feedback_exclusions",
                    }
                ),
                strict_manifest=True,
            )
        except ImportUndoBlocked as exc:
            return False, exc.details["reason"]
        return True, None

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
        validated: list[dict] = []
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
                values = payload.model_dump(exclude={"source_document_id"})
                values["content"] = normalize_feedback_content(values["content"])
                validated.append(values)
            except ValidationError as exc:
                errors.append({"row": row_number, "errors": exc.errors()})
        if errors:
            self.session.rollback()
            raise ImportFileError("One or more import rows are invalid", {"rows": errors})
        if not validated:
            raise ImportFileError("The import file contains no valid feedback rows")
        name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        if len(name) > 255:
            raise ImportFileError("Import filename must be at most 255 characters")
        batch_id = uuid4()
        created = [
            Feedback(
                id=uuid4(),
                project_id=project_id,
                import_batch_id=batch_id,
                submitted_by_id=user_id,
                **values,
            )
            for values in validated
        ]
        batch = FeedbackImportBatch(
            id=batch_id,
            project_id=project_id,
            filename=name,
            imported_by_id=user_id,
            imported_count=len(created),
            created_at=datetime.now(UTC),
            feedback_ids=[str(item.id) for item in created],
        )
        try:
            self.session.add(batch)
            self.session.flush()
            self.session.add_all(created)
            self.session.commit()
            for item in created:
                self.session.refresh(item)
            return created
        except Exception:
            self.session.rollback()
            raise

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
        from app.db.models import FeedbackConflictCase

        if (
            self.session.scalar(
                select(FeedbackConflictCase.id)
                .where(
                    (FeedbackConflictCase.feedback_a_id == feedback_id)
                    | (FeedbackConflictCase.feedback_b_id == feedback_id)
                )
                .limit(1)
            )
            is not None
        ):
            raise InvalidStateTransition("Feedback with conflict review history cannot be deleted")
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
