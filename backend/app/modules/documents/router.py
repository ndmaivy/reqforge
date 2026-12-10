from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, UploadFile
from sqlalchemy import func, or_, select

from app.api.dependencies import get_current_user, get_session
from app.api.schemas import DataResponse, ListResponse, PageMeta
from app.core.exceptions import ImportFileError
from app.db.models import SourceDocument
from app.db.models.enums import ProjectRole
from app.modules.documents.schemas import SourceDocumentResponse
from app.modules.documents.service import DocumentService, public_document

router = APIRouter(prefix="/projects/{project_id}", tags=["Source documents"])


@router.post("/documents", status_code=201, response_model=DataResponse[SourceDocumentResponse])
def upload_document(
    project_id: UUID,
    file: UploadFile,
    request: Request,
    session=Depends(get_session),
    user=Depends(get_current_user),
):
    from app.modules.feedback.file_extraction import extract_isolated
    from app.modules.feedback.import_preview import ImportPreviewService

    service = DocumentService(session)
    service.gate(project_id, user.id, ProjectRole.EDITOR)
    settings = request.app.state.settings
    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    try:
        content = file.file.read(settings.max_import_bytes + 1)
    finally:
        file.file.close()
    if not name.lower().endswith(".pdf") or len(name) > 255 or any(ord(c) < 32 for c in name):
        raise ImportFileError("Phase 1 source references require a PDF", {"reason": "INVALID_FILE"})
    # Same bounded active-content/page checks as Import, never an unvalidated attachment.
    extract_isolated(
        content,
        name,
        ImportPreviewService(session, settings).limits(
            pdf_ocr=settings.import_pdf_ocr_enabled,
        ),
    )
    row = service.stage(project_id, user.id, name, content, settings.import_preview_ttl_seconds)
    session.commit()
    return DataResponse(data=public_document(row))


@router.get("/documents", response_model=ListResponse[SourceDocumentResponse])
def list_documents(
    project_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session=Depends(get_session),
    user=Depends(get_current_user),
):
    from datetime import UTC, datetime

    DocumentService(session).gate(project_id, user.id)
    query = select(SourceDocument).where(
        SourceDocument.project_id == project_id,
        or_(
            SourceDocument.status == "AVAILABLE",
            (
                (SourceDocument.uploaded_by_id == user.id)
                & (SourceDocument.expires_at > datetime.now(UTC))
            ),
        ),
    )
    count = session.scalar(select(func.count()).select_from(query.subquery()))
    rows = session.scalars(
        query.order_by(SourceDocument.created_at.desc(), SourceDocument.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return ListResponse(
        data=[public_document(row) for row in rows],
        meta=PageMeta(page=page, page_size=page_size, total=count),
    )


@router.get("/documents/{document_id}", response_model=DataResponse[SourceDocumentResponse])
def document_detail(
    project_id: UUID,
    document_id: UUID,
    session=Depends(get_session),
    user=Depends(get_current_user),
):
    return DataResponse(
        data=public_document(
            DocumentService(session).get(
                project_id,
                document_id,
                user.id,
            )
        )
    )


@router.get("/documents/{document_id}/content")
def document_content(
    project_id: UUID,
    document_id: UUID,
    session=Depends(get_session),
    user=Depends(get_current_user),
):
    from urllib.parse import quote

    service = DocumentService(session)
    row = service.get(project_id, document_id, user.id)
    return Response(
        content=service.checked_bytes(row),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''"
            + quote(
                row.filename,
                safe="",
            ),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/documents/{document_id}/pages/{page}")
def document_page(
    project_id: UUID,
    document_id: UUID,
    page: int,
    session=Depends(get_session),
    user=Depends(get_current_user),
):
    from app.modules.documents.rendering import render_isolated

    service = DocumentService(session)
    row = service.get(project_id, document_id, user.id)
    if row.mime_type != "application/pdf" or not 1 <= page <= 200:
        raise ImportFileError("PDF page required", {"reason": "INVALID_PAGE"})
    image = render_isolated(service.checked_bytes(row), page)
    return Response(
        content=image,
        media_type="image/png",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/documents/{document_id}/staging", status_code=204)
def cancel_staging(
    project_id: UUID,
    document_id: UUID,
    session=Depends(get_session),
    user=Depends(get_current_user),
):
    DocumentService(session).cancel(project_id, document_id, user.id)
    return Response(status_code=204)


@router.get("/source-citations", response_model=DataResponse[list[dict]])
def source_citations(
    project_id: UUID,
    feedback_id: UUID | None = None,
    need_id: UUID | None = None,
    requirement_id: UUID | None = None,
    validation_run_id: UUID | None = None,
    validation_feedback_id: UUID | None = None,
    session=Depends(get_session),
    user=Depends(get_current_user),
):
    return DataResponse(
        data=DocumentService(session).citations(
            project_id,
            user.id,
            feedback_id=feedback_id,
            need_id=need_id,
            requirement_id=requirement_id,
            validation_run_id=validation_run_id,
            validation_feedback_id=validation_feedback_id,
        )
    )
