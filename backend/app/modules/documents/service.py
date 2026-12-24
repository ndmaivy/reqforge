"""Project-authorized, transactional database storage for verifiable source evidence."""

import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath
from uuid import uuid4

from sqlalchemy import func, select

from app.core.exceptions import DomainError, InvalidStateTransition, NotFoundError
from app.db.models import (
    AnalysisRun,
    Feedback,
    FeedbackNeedLink,
    NeedRequirementLink,
    Project,
    Requirement,
    RequirementDocumentCitation,
    SourceAnchor,
    SourceDocument,
    UserNeed,
)
from app.db.models.enums import ProjectRole
from app.modules.projects.service import ProjectService


class DocumentUnavailable(NotFoundError):
    code = "SOURCE_DOCUMENT_UNAVAILABLE"


class DocumentQuota(DomainError):
    code = "SOURCE_STAGING_LIMIT"
    status_code = 429


def public_document(row):
    return {
        "id": row.id,
        "project_id": row.project_id,
        "filename": row.filename,
        "sha256": row.sha256,
        "mime_type": row.mime_type,
        "byte_size": row.byte_size,
        "uploaded_by_id": row.uploaded_by_id,
        "created_at": row.created_at,
        "status": row.status,
        "expires_at": row.expires_at,
    }


