from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, UploadFile, status
from pydantic import AwareDatetime
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_session
from app.api.schemas import DataResponse, ListResponse, PageMeta
from app.db.models import FeedbackNeedLink, User
from app.db.models.enums import FeedbackStatus
from app.modules.feedback.conflict_reviews import ConflictResolution, ConflictReviewService
from app.modules.feedback.contradictions import ContradictionResponse, ContradictionService
from app.modules.feedback.exclusions import ExcludedFeedbackResponse, ExcludedFeedbackService
from app.modules.feedback.hybrid_detection import DetectionRequest, HybridDetectionService
from app.modules.feedback.import_batches import ImportBatchService
from app.modules.feedback.import_preview import (
    ImportConfirmation,
    ImportPreviewResponse,
    ImportPreviewService,
)
from app.modules.feedback.schemas import (
    FeedbackCreate,
    FeedbackImportBatchDetail,
    FeedbackImportBatchMember,
    FeedbackImportBatchSummary,
    FeedbackImportHistoryResponse,
    FeedbackImportResponse,
    FeedbackListResponse,
    FeedbackOriginResponse,
    FeedbackResponse,
    FeedbackUpdate,
    SimilarFeedbackResponse,
)
from app.modules.feedback.service import FeedbackService

project_router = APIRouter(prefix="/projects/{project_id}/feedback", tags=["Feedback"])
router = APIRouter(tags=["Feedback"])


