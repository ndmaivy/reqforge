from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db.models.enums import (
    FeedbackStatus,
    GeneratedByType,
    IssueSeverity,
    IssueStatus,
    RequirementIssueType,
    RequirementSourceType,
    RequirementStatus,
    RequirementType,
    UserNeedStatus,
    ValidationEvidenceOrigin,
    ValidationEvidenceRelation,
)


class RequirementCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1)
    type: RequirementType
    need_ids: list[UUID] = Field(default_factory=list)
    source_type: RequirementSourceType = RequirementSourceType.MANUAL
    source_reference: str | None = Field(default=None, max_length=500)
    source_document_id: UUID | None = None
    additional_context: str | None = None

    @field_validator("title", "description")
    @classmethod
    def strip_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be blank")
        return value


class RequirementUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, min_length=1)
    type: RequirementType | None = None
    source_type: RequirementSourceType | None = None
    source_reference: str | None = Field(default=None, max_length=500)
    source_document_id: UUID | None = None
    additional_context: str | None = None

    @field_validator("title", "description", "type", "source_type", mode="before")
    @classmethod
    def reject_null_content(cls, value):
        if value is None:
            raise ValueError("Content fields cannot be null")
        return value

    @field_validator("title", "description")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("value must not be blank")
        return value


class RequirementApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    acknowledge_outdated_validation: bool = Field(
        default=False,
        deprecated=True,
        description="Compatibility only; outdated or missing validation always blocks approval.",
    )
    acknowledge_open_high_issues: bool = False
    review_note: str | None = Field(default=None, max_length=2_000)

    @field_validator("review_note")
    @classmethod
    def normalize_note(cls, value):
        return value.strip() or None if value is not None else None


class RequirementRevisionSuggestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue_ids: list[UUID] = Field(min_length=1, max_length=20)


class RequirementRevisionSuggestionResponse(BaseModel):
    current_requirement: str
    suggested_requirement: str
    addressed_issues: list[UUID]
    conflict: str | None = None


class RequirementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    title: str
    description: str
    type: RequirementType
    status: RequirementStatus
    generated_by: GeneratedByType
    source_type: RequirementSourceType
    source_reference: str | None
    additional_context: str | None
    source_analysis_run_id: UUID | None
    reviewed_by_id: UUID | None
    review_note: str | None
    acknowledged_outdated_validation: bool
    acknowledged_open_high_issues: bool
    reviewed_at: datetime | None
    current_version_id: UUID | None = None
    current_version_number: int | None = None
    recorded_edit_count: int | None = None
    version_history_status: str = "NOT_RECORDED"
    content_etag: str
    confidence: Decimal | None
    created_at: datetime
    updated_at: datetime


class RequirementIssueResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    requirement_id: UUID
    issue_type: RequirementIssueType
    severity: IssueSeverity
    description: str
    evidence: str | None
    suggestion: str | None
    suggested_change: str | None
    suggested_requirement: str | None
    confidence: Decimal | None
    status: IssueStatus
    source_analysis_run_id: UUID | None
    resolved_at: datetime | None
    resolved_by_id: UUID | None
    created_at: datetime
    updated_at: datetime


class NeedEvidence(BaseModel):
    id: UUID
    title: str
    description: str
    status: UserNeedStatus


class FeedbackEvidence(BaseModel):
    id: UUID
    content: str
    source: str | None
    feedback_date: datetime | None


class RequirementEvidenceResponse(BaseModel):
    requirement_id: UUID
    needs: list[NeedEvidence]
    feedback: list[FeedbackEvidence]


class RequirementValidationEvidenceResponse(BaseModel):
    """Evidence captured by the latest completed requirement validation run."""

    model_config = ConfigDict(from_attributes=True)

    feedback_id: UUID
    evidence_origin: ValidationEvidenceOrigin
    retrieval_rank: int | None
    retrieval_score: Decimal | None
    validation_relation: ValidationEvidenceRelation | None
    validation_rationale: str | None
    feedback_status: FeedbackStatus | None
    feedback_content: str | None
    snapshot_available: bool = False


class RequirementDetailResponse(RequirementResponse):
    needs: list[NeedEvidence]
    issues: list[RequirementIssueResponse]
    validation_outdated: bool
    latest_validation_run_id: UUID | None
    validation_evidence: list[RequirementValidationEvidenceResponse] = Field(default_factory=list)


class RequirementVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    project_id: UUID
    requirement_id: UUID
    version_number: int
    snapshot_schema_version: str
    content_snapshot: dict
    content_hash: str
    validation_fingerprint: str
    validation_fingerprint_version: str
    change_kind: str
    actor_type: str
    actor_user_id: UUID | None
    initiated_by_user_id: UUID | None
    change_analysis_run_id: UUID | None
    proposal_source_analysis_run_id: UUID | None
    changed_fields: list[str]
    change_note: str | None
    recorded_at: datetime


class RequirementVersionDifference(BaseModel):
    field: str
    before: object
    after: object


class RequirementVersionComparison(BaseModel):
    requirement_id: UUID
    from_version: int
    to_version: int
    differences: list[RequirementVersionDifference]
