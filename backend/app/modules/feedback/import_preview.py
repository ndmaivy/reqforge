"""Stateless, user/project-bound previews; atomic, replay-safe human confirmation."""

import hashlib
import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath
from typing import Literal
from uuid import UUID, uuid4

import jwt
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select

from app.core.exceptions import DomainError, ImportFileError
from app.db.models import Feedback, FeedbackImportBatch, Project
from app.db.models.enums import ProjectRole
from app.modules.feedback.file_extraction import EXTRACTION_VERSION, ImportLimits, extract_isolated
from app.modules.feedback.local_ocr import OCR_VERSION
from app.modules.feedback.normalizer import normalize_feedback_content
from app.modules.feedback.schemas import (
    FeedbackCreate,
    FeedbackImportResponse,
    FeedbackSourceLocation,
)
from app.modules.projects.service import ProjectService

AUDIENCE = "reqforge-feedback-import-preview"
ROWS_DIGEST_VERSION = "json_numeric_values_v2"


class ImportPreviewError(DomainError):
    code = "IMPORT_PREVIEW_INVALID"
    status_code = 422


class ImportPreviewExpired(ImportPreviewError):
    code = "IMPORT_PREVIEW_EXPIRED"
    status_code = 410


class ImportAlreadyConfirmed(ImportPreviewError):
    code = "IMPORT_ALREADY_CONFIRMED"
    status_code = 409


class DraftFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(max_length=20_000)
    source: str | None = Field(None, max_length=255)
    user_segment: str | None = Field(None, max_length=255)
    context: str | None = Field(None, max_length=20_000)
    notes: str | None = Field(None, max_length=20_000)
    feedback_date: str | None = Field(None, max_length=100)


class PreviewRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[1-9][0-9]{0,5}$")
    fields: DraftFields
    location: FeedbackSourceLocation
    warnings: list[str] = Field(default_factory=list, max_length=20)
    selected: bool = True
    geometry: dict | None = None


class ImportPreviewResponse(BaseModel):
    document_id: UUID | None = None
    preview_token: str
    filename: str
    format: Literal["CSV", "XLSX", "DOCX", "PDF"]
    expires_at: datetime
    rows: list[PreviewRow]
    warnings: list[str]
    extraction_version: str


class ImportEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    row_id: str = Field(pattern=r"^[1-9][0-9]{0,5}$")
    content: str = Field(min_length=1, max_length=20_000)


class ImportConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preview_token: str = Field(min_length=1, max_length=5000)
    original_rows: list[PreviewRow] = Field(min_length=1, max_length=2000)
    edits: list[ImportEdit] = Field(min_length=1, max_length=2000)


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def preview_rows_digest(value):
    """Hash JSON numeric values independently of browser int/float spelling.

    A browser serializes 595.0 as 595. Preserve every field and exact finite numeric
    value; do not alter confirmation digests in historical ImportBatch snapshots.
    """

    def normalize(item):
        if isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError("Preview contains a nonfinite JSON number")
            return int(item) if item.is_integer() else item
        if isinstance(item, dict):
            return {key: normalize(val) for key, val in item.items()}
        if isinstance(item, list):
            return [normalize(val) for val in item]
        return item

    return digest(normalize(value))


