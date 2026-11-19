"""Batch undo never deletes evidence/history. Coarse, fail-closed Project gate for publication."""

import re
from datetime import UTC, datetime
from typing import NoReturn
from uuid import UUID

from sqlalchemy import JSON, String, Text, delete, exists, func, or_, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ImportUndoBlocked, NotFoundError
from app.db.base import Base
from app.db.models import AnalysisRun, Feedback, FeedbackImportBatch, Project
from app.db.models.enums import AnalysisStatus, AnalysisType, FeedbackStatus, ProjectRole
from app.modules.analysis.input_guards import lock_inputs
from app.modules.feedback.filtering import utc_window
from app.modules.projects.service import ProjectService

_UUID = re.compile(
    r"(?<![0-9a-f])[0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12}(?![0-9a-f])",
    re.I,
)


def contains_feedback(value, identifiers: set[str]) -> bool:
    if isinstance(value, str):
        return bool({str(UUID(item)) for item in _UUID.findall(value)} & identifiers)
    if isinstance(value, dict):
        return any(
            contains_feedback(key, identifiers) or contains_feedback(item, identifiers)
            for key, item in value.items()
        )
    if isinstance(value, (list, tuple)):
        return any(contains_feedback(item, identifiers) for item in value)
    return False


def blocked(reason: str) -> NoReturn:
    raise ImportUndoBlocked("Import cannot be undone safely", {"reason": reason})


def has_evidence_manifest(run: AnalysisRun) -> bool:
    """Recognize actual dispatcher input shapes; an arbitrary context is not proof."""
    snapshot = run.input_snapshot
    if not isinstance(snapshot, dict):
        return False
    if run.analysis_type is AnalysisType.FEEDBACK_ANALYSIS:
        return isinstance(snapshot.get("feedback_ids"), list)
    context = snapshot.get("context")
    if not isinstance(context, dict):
        return False
    if run.analysis_type is AnalysisType.REQUIREMENT_VALIDATION:
        return isinstance(context.get("feedback"), list)
    if run.analysis_type is AnalysisType.REQUIREMENT_GENERATION:
        return isinstance(context.get("needs"), list) and all(
            isinstance(need, dict) and isinstance(need.get("feedback"), list)
            for need in context["needs"]
        )
    return False


def has_verified_evidence_manifest(run: AnalysisRun) -> bool:
    """CON-02 proof requires actual identifier rows, not merely a list-shaped value."""
    if not has_evidence_manifest(run):
        return False

    def identifiers(values, key=None):
        try:
            for value in values:
                identifier = value if key is None else value[key]
                if not isinstance(identifier, str):
                    return False
                UUID(identifier)
            return True
        except (KeyError, TypeError, ValueError):
            return False

    snapshot = run.input_snapshot
    if run.analysis_type is AnalysisType.FEEDBACK_ANALYSIS:
        return identifiers(snapshot["feedback_ids"])
    context = snapshot["context"]
    if run.analysis_type is AnalysisType.REQUIREMENT_VALIDATION:
        return identifiers(context["feedback"], "id") and all(
            isinstance(context[key], list) and identifiers(context[key], "feedback_id")
            for key in ("grouping_evidence", "validation_evidence_candidates")
            if key in context
        )
    return all(identifiers(need["feedback"], "id") for need in context["needs"])


