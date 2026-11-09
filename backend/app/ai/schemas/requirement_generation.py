from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.ai.schemas.confidence import ConfidenceScore
from app.db.models.enums import RequirementType


class CandidateRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1)
    type: RequirementType
    source_need_ids: list[UUID] = Field(min_length=1)
    confidence: ConfidenceScore | None


class RequirementGenerationOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirements: list[CandidateRequirement]
