from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class SourceDocumentResponse(BaseModel):
    id: UUID
    project_id: UUID
    filename: str
    sha256: str
    mime_type: str
    byte_size: int
    uploaded_by_id: UUID
    created_at: datetime
    status: Literal["STAGED", "AVAILABLE"]
    expires_at: datetime | None
