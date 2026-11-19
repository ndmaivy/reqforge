"""FILE-01/02/03: actual parser + stateless preview + atomic, scoped confirmation."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import UUID

import jwt
import pytest
from sqlalchemy import func, select

from app.db.models import Feedback, FeedbackImportBatch
from app.modules.feedback.import_preview import ImportConfirmation, ImportPreviewService
from tests.api.test_projects_feedback import create_project
from tests.fixtures.document_builders import docx, paragraph, pdf


def base(project):
    return f"/api/v1/projects/{project}/feedback/import"


def preview(
    client,
    project,
    filename="file.csv",
    data=b"content,context\nFirst feedback.,One\nSecond feedback.,Two\n",
    **kwargs,
):
    return client.post(base(project) + "/preview", files={"file": (filename, data)}, **kwargs)


def payload(draft):
    return {
        "preview_token": draft["preview_token"],
        "original_rows": deepcopy(draft["rows"]),
        "edits": [
            {"row_id": row["id"], "content": row["fields"]["content"]}
            for row in draft["rows"]
            if row["selected"]
        ],
    }


def counts(client):
    with client.app.state.session_factory() as session:
        return tuple(
            session.scalar(select(func.count()).select_from(model))
            for model in (Feedback, FeedbackImportBatch)
        )


def test_preview_cancel_and_legacy_upload_path_never_save(client):
    project = create_project(client)["id"]
    before = counts(client)
    draft = preview(client, project)
    assert draft.status_code == 200 and counts(client) == before == (0, 0)
    legacy = client.post(base(project), files={"file": ("x.csv", b"content\nHello world.\n")})
    assert legacy.status_code == 200 and "preview_token" in legacy.json()["data"]
    assert counts(client) == (0, 0)  # Cancelling/discarding a draft requires no cleanup endpoint.


@pytest.mark.parametrize("fmt", ["csv", "xlsx", "docx", "pdf"])
def test_all_formats_preview_edit_drop_confirm_origin_and_undo(client, fmt):
    project = create_project(client)["id"]
    if fmt == "docx":
        content = docx(
            paragraph("Title", '<w:pStyle w:val="Title"/>')
            + paragraph("First feedback.")
            + paragraph("Second feedback.")
        )
    elif fmt == "pdf":
        content = pdf(["1. First feedback.\n2. Second feedback."])
    elif fmt == "xlsx":
        import io

        from openpyxl import Workbook

        book = Workbook()
        book.active.append(["content"])
        book.active.append(["First feedback."])
        book.active.append(["Second feedback."])
        stream = io.BytesIO()
        book.save(stream)
        book.close()
        content = stream.getvalue()
    else:
        content = b"content\nFirst feedback.\nSecond feedback.\n"
    response = preview(client, project, "original." + fmt, content)
    assert response.status_code == 200, response.text
    draft = response.json()["data"]
    assert counts(client) == (0, 0)
    body = payload(draft)
    body["edits"] = [{"row_id": draft["rows"][1]["id"], "content": "  BA edited feedback.  "}]
    confirmed = client.post(base(project) + "/confirm", json=body)
    assert confirmed.status_code == 201, confirmed.text
    result = confirmed.json()["data"]
    assert result["imported_count"] == 1 and counts(client) == (1, 1)
    detail = client.get(f"/api/v1/projects/{project}/feedback/{result['feedback_ids'][0]}").json()[
        "data"
    ]
    assert detail["content"] == "BA edited feedback."
    assert detail["origin"]["location"]["format"] == fmt.upper()
    assert detail["origin"]["extracted_content"] == "Second feedback."
    assert detail["origin"]["was_edited"] is True
    if fmt == "pdf":
        assert detail["origin"]["location"]["page"] == 1
    assert (
        client.post(
            f"/api/v1/projects/{project}/feedback/import-batches/{result['import_batch_id']}/undo"
        ).status_code
        == 200
    )
    assert counts(client) == (0, 1)
    assert client.post(base(project) + "/confirm", json=body).status_code == 409
    assert counts(client) == (0, 1)  # Replay never resurrects undone Feedback.


def test_confirm_same_preview_is_idempotent_and_different_edits_conflict(client):
    project = create_project(client)["id"]
    body = payload(preview(client, project).json()["data"])
    one = client.post(base(project) + "/confirm", json=body)
    two = client.post(base(project) + "/confirm", json=body)
    assert one.status_code == two.status_code == 201 and one.json() == two.json()
    assert counts(client) == (2, 1)
    body["edits"][0]["content"] = "Different edited text."
    assert client.post(base(project) + "/confirm", json=body).status_code == 409
    assert counts(client) == (2, 1)


@pytest.mark.parametrize(
    "alter",
    ["token", "original", "location", "duplicate", "foreign_row", "blank", "too_long", "empty"],
)
def test_untrusted_confirmation_cannot_forge_provenance_or_invalid_feedback(client, alter):
    project = create_project(client)["id"]
    body = payload(preview(client, project).json()["data"])
    if alter == "token":
        body["preview_token"] = "invalid"
    elif alter == "original":
        body["original_rows"][0]["fields"]["content"] = "Forged original"
    elif alter == "location":
        body["original_rows"][0]["location"]["row"] = 999
    elif alter == "duplicate":
        body["edits"].append(body["edits"][0])
    elif alter == "foreign_row":
        body["edits"][0]["row_id"] = "999"
    elif alter == "blank":
        body["edits"][0]["content"] = "  \t\n"
    elif alter == "too_long":
        body["edits"][0]["content"] = "a" * 20001
    else:
        body["edits"] = []
    assert client.post(base(project) + "/confirm", json=body).status_code == 422
    assert counts(client) == (0, 0)


def test_token_expiry_and_project_user_bindings_are_enforced(client):
    project = create_project(client)["id"]
    body = payload(preview(client, project).json()["data"])
    settings = client.app.state.settings
    claims = jwt.decode(
        body["preview_token"],
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        options={"verify_aud": False},
    )
    claims["exp"] = datetime.now(UTC) - timedelta(seconds=1)
    expired = {
        **body,
        "preview_token": jwt.encode(
            claims, settings.jwt_secret_key, algorithm=settings.jwt_algorithm
        ),
    }
    assert client.post(base(project) + "/confirm", json=expired).status_code == 410
    other = create_project(client)["id"]
    assert client.post(base(other) + "/confirm", json=body).status_code == 422
    account = client.post(
        "/api/v1/auth/register",
        json={
            "email": "file-editor@example.test",
            "full_name": "Editor",
            "password": "test-password-123",
        },
    ).json()["data"]
    headers = {"Authorization": "Bearer " + account["access_token"]}
    assert (
        client.post(
            f"/api/v1/projects/{project}/members",
            json={"email": "file-editor@example.test", "role": "EDITOR"},
        ).status_code
        == 201
    )
    assert client.post(base(project) + "/confirm", json=body, headers=headers).status_code == 422
    assert (
        client.post(
            f"/api/v1/projects/{project}/members",
            json={"email": "viewer-file@example.test", "role": "VIEWER"},
        ).status_code
        == 404
    )
    # Downgrade using the real member API below; confirm rechecks current permissions.
    members = client.get(f"/api/v1/projects/{project}/members").json()["data"]
    member = next(m for m in members if m["email"] == "file-editor@example.test")
    assert (
        client.patch(
            f"/api/v1/projects/{project}/members/{member['id']}", json={"role": "VIEWER"}
        ).status_code
        == 200
    )
    assert preview(client, project, headers=headers).status_code == 403
    assert client.post(base(project) + "/confirm", json=body, headers=headers).status_code == 403
    assert counts(client) == (0, 0)


def test_confirm_commit_failure_rolls_back_batch_feedback_and_preview_can_retry(client):
    project = create_project(client)["id"]
    body = ImportConfirmation.model_validate(payload(preview(client, project).json()["data"]))
    actor = UUID(client.get("/api/v1/auth/me").json()["data"]["id"])
    with client.app.state.session_factory() as session:

        def fail():
            session.flush()
            raise RuntimeError("Injected failure after pending artifact inserts")

        with patch.object(session, "commit", side_effect=fail), pytest.raises(RuntimeError):
            ImportPreviewService(session, client.app.state.settings).confirm(
                UUID(project), actor, body
            )
    assert counts(client) == (0, 0)
    assert (
        client.post(base(project) + "/confirm", json=body.model_dump(mode="json")).status_code
        == 201
    )


def test_size_row_text_and_pdf_limits_apply_before_database_writes(client):
    project = create_project(client)["id"]
    settings = client.app.state.settings
    settings.max_import_bytes = 100
    assert preview(client, project, data=b"x" * 101).status_code == 422
    settings.max_import_bytes = 5242880
    settings.import_max_rows = 1
    assert preview(client, project).status_code == 422
    settings.import_max_rows = 500
    settings.import_pdf_max_pages = 1
    assert (
        preview(client, project, "x.pdf", pdf(["Feedback one.", "Feedback two."])).status_code
        == 422
    )
    assert counts(client) == (0, 0)


def test_import_json_and_multipart_bodies_are_bounded_before_parsing(client):
    project = create_project(client)["id"]
    # Chunked/no Content-Length must not evade the JSON cap.
    chunks = (b"x" * 1048576 for _ in range(5))
    result = client.post(
        base(project) + "/confirm", content=chunks, headers={"Content-Type": "application/json"}
    )
    assert result.status_code == 413
    result = preview(client, project, data=b"x" * (6 * 1024 * 1024))
    assert result.status_code == 413
    assert counts(client) == (0, 0)


def test_editor_can_preview_and_confirm_with_own_token(client):
    project = create_project(client)["id"]
    account = client.post(
        "/api/v1/auth/register",
        json={
            "email": "editor-own-preview@example.test",
            "full_name": "File Editor",
            "password": "test-password-123",
        },
    ).json()["data"]
    assert (
        client.post(
            f"/api/v1/projects/{project}/members",
            json={"email": "editor-own-preview@example.test", "role": "EDITOR"},
        ).status_code
        == 201
    )
    headers = {"Authorization": "Bearer " + account["access_token"]}
    result = preview(client, project, headers=headers)
    assert result.status_code == 200
    confirmed = client.post(
        base(project) + "/confirm", json=payload(result.json()["data"]), headers=headers
    )
    assert confirmed.status_code == 201
    with client.app.state.session_factory() as session:
        assert session.scalar(select(FeedbackImportBatch.imported_by_id)) == UUID(
            account["user"]["id"]
        )


def test_preview_token_is_not_an_authentication_token(client):
    project = create_project(client)["id"]
    token = preview(client, project).json()["data"]["preview_token"]
    response = client.get(
        f"/api/v1/projects/{project}/feedback",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 401
    assert counts(client) == (0, 0)