def utc(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class DocumentService:
    def __init__(self, session):
        self.session = session

    def gate(self, project_id, user_id, role=ProjectRole.VIEWER):
        ProjectService(self.session).get(project_id, user_id, role)

    def stage(self, project_id, user_id, filename, content, ttl, *, preview_id=None):
        self.gate(project_id, user_id, ProjectRole.EDITOR)
        self.session.scalar(select(Project.id).where(Project.id == project_id).with_for_update())
        now = datetime.now(UTC)
        self.purge_expired(project_id, user_id, now)
        count = self.session.scalar(
            select(func.count())
            .select_from(SourceDocument)
            .where(
                SourceDocument.project_id == project_id,
                SourceDocument.uploaded_by_id == user_id,
                SourceDocument.status == "STAGED",
            )
        )
        if count >= 10:
            raise DocumentQuota("Cancel an unused preview or wait for its expiry")
        suffix = PurePosixPath(filename).suffix.lower()
        row = SourceDocument(
            id=uuid4(),
            project_id=project_id,
            uploaded_by_id=user_id,
            filename=filename,
            content=content,
            sha256=hashlib.sha256(content).hexdigest(),
            byte_size=len(content),
            mime_type={
                ".pdf": "application/pdf",
                ".csv": "text/csv",
                ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            }[suffix],
            storage_key="db:" + str(uuid4()),
            preview_id=preview_id,
            status="STAGED",
            created_at=now,
            expires_at=now + timedelta(seconds=ttl),
        )
        self.session.add(row)
        self.session.flush()
        return row

    def purge_expired(self, project_id, user_id, now=None):
        # Only own uncommitted staging, in bounded batches. Never delete retained documents.
        for row in self.session.scalars(
            select(SourceDocument)
            .where(
                SourceDocument.project_id == project_id,
                SourceDocument.uploaded_by_id == user_id,
                SourceDocument.status == "STAGED",
                SourceDocument.expires_at <= (now or datetime.now(UTC)),
            )
            .limit(100)
            .with_for_update()
        ):
            self.session.delete(row)
        self.session.flush()

    def get(self, project_id, document_id, user_id, *, lock=False):
        self.gate(project_id, user_id)
        query = (
            select(SourceDocument)
            .where(
                SourceDocument.id == document_id,
                SourceDocument.project_id == project_id,
            )
            .execution_options(populate_existing=True)
        )
        if lock:
            query = query.with_for_update()
        row = self.session.scalar(query)
        if (
            row is None
            or row.status == "STAGED"
            and (row.uploaded_by_id != user_id or utc(row.expires_at) <= datetime.now(UTC))
        ):
            raise DocumentUnavailable("Source file is missing, expired or inaccessible")
        return row

    def checked_bytes(self, row):
        content = row.content
        if len(content) != row.byte_size or hashlib.sha256(content).hexdigest() != row.sha256:
            raise DocumentUnavailable("Source file integrity could not be verified")
        return content

    def promote(self, project_id, document_id, user_id):
        row = self.get(project_id, document_id, user_id, lock=True)
        self.checked_bytes(row)
        if row.status == "STAGED":
            row.status, row.expires_at = "AVAILABLE", None
        return row

    def cancel(self, project_id, document_id, user_id):
        self.gate(project_id, user_id, ProjectRole.EDITOR)
        self.session.scalar(select(Project.id).where(Project.id == project_id).with_for_update())
        row = self.get(project_id, document_id, user_id, lock=True)
        if row.status != "STAGED" or row.uploaded_by_id != user_id:
            raise InvalidStateTransition("A retained source file cannot be cancelled")
        self.session.delete(row)
        self.session.commit()

    def save_anchor(self, document, feedback, preview_row, version):
        row = SourceAnchor(
            project_id=document.project_id,
            document_id=document.id,
            feedback_id=feedback.id,
            page=preview_row.location.page,
            quote=preview_row.fields.content,
            extraction_version=version,
            geometry=preview_row.geometry
            or {
                "trusted": False,
                "rects": [],
                "reason": "NO_VERIFIED_COORDINATES",
            },
            created_at=datetime.now(UTC),
        )
        self.session.add(row)
        return row

    def attach_requirement(self, project_id, requirement, document_id, user_id):
        row = self.promote(project_id, document_id, user_id)
        if self.session.scalar(
            select(RequirementDocumentCitation.id).where(
                RequirementDocumentCitation.requirement_id == requirement.id,
                RequirementDocumentCitation.document_id == document_id,
            )
        ):
            return
        self.session.add(
            RequirementDocumentCitation(
                project_id=project_id,
                requirement_id=requirement.id,
                document_id=row.id,
                created_by_id=user_id,
                created_at=datetime.now(UTC),
            )
        )

    def feedback_anchor(self, project_id, feedback_id):
        return self.session.scalar(
            select(SourceAnchor).where(
                SourceAnchor.project_id == project_id, SourceAnchor.feedback_id == feedback_id
            )
        )

    def feedback_document(self, project_id, feedback_id):
        anchor = self.feedback_anchor(project_id, feedback_id)
        if not anchor:
            return None
        return self.session.scalar(
            select(SourceDocument).where(
                SourceDocument.id == anchor.document_id,
                SourceDocument.project_id == project_id,
                SourceDocument.status == "AVAILABLE",
            )
        )

    def attach_feedback(self, project_id, feedback, document_id, user_id):
        """Caller holds Feedback + Project gates. Only the first binding is writable."""
        self.gate(project_id, user_id, ProjectRole.EDITOR)
        if feedback.project_id != project_id:
            raise NotFoundError("Feedback does not belong to Project")
        existing = self.feedback_anchor(project_id, feedback.id)
        if existing:
            if existing.document_id == document_id:
                return
            raise InvalidStateTransition(
                "Saved source evidence cannot be replaced or removed",
                {"reason": "source_document_immutable"},
            )
        if document_id is None:
            return
        if feedback.import_batch_id is not None or feedback.public_form_id is not None:
            raise InvalidStateTransition(
                "Existing import/public provenance cannot be reassigned",
                {"reason": "source_origin_immutable"},
            )
        document = self.promote(project_id, document_id, user_id)
        self.session.add(
            SourceAnchor(
                project_id=project_id,
                document_id=document.id,
                feedback_id=feedback.id,
                page=None,
                quote="",  # No extraction occurred; never pretend live text is a quote.
                extraction_version="feedback_document_attachment_v1",
                geometry={
                    "trusted": False,
                    "rects": [],
                    "reason": "DOCUMENT_LEVEL_REFERENCE",
                    "attachment_metadata": {"actor_user_id": str(user_id)},
                },
                created_at=datetime.now(UTC),
            )
        )
        self.session.flush()

    def feedback_citation(self, project_id, feedback_id):
        anchor = self.feedback_anchor(project_id, feedback_id)
        if not anchor:
            return None
        document = self.session.get(SourceDocument, anchor.document_id)
        if document is None or document.status != "AVAILABLE":
            return None
        attachment = anchor.extraction_version == "feedback_document_attachment_v1"
        geometry = dict(anchor.geometry)
        metadata = geometry.pop("attachment_metadata", {})
        return {
            "anchor_id": str(anchor.id),
            "document_id": str(document.id),
            "filename": document.filename,
            "sha256": document.sha256,
            "mime_type": document.mime_type,
            "page": anchor.page,
            "quote": None if attachment else anchor.quote,
            "geometry": geometry,
            "extraction_version": anchor.extraction_version,
            "feedback_id": str(feedback_id),
            "binding": "DOCUMENT_LEVEL_REFERENCE" if attachment else "IMMUTABLE_IMPORT_ORIGINAL",
            "attached_by_id": metadata.get("actor_user_id") if attachment else None,
            "attached_at": anchor.created_at.isoformat() if attachment else None,
        }

    def citations(
        self,
        project_id,
        user_id,
        *,
        feedback_id=None,
        need_id=None,
        requirement_id=None,
        validation_run_id=None,
        validation_feedback_id=None,
    ):
        self.gate(project_id, user_id)
        if sum(x is not None for x in (feedback_id, need_id, requirement_id)) != 1:
            raise InvalidStateTransition("Choose exactly one source subject")
        model, identifier = (
            (Feedback, feedback_id)
            if feedback_id
            else ((UserNeed, need_id) if need_id else (Requirement, requirement_id))
        )
        subject = self.session.get(model, identifier)
        if subject is None or subject.project_id != project_id:
            raise NotFoundError("Source subject not found")
        if validation_run_id:
            if not requirement_id:
                raise InvalidStateTransition("Validation history requires a requirement")
            run = self.session.get(AnalysisRun, validation_run_id)
            if (
                run is None
                or run.project_id != project_id
                or (run.input_snapshot or {}).get("requirement_id") != str(requirement_id)
            ):
                raise NotFoundError("Validation run not found")
            # New runs store bindings in input. Legacy has no verified citation binding.
            captured = (run.input_snapshot or {}).get("source_citations", [])
            return [
                item
                for item in captured
                if validation_feedback_id is None
                or item.get("feedback_id") == str(validation_feedback_id)
            ]
        identifiers = (
            [feedback_id]
            if feedback_id
            else list(
                self.session.scalars(
                    select(FeedbackNeedLink.feedback_id)
                    .join(
                        Feedback,
                        Feedback.id == FeedbackNeedLink.feedback_id,
                    )
                    .where(
                        Feedback.project_id == project_id,
                        FeedbackNeedLink.need_id.in_(
                            [need_id]
                            if need_id
                            else select(NeedRequirementLink.need_id).where(
                                NeedRequirementLink.requirement_id == requirement_id,
                            )
                        ),
                    )
                    .order_by(FeedbackNeedLink.feedback_id)
                    .distinct()
                )
            )
        )
        result = [c for fid in identifiers if (c := self.feedback_citation(project_id, fid))]
        if requirement_id:
            for row in self.session.scalars(
                select(RequirementDocumentCitation)
                .where(
                    RequirementDocumentCitation.project_id == project_id,
                    RequirementDocumentCitation.requirement_id == requirement_id,
                )
                .order_by(RequirementDocumentCitation.created_at, RequirementDocumentCitation.id)
            ):
                document = self.session.get(SourceDocument, row.document_id)
                result.append(
                    {
                        "document_id": str(document.id),
                        "filename": document.filename,
                        "sha256": document.sha256,
                        "mime_type": document.mime_type,
                        "page": 1 if document.mime_type == "application/pdf" else None,
                        "quote": None,
                        "geometry": {
                            "trusted": False,
                            "rects": [],
                            "reason": "DOCUMENT_LEVEL_REFERENCE",
                        },
                        "binding": "DOCUMENT_LEVEL_REFERENCE",
                    }
                )
        return result
