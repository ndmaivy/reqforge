from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_session
from app.api.schemas import DataResponse, ListResponse, PageMeta
from app.db.models import User
from app.modules.analysis.need_matching.schemas import MatchingProposalResponse, MatchingResolution
from app.modules.analysis.need_matching.service import MatchingProposalService

router = APIRouter(prefix="/projects/{project_id}/matching-proposals", tags=["Feedback Matching"])


@router.get("", response_model=ListResponse[MatchingProposalResponse])
def list_proposals(
    project_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: Literal["PENDING_REVIEW", "APPLIED", "NO_NEED"] | None = None,
    analysis_run_id: UUID | None = None,
    feedback_id: UUID | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    rows, total = MatchingProposalService(session).list(
        project_id, user.id, page, page_size, status, analysis_run_id, feedback_id
    )
    return ListResponse(
        data=[MatchingProposalResponse.model_validate(row) for row in rows],
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )


@router.get("/{proposal_id}", response_model=DataResponse[MatchingProposalResponse])
def get_proposal(
    project_id: UUID,
    proposal_id: UUID,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    row = MatchingProposalService(session).get(project_id, proposal_id, user.id)
    return DataResponse(data=MatchingProposalResponse.model_validate(row))


@router.post("/{proposal_id}/resolve", response_model=DataResponse[MatchingProposalResponse])
def resolve_proposal(
    project_id: UUID,
    proposal_id: UUID,
    payload: MatchingResolution,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    row = MatchingProposalService(session).resolve(project_id, proposal_id, payload, user.id)
    return DataResponse(data=MatchingProposalResponse.model_validate(row))
