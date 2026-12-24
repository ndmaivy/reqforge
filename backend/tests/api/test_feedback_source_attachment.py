"""Real bounded PDF validation + disposable SQLite; never a Manual database."""

import hashlib
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import pytest
from sqlalchemy import func, select, update

from app.db.models import Feedback, SourceAnchor, SourceDocument
from app.modules.documents.service import DocumentService
from tests.api.test_backend_completion import register
from tests.api.test_projects_feedback import create_project
from tests.api.test_source_documents import citations, documents, import_pdf
from tests.api.test_validation_evidence import _create_requirement, _start_validation
from tests.fixtures.document_builders import pdf


def upload(client, project, raw=None, name="interview.pdf"):
    response = client.post(
        documents(project), files={"file": (name, raw or pdf(["A source document."]))}
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def feedback_path(project, identifier=""):
    return f"/api/v1/projects/{project}/feedback" + (f"/{identifier}" if identifier else "")


def create(client, project, document=None):
    body = {"content": "BA recorded a notification request.", "source": "INTERVIEW"}
    if document:
        body["source_document_id"] = document["id"]
    response = client.post(feedback_path(project), json=body)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def test_create_feedback_attaches_real_pdf_without_extraction_or_fake_anchor(client):
    project = create_project(client)["id"]
    sample = Path(__file__).resolve().parents[3] / (
        "docs/manual_e2e_samples/source_documents_phase1/01_text_vi.pdf"
    )
    raw = sample.read_bytes()
    with patch(
        "app.modules.feedback.file_extraction.extract_isolated",
        side_effect=AssertionError("Attachments must not extract feedback"),
    ):
        document = upload(client, project, raw, sample.name)
    feedback = create(client, project, document)
    assert feedback["source_document"]["id"] == document["id"]
    assert feedback["source_document"]["status"] == "AVAILABLE"
    assert not feedback["source_document_attachable"]
    row = citations(client, project, feedback_id=feedback["id"]).json()["data"][0]
    assert row["binding"] == "DOCUMENT_LEVEL_REFERENCE"
    assert row["quote"] is None and row["page"] is None
    assert row["geometry"] == {"trusted": False, "rects": [], "reason": "DOCUMENT_LEVEL_REFERENCE"}
    assert row["attached_by_id"] == client.get("/api/v1/auth/me").json()["data"]["id"]
    assert row["sha256"] == hashlib.sha256(raw).hexdigest()
    assert client.get(documents(project) + f"/{document['id']}/content").content == raw
    assert client.get(feedback_path(project, feedback["id"])).json()["data"]["source_document"]


def test_edit_preserves_source_and_forbids_replacement_removal_without_partial_changes(client):
    project = create_project(client)["id"]
    original, other = upload(client, project), upload(client, project, name="other.pdf")
    feedback = create(client, project, original)
    path = feedback_path(project, feedback["id"])
    frozen = deepcopy(citations(client, project, feedback_id=feedback["id"]).json()["data"])
    assert client.patch(path, json={"content": "BA edited the live feedback."}).status_code == 200
    for identifier in [other["id"], None]:
        response = client.patch(path, json={"source_document_id": identifier, "content": "No"})
        assert response.status_code == 409
        assert response.json()["error"]["details"]["reason"] == "source_document_immutable"
    assert client.patch(path, json={"source_document_id": original["id"]}).status_code == 200
    assert client.get(path).json()["data"]["content"] == "BA edited the live feedback."
    assert citations(client, project, feedback_id=feedback["id"]).json()["data"] == frozen
    assert client.get(documents(project) + f"/{other['id']}").json()["data"]["status"] == "STAGED"


def test_legacy_reference_stays_metadata_not_verified_evidence_and_manual_file_is_optional(client):
    project = create_project(client)["id"]
    document = upload(client, project)
    body = {
        "content": "Direct interview with no file.",
        "source_metadata": {
            "schema_version": 1,
            "reference_code": "DOC:" + document["id"],
            "session_code": "Interview-21",
        },
    }
    result = client.post(feedback_path(project), json=body)
    assert result.status_code == 201
    feedback = result.json()["data"]
    assert feedback["source_document"] is None and feedback["source_document_attachable"]
    assert citations(client, project, feedback_id=feedback["id"]).json()["data"] == []
    assert (
        client.post(
            feedback_path(project),
            json={"content": "Forged reference", "source_document_id": "Interview-21"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            feedback_path(project),
            json={"content": "Forged reference", "source_reference": "Interview-21"},
        ).status_code
        == 422
    )
    attached = client.patch(
        feedback_path(project, feedback["id"]), json={"source_document_id": document["id"]}
    )
    assert attached.status_code == 200
    assert attached.json()["data"]["source_metadata"] == feedback["source_metadata"]


def test_project_isolation_editor_uploader_privacy_and_viewer_download(client):
    project, other = create_project(client)["id"], create_project(client)["id"]
    doc = upload(client, project)
    count_before = client.get(feedback_path(other)).json()["meta"]["total"]
    assert (
        client.post(
            feedback_path(other), json={"content": "Wrong project", "source_document_id": doc["id"]}
        ).status_code
        == 404
    )
    assert client.get(feedback_path(other)).json()["meta"]["total"] == count_before
    _, token = register(client, "attachment-viewer@example.test")
    headers = {"Authorization": "Bearer " + token}
    assert (
        client.post(
            f"/api/v1/projects/{project}/members",
            json={"email": "attachment-viewer@example.test", "role": "VIEWER"},
        ).status_code
        == 201
    )
    assert (
        client.get(documents(project) + f"/{doc['id']}/content", headers=headers).status_code == 404
    )
    row = create(client, project, doc)
    assert client.get(feedback_path(project, row["id"]), headers=headers).status_code == 200
    assert (
        client.get(documents(project) + f"/{doc['id']}/content", headers=headers).status_code == 200
    )
    assert client.get(documents(other) + f"/{doc['id']}/content").status_code == 404
    assert (
        client.post(
            documents(project), headers=headers, files={"file": ("x.pdf", pdf(["Valid file."]))}
        ).status_code
        == 403
    )
    assert (
        client.post(
            feedback_path(project),
            headers=headers,
            json={"content": "Viewer write", "source_document_id": doc["id"]},
        ).status_code
        == 403
    )


def test_new_feedback_consumed_by_validation_cannot_gain_a_new_source(client):
    project = create_project(client)["id"]
    requirement = _create_requirement(client, project)
    content = client.get(f"/api/v1/projects/{project}/requirements/{requirement}").json()["data"][
        "description"
    ]
    row = client.post(feedback_path(project), json={"content": content}).json()["data"]
    run = _start_validation(client, project, requirement)
    assert run["status"] == "COMPLETED"
    doc = upload(client, project)
    response = client.patch(
        feedback_path(project, row["id"]), json={"source_document_id": doc["id"]}
    )
    assert response.status_code == 409
    assert citations(client, project, feedback_id=row["id"]).json()["data"] == []


def test_import_anchor_quote_and_original_document_survive_content_edit(client):
    project = create_project(client)["id"]
    _, _, _, result = import_pdf(client, project, ["1. The original feedback."])
    identifier = result["feedback_ids"][0]
    before = citations(client, project, feedback_id=identifier).json()["data"]
    assert (
        client.patch(
            feedback_path(project, identifier),
            json={"content": "Edited text does not replace original extraction."},
        ).status_code
        == 200
    )
    doc = upload(client, project)
    assert (
        client.patch(
            feedback_path(project, identifier), json={"source_document_id": doc["id"]}
        ).status_code
        == 409
    )
    assert citations(client, project, feedback_id=identifier).json()["data"] == before
    assert before[0]["binding"] == "IMMUTABLE_IMPORT_ORIGINAL"
    assert before[0]["quote"] == "The original feedback."


def test_attachment_promotion_and_feedback_roll_back_together(client):
    project = create_project(client)["id"]
    doc = upload(client, project)
    original = DocumentService.attach_feedback

    def fail_after_binding(service, *args):
        original(service, *args)
        raise RuntimeError("injected attachment failure")

    with patch.object(DocumentService, "attach_feedback", fail_after_binding):
        with pytest.raises(RuntimeError, match="injected attachment"):
            create(client, project, doc)
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Feedback)) == 0
        assert session.scalar(select(func.count()).select_from(SourceAnchor)) == 0
        assert session.get(SourceDocument, UUID(doc["id"])).status == "STAGED"
    create(client, project, doc)