@project_router.get("/exclusions", response_model=ListResponse[ExcludedFeedbackResponse])
def list_excluded_feedback(
    project_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    decided_from: AwareDatetime | None = None,
    decided_before: AwareDatetime | None = None,
    reviewer_id: UUID | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    rows, total = ExcludedFeedbackService(session).list(
        project_id,
        user.id,
        page,
        page_size,
        decided_from=decided_from,
        decided_before=decided_before,
        reviewer_id=reviewer_id,
    )
    return ListResponse(data=rows, meta=PageMeta(page=page, page_size=page_size, total=total))


@project_router.get(
    "/exclusions/{feedback_id}", response_model=DataResponse[ExcludedFeedbackResponse]
)
def get_excluded_feedback(
    project_id: UUID,
    feedback_id: UUID,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    return DataResponse(data=ExcludedFeedbackService(session).get(project_id, feedback_id, user.id))


@project_router.get("/contradiction-reviews/preview", response_model=DataResponse[dict])
def preview_conflict(
    project_id: UUID,
    feedback_a_id: UUID,
    feedback_b_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    return DataResponse(
        data=ConflictReviewService(
            session, request.app.state.settings.contradiction_llm_enabled
        ).inspect(
            project_id,
            feedback_a_id,
            feedback_b_id,
            user.id,
        )
    )


@project_router.get("/contradiction-reviews", response_model=ListResponse[dict])
def list_conflict_reviews(
    project_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    rows, total = ConflictReviewService(session).list(project_id, user.id, page, page_size)
    return ListResponse(data=rows, meta=PageMeta(page=page, page_size=page_size, total=total))


@project_router.get("/contradiction-reviews/{case_id}", response_model=ListResponse[dict])
def conflict_review_history(
    project_id: UUID,
    case_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    rows, total = ConflictReviewService(session).history(
        project_id, case_id, user.id, page, page_size
    )
    return ListResponse(data=rows, meta=PageMeta(page=page, page_size=page_size, total=total))


@project_router.post("/contradiction-reviews/resolve", response_model=DataResponse[dict])
def resolve_conflict(
    project_id: UUID,
    payload: ConflictResolution,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    return DataResponse(
        data=ConflictReviewService(
            session, request.app.state.settings.contradiction_llm_enabled
        ).resolve(project_id, payload, user.id)
    )


@project_router.post("/contradiction-detections", response_model=DataResponse[dict])
async def detect_contradictions(
    project_id: UUID,
    payload: DetectionRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    request.app.state.rate_limiter.check(f"contradiction:{user.id}:{project_id}", 5, 60)
    return DataResponse(
        data=await HybridDetectionService(
            session,
            request.app.state.settings,
            request.app.state.ai_client,
        ).detect(project_id, user.id, payload)
    )


@project_router.get("/contradiction-detections/{run_id}", response_model=DataResponse[dict])
def get_detection_run(
    project_id: UUID,
    run_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    return DataResponse(
        data=HybridDetectionService(
            session,
            request.app.state.settings,
            request.app.state.ai_client,
        ).get(project_id, run_id, user.id)
    )


@project_router.get(
    "/potential-contradictions",
    response_model=ContradictionResponse,
    summary="Read heuristic warnings for opposite feedback requests; not BA-confirmed conflicts",
)
def potential_contradictions(
    project_id: UUID,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ContradictionResponse:
    settings = request.app.state.settings
    return ContradictionService(
        session,
        settings.contradiction_llm_enabled,
        settings.llm_provider != "stub",
    ).list(project_id, current_user.id, page, page_size)


def _single_feedback_response(session: Session, feedback) -> FeedbackResponse:
    from app.modules.documents.schemas import SourceDocumentResponse
    from app.modules.documents.service import DocumentService, public_document

    response = FeedbackResponse.model_validate(feedback)
    (response.source_metadata_editable, response.source_metadata_edit_block_reason) = (
        FeedbackService(session).source_metadata_edit_state(feedback)
    )
    response.origin = FeedbackOriginResponse.model_validate(
        FeedbackService(session).describe_origin(feedback)
    )
    documents = DocumentService(session)
    document = documents.feedback_document(feedback.project_id, feedback.id)
    response.source_document = (
        SourceDocumentResponse.model_validate(public_document(document)) if document else None
    )
    response.source_document_attachable = (
        response.source_metadata_editable is True
        and documents.feedback_anchor(feedback.project_id, feedback.id) is None
        and feedback.import_batch_id is None
        and feedback.public_form_id is None
    )
    return response


@project_router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=DataResponse[FeedbackResponse],
    summary="Record feedback",
)
def create_feedback(
    project_id: UUID,
    payload: FeedbackCreate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> DataResponse[FeedbackResponse]:
    feedback = FeedbackService(session).create(project_id, payload, current_user.id)
    return DataResponse(data=_single_feedback_response(session, feedback))


@project_router.post(
    "/import",
    response_model=DataResponse[ImportPreviewResponse],
    deprecated=True,
    summary="Preview upload (compatibility path); never saves Feedback",
)
@project_router.post("/import/preview", response_model=DataResponse[ImportPreviewResponse])
def preview_import(
    project_id: UUID,
    file: UploadFile,
    request: Request,
    pdf_ocr: bool = False,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    from app.db.models.enums import ProjectRole
    from app.modules.projects.service import ProjectService

    ProjectService(session).get(project_id, current_user.id, ProjectRole.EDITOR)
    settings = request.app.state.settings
    try:
        content = file.file.read(settings.max_import_bytes + 1)
        return DataResponse(
            data=ImportPreviewService(session, settings).preview(
                project_id,
                current_user.id,
                file.filename,
                content,
                pdf_ocr=pdf_ocr,
            )
        )
    finally:
        file.file.close()


@project_router.post(
    "/import/confirm",
    status_code=status.HTTP_201_CREATED,
    response_model=DataResponse[FeedbackImportResponse],
)
def confirm_import(
    project_id: UUID,
    payload: ImportConfirmation,
    request: Request,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
):
    return DataResponse(
        data=ImportPreviewService(session, request.app.state.settings).confirm(
            project_id,
            current_user.id,
            payload,
        )
    )


@project_router.get(
    "", response_model=FeedbackListResponse, summary="List a project's feedback inbox"
)
def list_feedback(
    project_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: FeedbackStatus | None = None,
    source: str | None = None,
    category: str | None = None,
    user_segment: str | None = None,
    is_noise: bool | None = None,
    search: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    recorded_from: AwareDatetime | None = None,
    recorded_before: AwareDatetime | None = None,
    import_batch_id: UUID | None = None,
    origin_kind: Literal["FILE_IMPORT", "MANUAL", "PUBLIC_FORM", "UNKNOWN"] | None = None,
    tab: Literal["ACTIVE", "ARCHIVED"] | None = None,
    channel: Literal[
        "INTERVIEW",
        "SURVEY",
        "USABILITY_TEST",
        "APP_REVIEW",
        "SUPPORT",
        "EMAIL",
        "PUBLIC_FEEDBACK_FORM",
        "MANUAL_RECORD",
        "OTHER",
    ]
    | None = None,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> FeedbackListResponse:
    items, total = FeedbackService(session).list(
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
        current_user.id,
        recorded_from=recorded_from,
        recorded_before=recorded_before,
        import_batch_id=import_batch_id,
        origin_kind=origin_kind,
        tab=tab,
        channel=channel,
    )
    return FeedbackListResponse(
        data=[FeedbackResponse.model_validate(item) for item in items],
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )


@project_router.get("/import-batches", response_model=FeedbackImportHistoryResponse)
def list_import_batches(
    project_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    recorded_from: AwareDatetime | None = None,
    recorded_before: AwareDatetime | None = None,
    filename: str | None = Query(None, max_length=255),
    status: Literal["ACTIVE", "UNDONE"] | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    rows, total = ImportBatchService(session).list(
        project_id,
        user.id,
        page,
        page_size,
        recorded_from=recorded_from,
        recorded_before=recorded_before,
        filename=filename,
        status=status,
    )
    return FeedbackImportHistoryResponse(
        data=[FeedbackImportBatchSummary.model_validate(row) for row in rows],
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )


@project_router.get(
    "/import-batches/{batch_id}", response_model=DataResponse[FeedbackImportBatchDetail]
)
def get_import_batch(
    project_id: UUID,
    batch_id: UUID,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    return DataResponse(
        data=FeedbackImportBatchDetail.model_validate(
            ImportBatchService(session).get(project_id, batch_id, user.id)
        )
    )


@project_router.post(
    "/import-batches/{batch_id}/undo", response_model=DataResponse[FeedbackImportBatchDetail]
)
def undo_import_batch(
    project_id: UUID,
    batch_id: UUID,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    return DataResponse(
        data=FeedbackImportBatchDetail.model_validate(
            ImportBatchService(session).undo(project_id, batch_id, user.id)
        )
    )


@project_router.get(
    "/import-batches/{batch_id}/feedback", response_model=ListResponse[FeedbackImportBatchMember]
)
def list_import_batch_feedback(
    project_id: UUID,
    batch_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    rows, total = ImportBatchService(session).list_feedback(
        project_id, batch_id, user.id, page, page_size
    )
    return ListResponse(
        data=[
            FeedbackImportBatchMember(
                feedback_id=identifier,
                feedback=FeedbackResponse.model_validate(item) if item is not None else None,
            )
            for identifier, item in rows
        ],
        meta=PageMeta(page=page, page_size=page_size, total=total),
    )


@project_router.get(
    "/{feedback_id}",
    response_model=DataResponse[FeedbackResponse],
    summary="Get feedback detail",
)
def get_feedback(
    project_id: UUID,
    feedback_id: UUID,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> DataResponse[FeedbackResponse]:
    feedback = FeedbackService(session).get(project_id, feedback_id, current_user.id)
    response = _single_feedback_response(session, feedback)
    links = session.scalars(
        select(FeedbackNeedLink)
        .where(FeedbackNeedLink.feedback_id == feedback_id)
        .order_by(FeedbackNeedLink.created_at.desc())
    ).all()
    response.grouped_needs = [
        {"need_id": link.need.id, "need_title": link.need.title, "linked_at": link.created_at}
        for link in links
        if link.need.project_id == project_id
    ]
    return DataResponse(data=response)


@project_router.patch(
    "/{feedback_id}", response_model=DataResponse[FeedbackResponse], summary="Edit feedback"
)
def update_feedback(
    project_id: UUID,
    feedback_id: UUID,
    payload: FeedbackUpdate,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> DataResponse[FeedbackResponse]:
    feedback = FeedbackService(session).update(project_id, feedback_id, payload, current_user.id)
    return DataResponse(data=_single_feedback_response(session, feedback))


@project_router.post(
    "/{feedback_id}/archive",
    response_model=DataResponse[FeedbackResponse],
    summary="Archive feedback",
)
def archive_feedback(
    project_id: UUID,
    feedback_id: UUID,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> DataResponse[FeedbackResponse]:
    feedback = FeedbackService(session).archive(project_id, feedback_id, current_user.id)
    return DataResponse(data=_single_feedback_response(session, feedback))


@project_router.delete(
    "/{feedback_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete unused feedback"
)
def delete_feedback(
    project_id: UUID,
    feedback_id: UUID,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> None:
    FeedbackService(session).delete(project_id, feedback_id, current_user.id)


@project_router.get(
    "/{feedback_id}/similar",
    response_model=DataResponse[list[SimilarFeedbackResponse]],
    summary="List persisted similar feedback",
)
def list_similar_feedback(
    project_id: UUID,
    feedback_id: UUID,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> DataResponse[list[SimilarFeedbackResponse]]:
    matches = FeedbackService(session).similar(project_id, feedback_id, current_user.id)
    return DataResponse(
        data=[
            SimilarFeedbackResponse(
                feedback=FeedbackResponse.model_validate(feedback),
                score=link.score,
                analysis_run_id=link.analysis_run_id,
            )
            for feedback, link in matches
        ]
    )
