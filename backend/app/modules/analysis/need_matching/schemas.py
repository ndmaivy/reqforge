from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class MatchingProposalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    project_id: UUID
    analysis_run_id: UUID
    feedback_id: UUID
    signal_index: int
    llm_proposed_need_id: UUID | None
    proposed_need_id: UUID | None
    match_decision: str
    matching_score: Decimal | None
    reason: str
    matching_snapshot: dict[str, Any]
    status: str
    resolution: str | None
    final_need_id: UUID | None
    reviewed_by_id: UUID | None
    resolved_at: datetime | None
    review_note: str | None
    resolution_snapshot: dict[str, Any] | None
    created_at: datetime


class MatchingResolution(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resolution: Literal["LINK_EXISTING", "CREATE_NEW", "NO_NEED"]
    need_id: UUID | None = None
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, min_length=1, max_length=20000)
    review_note: str | None = Field(default=None, max_length=2000)

    @field_validator("title", "description")
    @classmethod
    def non_blank(cls, value):
        if value is not None and not value.strip():
            raise ValueError("Text must not be blank")
        return value.strip() if value is not None else None

    @field_validator("review_note")
    @classmethod
    def normalize_review_note(cls, value):
        return value.strip() or None if value is not None else None

    @model_validator(mode="after")
    def valid_resolution(self):
        if self.resolution == "NO_NEED" and self.review_note is None:
            raise ValueError("NO_NEED requires a nonblank review_note")
        if self.resolution == "LINK_EXISTING":
            if self.need_id is None or self.title is not None or self.description is not None:
                raise ValueError("LINK_EXISTING requires only need_id")
        elif self.need_id is not None:
            raise ValueError("Only LINK_EXISTING accepts need_id")
        if self.resolution == "NO_NEED" and (
            self.title is not None or self.description is not None
        ):
            raise ValueError("NO_NEED cannot create a need")
        return self