def test_corrupt_bytes_are_rejected_before_committing_a_feedback(client):
    project = create_project(client)["id"]
    doc = upload(client, project)
    with client.app.state.session_factory() as session:
        # Corrupt only this disposable DB via Core SQL, bypassing ORM immutability.
        session.execute(
            update(SourceDocument)
            .where(SourceDocument.id == UUID(doc["id"]))
            .values(content=b"x" * doc["byte_size"])
        )
        session.commit()
    response = client.post(
        feedback_path(project), json={"content": "Do not save", "source_document_id": doc["id"]}
    )
    assert response.status_code == 404
    assert client.get(feedback_path(project)).json()["meta"]["total"] == 0


@pytest.mark.parametrize("kind", ["broken", "empty", "password", "javascript"])
def test_invalid_attachment_creates_no_document_or_feedback(client, kind):
    project = create_project(client)["id"]
    raw = {
        "broken": b"%PDF-1.7\nnot-a-pdf",
        "empty": b"",
        "password": pdf(["Secret test PDF."], encrypted=True),
        "javascript": pdf(["Unsafe test PDF."], javascript=True),
    }[kind]
    response = client.post(documents(project), files={"file": ("invalid.pdf", raw)})
    assert response.status_code == 422
    assert client.get(documents(project)).json()["meta"]["total"] == 0
    assert client.get(feedback_path(project)).json()["meta"]["total"] == 0


def test_scan_pdf_is_attachable_without_ocr_or_extractable_text(client):
    project = create_project(client)["id"]
    doc = upload(client, project, pdf([""], scanned=True), "scan.pdf")
    row = create(client, project, doc)
    assert row["source_document"]["filename"] == "scan.pdf"
    assert not citations(client, project, feedback_id=row["id"]).json()["data"][0]["geometry"][
        "trusted"
    ]
