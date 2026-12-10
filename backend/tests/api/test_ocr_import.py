from unittest.mock import Mock

from sqlalchemy import select

from app.db.models import FeedbackImportBatch
from app.modules.feedback import import_preview, local_ocr
from app.modules.feedback.file_extraction import extract_direct
from tests.api.test_document_import_preview import base, counts, payload
from tests.api.test_projects_feedback import create_project
from tests.fixtures.document_builders import pdf


def test_ocr_preview_confirm_preserves_original_and_replay(client, monkeypatch):
    project = create_project(client)["id"]
    path = base(project)
    files = {"file": ("scan.pdf", pdf(["", ""], scanned=True))}
    denied = client.post(path + "/preview?pdf_ocr=true", files=files)
    assert denied.json()["error"]["details"]["reason"] == "OCR_DISABLED"
    monkeypatch.setattr(client.app.state.settings, "import_pdf_ocr_enabled", True)
    # Fake recognition only. Real PDF parsing, preview signing and confirm persistence run.
    monkeypatch.setattr(import_preview, "extract_isolated", extract_direct)
    monkeypatch.setattr(local_ocr, "open_document", lambda _: (Mock(), "tesseract"))
    monkeypatch.setattr(
        local_ocr, "recognize_page", lambda _, __, page, ___: (f"Phản hồi trang {page}.", False)
    )
    response = client.post(path + "/preview?pdf_ocr=true", files=files)
    assert response.status_code == 200
    draft = response.json()["data"]
    assert counts(client) == (0, 0)
    assert draft["extraction_version"] == local_ocr.OCR_VERSION
    assert [row["selected"] for row in draft["rows"]] == [False, False]
    body = payload(draft)
    body["edits"] = [{"row_id": "2", "content": "Phản hồi đã sửa."}]
    saved = client.post(path + "/confirm", json=body)
    assert saved.status_code == 201
    assert client.post(path + "/confirm", json=body).json() == saved.json()
    assert counts(client) == (1, 1)
    with client.app.state.session_factory() as session:
        batch = session.scalar(select(FeedbackImportBatch))
        assert batch.source_snapshot["extraction_version"] == local_ocr.OCR_VERSION
        original = batch.source_snapshot["rows"][0]
        assert original["location"]["page"] == 2
        assert original["extraction_method"] == "tesseract_vie_eng"
        assert original["extracted_content"] == "Phản hồi trang 2."
        assert original["imported_content"] == "Phản hồi đã sửa."