class ImportPreviewService:
    def __init__(self, session, settings):
        self.session, self.settings = session, settings
        self.projects = ProjectService(session)

    def limits(self, *, pdf_ocr=False):
        return ImportLimits(
            max_bytes=self.settings.max_import_bytes,
            max_rows=self.settings.import_max_rows,
            max_chars=self.settings.import_max_text_chars,
            max_pages=self.settings.import_pdf_max_pages,
            pdf_ocr=pdf_ocr,
            timeout_seconds=90 if pdf_ocr else 20,
        )

    def preview(self, project_id, user_id, filename, content, *, pdf_ocr=False):
        self.projects.get(project_id, user_id, ProjectRole.EDITOR)
        name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        if not name or len(name) > 255 or any(ord(char) < 32 for char in name):
            raise ImportFileError("Invalid filename", {"reason": "INVALID_FILE"})
        use_ocr = pdf_ocr and PurePosixPath(name).suffix.lower() == ".pdf"
        if use_ocr and not self.settings.import_pdf_ocr_enabled:
            raise ImportFileError("Local OCR is disabled", {"reason": "OCR_DISABLED"})
        extracted = extract_isolated(content, name, self.limits(pdf_ocr=use_ocr))
        rows = []
        for item in extracted["rows"]:
            for key, value in item["fields"].items():
                item["fields"][key] = (
                    None
                    if (value is None or value == "") and key != "content"
                    else str(value or "")
                )
            try:
                row = PreviewRow.model_validate(item)
            except ValidationError as exc:
                raise ImportFileError(
                    "Extracted field exceeds import limits", {"reason": "INVALID_FIELDS"}
                ) from exc
            try:
                FeedbackCreate.model_validate(row.fields.model_dump())
            except ValidationError:
                row.warnings.append("INVALID_FIELDS")
            rows.append(row)
        now = datetime.now(UTC)
        expires = now + timedelta(seconds=self.settings.import_preview_ttl_seconds)
        claims = {
            "aud": AUDIENCE,
            "purpose": "feedback-import-v1",
            "sub": str(user_id),
            "project_id": str(project_id),
            "jti": str(uuid4()),
            "iat": now,
            "exp": expires,
            "filename": name,
            "format": PurePosixPath(name).suffix[1:].upper(),
            "file_sha256": hashlib.sha256(content).hexdigest(),
            "rows_digest": preview_rows_digest([row.model_dump(mode="json") for row in rows]),
            "rows_digest_version": ROWS_DIGEST_VERSION,
            "version": extracted["version"],
        }
        if not self.settings.jwt_secret_key:
            raise ImportPreviewError("Signing key is not configured")
        from app.modules.documents.service import DocumentService

        document = DocumentService(self.session).stage(
            project_id,
            user_id,
            name,
            content,
            self.settings.import_preview_ttl_seconds,
            preview_id=UUID(claims["jti"]),
        )
        claims["document_id"] = str(document.id)
        token = jwt.encode(
            claims, self.settings.jwt_secret_key, algorithm=self.settings.jwt_algorithm
        )
        self.session.commit()
        return ImportPreviewResponse(
            document_id=document.id,
            preview_token=token,
            filename=name,
            format=claims["format"],
            expires_at=expires,
            rows=rows,
            warnings=extracted["warnings"],
            extraction_version=claims["version"],
        )

    def confirm(self, project_id, user_id, payload):
        self.projects.get(project_id, user_id, ProjectRole.EDITOR)
        try:
            claims = jwt.decode(
                payload.preview_token,
                self.settings.jwt_secret_key,
                algorithms=[self.settings.jwt_algorithm],
                audience=AUDIENCE,
                options={"require": ["exp", "iat", "sub", "jti", "aud"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise ImportPreviewExpired(
                "Preview expired; check history before starting another preview"
            ) from exc
        except jwt.InvalidTokenError as exc:
            raise ImportPreviewError("Invalid preview token") from exc
        if (
            claims.get("purpose") != "feedback-import-v1"
            or claims["sub"] != str(user_id)
            or claims.get("project_id") != str(project_id)
        ):
            raise ImportPreviewError("Preview belongs to another user or project")
        try:
            preview_id = UUID(claims["jti"])
            filename = claims["filename"]
            if (
                claims["version"] not in {EXTRACTION_VERSION, OCR_VERSION}
                or not isinstance(filename, str)
                or len(filename) > 255
            ):
                raise ValueError()
        except (KeyError, ValueError, TypeError) as exc:
            raise ImportPreviewError("Invalid preview claims") from exc
        originals = [row.model_dump(mode="json") for row in payload.original_rows]
        digest_version = claims.get("rows_digest_version")
        if digest_version not in (None, ROWS_DIGEST_VERSION):
            raise ImportPreviewError("Unsupported preview digest version; extract again")
        try:
            actual_digest = (
                preview_rows_digest(originals)
                if digest_version == ROWS_DIGEST_VERSION
                else digest(originals)  # Old signed tokens keep their strict original policy.
            )
        except ValueError as exc:
            raise ImportPreviewError("Invalid numeric values in preview rows") from exc
        if actual_digest != claims.get("rows_digest"):
            raise ImportPreviewError("Original preview rows were modified")
        limits = self.limits()
        if len(originals) > limits.max_rows or len(payload.edits) > limits.max_rows:
            raise ImportPreviewError("Import row limit exceeded")
        if (
            sum(len(str(v or "")) for row in originals for v in row["fields"].values())
            > limits.max_chars
        ):
            raise ImportPreviewError("Original text limit exceeded")
        edits = {edit.row_id: edit.content for edit in payload.edits}
        if len(edits) != len(payload.edits) or not set(edits) <= {
            row.id for row in payload.original_rows
        }:
            raise ImportPreviewError("Duplicate or unknown preview row")
        chosen = []
        total = 0
        for row in payload.original_rows:
            if row.id not in edits:
                continue
            try:
                fields = FeedbackCreate.model_validate(
                    {**row.fields.model_dump(), "content": edits[row.id]}
                )
            except ValidationError as exc:
                raise ImportPreviewError(
                    "Invalid feedback fields; correct or remove this row"
                ) from exc
            # Import binds the original document from its signed preview, never a row ID.
            values = fields.model_dump(exclude={"source_document_id"})
            values["content"] = normalize_feedback_content(values["content"])
            total += sum(len(str(value or "")) for value in values.values())
            chosen.append((row, values))
        if total > limits.max_chars:
            raise ImportPreviewError("Edited text limit exceeded")
        confirmation_digest = digest(
            [
                {
                    "row_id": row.id,
                    "values": {
                        **values,
                        "feedback_date": values["feedback_date"].isoformat()
                        if values["feedback_date"]
                        else None,
                    },
                }
                for row, values in chosen
            ]
        )
        try:
            # Serialize confirmations with Undo/exclusion/enqueue at the existing Project gate.
            self.session.scalar(
                select(Project.id).where(Project.id == project_id).with_for_update()
            )
            self.session.expire_all()
            self.projects.get(project_id, user_id, ProjectRole.EDITOR)
            existing = self.session.scalar(
                select(FeedbackImportBatch).where(FeedbackImportBatch.preview_id == preview_id)
            )
            if existing:
                if (
                    existing.project_id != project_id
                    or existing.imported_by_id != user_id
                    or existing.status != "ACTIVE"
                    or (existing.source_snapshot or {}).get("confirmation_digest")
                    != confirmation_digest
                ):
                    raise ImportAlreadyConfirmed("Preview was already confirmed or undone")
                actual = set(
                    self.session.scalars(
                        select(Feedback.id).where(Feedback.import_batch_id == existing.id)
                    )
                )
                if actual != {UUID(value) for value in existing.feedback_ids}:
                    raise ImportAlreadyConfirmed(
                        "Confirmed import was changed; no feedback was recreated"
                    )
                self.session.commit()
                return FeedbackImportResponse(
                    imported_count=existing.imported_count,
                    feedback_ids=existing.feedback_ids,
                    import_batch_id=existing.id,
                )
            batch_id = uuid4()
            from app.modules.documents.service import DocumentService

            documents = DocumentService(self.session)
            if not claims.get("document_id"):
                raise ImportPreviewError("Legacy preview has no retained file; upload again")
            document = documents.promote(project_id, UUID(claims["document_id"]), user_id)
            if document.preview_id != preview_id or document.sha256 != claims["file_sha256"]:
                raise ImportPreviewError("Preview file binding differs")
            items = [
                Feedback(
                    id=uuid4(),
                    project_id=project_id,
                    import_batch_id=batch_id,
                    submitted_by_id=user_id,
                    **values,
                )
                for _, values in chosen
            ]
            source = {
                "format": claims["format"],
                "file_sha256": claims["file_sha256"],
                "extraction_version": claims["version"],
                "confirmation_digest": confirmation_digest,
                "extracted_row_count": len(originals),
                "rows": [
                    {
                        "feedback_id": str(item.id),
                        "location": row.location.model_dump(exclude_none=True),
                        "extracted_content": row.fields.content,
                        "was_edited": edits[row.id] != row.fields.content,
                        "imported_content": item.content,
                        **(
                            {"extraction_method": "tesseract_vie_eng"}
                            if "PDF_OCR_REVIEW" in row.warnings
                            else {}
                        ),
                    }
                    for (row, _), item in zip(chosen, items, strict=True)
                ],
            }
            batch = FeedbackImportBatch(
                id=batch_id,
                project_id=project_id,
                filename=filename,
                imported_by_id=user_id,
                imported_count=len(items),
                feedback_ids=[str(item.id) for item in items],
                created_at=datetime.now(UTC),
                preview_id=preview_id,
                source_snapshot=source,
            )
            self.session.add(batch)
            self.session.flush()
            self.session.add_all(items)
            self.session.flush()
            for (row, _), item in zip(chosen, items, strict=True):
                documents.save_anchor(document, item, row, claims["version"])
            self.session.commit()
            return FeedbackImportResponse(
                imported_count=len(items),
                feedback_ids=[item.id for item in items],
                import_batch_id=batch.id,
            )
        except Exception:
            self.session.rollback()
            raise