class ImportBatchService:
    def __init__(self, session: Session):
        self.session = session
        self.projects = ProjectService(session)

    def get(self, project_id: UUID, batch_id: UUID, user_id: UUID):
        self.projects.get(project_id, user_id)
        row = self.session.scalar(
            select(FeedbackImportBatch).where(
                FeedbackImportBatch.id == batch_id, FeedbackImportBatch.project_id == project_id
            )
        )
        if row is None:
            raise NotFoundError("Import batch not found")
        return row

    def list(
        self,
        project_id,
        user_id,
        page,
        page_size,
        *,
        recorded_from=None,
        recorded_before=None,
        filename=None,
        status=None,
    ):
        self.projects.get(project_id, user_id)
        recorded_from, recorded_before = utc_window(recorded_from, recorded_before)
        conditions = [FeedbackImportBatch.project_id == project_id]
        if recorded_from is not None:
            conditions.append(FeedbackImportBatch.created_at >= recorded_from)
        if recorded_before is not None:
            conditions.append(FeedbackImportBatch.created_at < recorded_before)
        if filename and filename.strip():
            conditions.append(
                FeedbackImportBatch.filename.icontains(filename.strip(), autoescape=True)
            )
        if status is not None:
            conditions.append(FeedbackImportBatch.status == status)
        query = select(FeedbackImportBatch).where(*conditions)
        rows = list(
            self.session.scalars(
                query.order_by(FeedbackImportBatch.created_at.desc(), FeedbackImportBatch.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        total = (
            self.session.scalar(
                select(func.count()).select_from(FeedbackImportBatch).where(*conditions)
            )
            or 0
        )
        return rows, total

    def list_feedback(self, project_id, batch_id, user_id, page, page_size):
        """Page original membership, including IDs whose Feedback no longer exists.

        Content is live, not an import-time snapshot. Never substitute another batch's
        or project's record for an original ID, even if a manifest is inconsistent.
        """
        batch = self.get(project_id, batch_id, user_id)
        selected = [
            UUID(item) for item in batch.feedback_ids[(page - 1) * page_size : page * page_size]
        ]
        records = {
            feedback.id: feedback
            for feedback in self.session.scalars(
                select(Feedback).where(
                    Feedback.id.in_(selected),
                    Feedback.project_id == project_id,
                    Feedback.import_batch_id == batch_id,
                )
            )
        }
        members = [(identifier, records.get(identifier)) for identifier in selected]
        return members, len(batch.feedback_ids)

    def _guard_history(
        self, project_id, identifiers, *, ignore_tables=frozenset(), strict_manifest=False
    ):
        # All statuses: even FAILED runs may have consumed feedback and must remain auditable.
        runs = self.session.scalars(select(AnalysisRun).where(AnalysisRun.project_id == project_id))
        for run in runs:
            if run.status in {AnalysisStatus.PENDING, AnalysisStatus.RUNNING}:
                blocked("active_analysis")
            snapshot = run.input_snapshot
            if run.analysis_type is not AnalysisType.CONSISTENCY_CHECK and not (
                has_verified_evidence_manifest(run)
                if strict_manifest
                else has_evidence_manifest(run)
            ):
                blocked("unverifiable_history")
            if any(
                contains_feedback(value, identifiers)
                for value in (snapshot, run.output_json, run.error_message)
            ):
                blocked("analysis_history")

        uuid_ids = [UUID(item) for item in identifiers]
        for table in Base.metadata.tables.values():
            if table.name in ignore_tables:
                continue
            # Protect any relational dependency, regardless of ON DELETE behavior.
            refs = [fk.parent for fk in table.foreign_keys if fk.column.table.name == "feedback"]
            if (
                refs
                and self.session.scalar(
                    select(1)
                    .select_from(table)
                    .where(or_(*(column.in_(uuid_ids) for column in refs)))
                    .limit(1)
                )
                is not None
            ):
                blocked("dependent_data")
            if table.name in {"feedback", "feedback_import_batches", "analysis_runs"}:
                continue
            columns = [
                column for column in table.c if isinstance(column.type, (JSON, Text, String))
            ]
            if not columns:
                continue
            if "project_id" in table.c:
                scope = table.c.project_id == project_id
            elif "requirement_id" in table.c:
                requirements = Base.metadata.tables["requirements"]
                scope = exists(
                    select(requirements.c.id).where(
                        requirements.c.id == table.c.requirement_id,
                        requirements.c.project_id == project_id,
                    )
                )
            else:
                continue
            for row in self.session.execute(select(*columns).where(scope)).yield_per(100):
                if any(contains_feedback(value, identifiers) for value in row):
                    blocked("historical_reference")

    def undo(self, project_id: UUID, batch_id: UUID, user_id: UUID):
        self.projects.get(project_id, user_id, ProjectRole.EDITOR)
        try:
            # Full Project lock also conflicts with new AnalysisRun FK inserts. NOWAIT avoids
            # waiting in an opposite lock order to Feedback->Project matching resolution.
            self.session.scalar(
                select(Project.id).where(Project.id == project_id).with_for_update(nowait=True)
            )
            self.session.get(Project, project_id, populate_existing=True)
            self.projects.get(project_id, user_id, ProjectRole.EDITOR)
            batch = self.session.scalar(
                select(FeedbackImportBatch)
                .where(
                    FeedbackImportBatch.id == batch_id, FeedbackImportBatch.project_id == project_id
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if batch is None:
                raise NotFoundError("Import batch not found")
            if batch.status != "ACTIVE":
                blocked("already_undone")
            try:
                ids = {str(UUID(item)) for item in batch.feedback_ids}
            except (ValueError, TypeError, AttributeError):
                blocked("membership_changed")
            if len(ids) != batch.imported_count:
                blocked("membership_changed")
            # Check before waiting on Feedback locks: a worker/reviewer owning those locks
            # already has a run/proposal visible here. Never wait for it while gating Project.
            self._guard_history(project_id, ids)
            items = lock_inputs(self.session, Feedback, [UUID(item) for item in ids])
            actual = set(
                self.session.scalars(
                    select(Feedback.id).where(
                        Feedback.project_id == project_id, Feedback.import_batch_id == batch_id
                    )
                )
            )
            if (
                actual != {UUID(item) for item in ids}
                or len(items) != len(ids)
                or any(
                    item.project_id != project_id or item.import_batch_id != batch_id
                    for item in items
                )
            ):
                blocked("membership_changed")
            if any(item.status is not FeedbackStatus.NEW for item in items):
                blocked("not_new")
            self._guard_history(project_id, ids)
            result = self.session.execute(
                delete(Feedback).where(
                    Feedback.project_id == project_id,
                    Feedback.import_batch_id == batch_id,
                    Feedback.id.in_([UUID(item) for item in ids]),
                )
            )
            if result.rowcount != batch.imported_count:
                blocked("membership_changed")
            batch.status = "UNDONE"
            batch.undone_at = datetime.now(UTC)
            batch.undone_by_id = user_id
            self.session.commit()
            self.session.refresh(batch)
            return batch
        except IntegrityError:
            self.session.rollback()
            blocked("dependent_data")
        except DBAPIError as exc:
            self.session.rollback()
            if getattr(exc.orig, "sqlstate", None) in {"55P03", "40P01"}:
                blocked("project_busy")
            raise
        except Exception:
            self.session.rollback()
            raise
