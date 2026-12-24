from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from app.api.schemas import ListResponse
from app.db.models.enums import FeedbackStatus
from app.modules.documents.schemas import SourceDocumentResponse


class FeedbackSourceMetadata(BaseModel):
    """Explicit non-personal source descriptors, independent of immutable file origin."""

    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal[1] = 1
    reference_code: str | None = Field(None, max_length=120, pattern=r"^[\w. /:-]+$")
    survey_name: str | None = Field(None, max_length=160)
    question_code: str | None = Field(None, max_length=80, pattern=r"^[\w. -]+$")
    session_code: str | None = Field(None, max_length=80, pattern=r"^[\w. -]+$")
    product_version: str | None = Field(None, max_length=80)
    platform: Literal["WEB", "MOBILE", "DESKTOP", "OTHER"] | None = None
    rating: StrictInt | None = Field(None, ge=1, le=5)

    @field_validator(
        "reference_code", "survey_name", "question_code", "session_code", "product_version"
    )
    @classmethod
    def trim_value(cls, value):
        return value.strip() or None if value is not None else None

    @model_validator(mode="after")
    def bounded_payload(self):
        if len(json.dumps(self.model_dump(), ensure_ascii=False).encode()) > 2048:
            raise ValueError("Source metadata must not exceed 2048 UTF-8 bytes")
        return self


class FeedbackCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=20_000)
    source: str | None = Field(default=None, max_length=255)
    source_metadata: FeedbackSourceMetadata | None = None
    source_document_id: UUID | None = None
    user_segment: str | None = Field(default=None, max_length=255)
    context: str | None = None
    notes: str | None = None
    feedback_date: datetime | None = None
    category: str | None = Field(default=None, max_length=100)

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("content must not be blank")
        return value


class FeedbackUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str | None = Field(default=None, min_length=1, max_length=20_000)
    source: str | None = Field(default=None, max_length=255)
    source_metadata: FeedbackSourceMetadata | None = None
    source_document_id: UUID | None = None
    user_segment: str | None = Field(default=None, max_length=255)
    context: str | None = None
    notes: str | None = None
    feedback_date: datetime | None = None
    category: str | None = Field(default=None, max_length=100)
    is_noise: bool | None = None

    @field_validator("content")
    @classmethod
    def strip_content(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("content must not be blank")
        return value


class FeedbackNeedSummary(BaseModel):
    need_id: UUID
    need_title: str
    linked_at: datetime


class FeedbackImportBatchSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    project_id: UUID
    filename: str
    imported_by_id: UUID
    imported_count: int
    created_at: datetime
    status: str
    undone_at: datetime | None
    undone_by_id: UUID | None


class FeedbackSourceLocation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Literal["CSV", "XLSX", "DOCX", "PDF"]
    page: int | None = Field(None, ge=1)
    paragraph: int | None = Field(None, ge=1)
    table: int | None = Field(None, ge=1)
    row: int | None = Field(None, ge=1)
    column: int | None = Field(None, ge=1)
    sheet: str | None = Field(None, max_length=255)
    line_start: int | None = Field(None, ge=1)
    line_end: int | None = Field(None, ge=1)


class FeedbackOriginResponse(BaseModel):
    kind: Literal["FILE_IMPORT", "MANUAL", "PUBLIC_FORM", "UNKNOWN"]
    import_batch: FeedbackImportBatchSummary | None = None
    batch_position: int | None = None
    location: FeedbackSourceLocation | None = None
    extracted_content: str | None = None
    was_edited: bool | None = None


class FeedbackExclusionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    event_id: UUID
    created_at: datetime


class FeedbackResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    content: str
    source: str | None
    source_metadata: FeedbackSourceMetadata | None = None
    source_metadata_editable: bool | None = None
    source_metadata_edit_block_reason: str | None = None
    source_document: SourceDocumentResponse | None = None
    source_document_attachable: bool | None = None
    user_segment: str | None
    context: str | None
    notes: str | None
    feedback_date: datetime | None
    category: str | None
    is_noise: bool
    status: FeedbackStatus
    public_form_id: UUID | None
    submitted_by_id: UUID | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    import_batch_id: UUID | None = None
    recorded_at: datetime | None = None
    origin: FeedbackOriginResponse | None = None
    grouped_needs: list[FeedbackNeedSummary] = Field(default_factory=list)
    exclusion: FeedbackExclusionResponse | None = None


class FeedbackImportResponse(BaseModel):
    imported_count: int
    feedback_ids: list[UUID]
    import_batch_id: UUID


class FeedbackImportBatchDetail(FeedbackImportBatchSummary):
    feedback_ids: list[UUID]


class FeedbackImportBatchMember(BaseModel):
    feedback_id: UUID
    feedback: FeedbackResponse | None


class SimilarFeedbackResponse(BaseModel):
    feedback: FeedbackResponse
    score: Decimal
    analysis_run_id: UUID | None


class FeedbackListResponse(ListResponse[FeedbackResponse]):
    filter_version: Literal["ingestion_v1"] = "ingestion_v1"


class FeedbackImportHistoryResponse(ListResponse[FeedbackImportBatchSummary]):
    filter_version: Literal["ingestion_v1"] = "ingestion_v1"
