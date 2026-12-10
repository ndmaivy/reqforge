"""Wire-level browser JSON, selection and stale-token regression; disposable DB only."""

import json
import shutil
import subprocess
from copy import deepcopy
from pathlib import Path
from uuid import UUID

import jwt
import pytest
from sqlalchemy import func, select

from app.db.models import Feedback, FeedbackImportBatch, SourceAnchor, SourceDocument
from app.modules.feedback.import_preview import ROWS_DIGEST_VERSION, digest, preview_rows_digest
from tests.api.test_document_import_preview import base, payload, preview
from tests.api.test_projects_feedback import create_project

SAMPLE = (
    Path(__file__).parents[3] / "docs/manual_e2e_samples/source_documents_phase1/01_text_vi.pdf"
)


def browser_wire(body):
    if not shutil.which("node"):
        pytest.skip("Actual JavaScript serialization requires Node")
    return subprocess.run(
        [
            "node",
            "-e",
            'let s="";process.stdin.on("data",x=>s+=x);'
            'process.stdin.on("end",()=>process.stdout.write(JSON.stringify(JSON.parse(s))))',
        ],
        input=json.dumps(body, ensure_ascii=False),
        text=True,
        capture_output=True,
        check=True,
    ).stdout


def claims_for(client, draft):
    settings = client.app.state.settings
    return jwt.decode(
        draft["preview_token"],
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        audience="reqforge-feedback-import-preview",
    )


def replace_claims(client, body, claims):
    settings = client.app.state.settings
    body["preview_token"] = jwt.encode(
        claims,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def draft_for(client, project):
    response = preview(client, project, SAMPLE.name, SAMPLE.read_bytes())
    assert response.status_code == 200, response.text
    draft = response.json()["data"]
    assert len(draft["rows"]) == 3
    return draft


def selected_body(draft, row_ids, edit_first):
    body = payload(draft)
    body["edits"] = [
        {
            "row_id": row["id"],
            "content": "BA sửa Feedback #1: đăng nhập bằng Google."
            if edit_first and row["id"] == "1"
            else row["fields"]["content"],
        }
        for row in draft["rows"]
        if row["id"] in row_ids
    ]
    return body


def send_wire(client, project, body):
    return client.post(
        base(project) + "/confirm",
        content=browser_wire(body).encode(),
        headers={"Content-Type": "application/json"},
    )


def assert_no_import(client, draft):
    with client.app.state.session_factory() as session:
        assert session.get(SourceDocument, UUID(draft["document_id"])).status == "STAGED"
        for model in (Feedback, FeedbackImportBatch, SourceAnchor):
            assert session.scalar(select(func.count()).select_from(model)) == 0


@pytest.mark.parametrize(
    ("row_ids", "edit_first"),
    [
        (("1", "2", "3"), False),
        (("1", "2", "3"), True),
        (("1", "3"), True),
        (("1",), True),
        (("3",), False),
    ],
)
def test_actual_js_wire_preserves_originals_and_confirms_only_selected(client, row_ids, edit_first):
    project = create_project(client)["id"]
    draft = draft_for(client, project)
    original = deepcopy(draft["rows"])
    body = selected_body(draft, row_ids, edit_first)
    sent = json.loads(browser_wire(body))
    claims = claims_for(client, draft)
    assert claims["rows_digest_version"] == ROWS_DIGEST_VERSION
    assert len(sent["original_rows"]) == 3
    assert sent["original_rows"] == original  # Numeric values are equal, spelling differs.
    assert digest(sent["original_rows"]) != digest(original)
    assert claims["rows_digest"] == preview_rows_digest(sent["original_rows"])
    assert draft["rows"] == original
    confirmed = send_wire(client, project, body)
    assert confirmed.status_code == 201, confirmed.text
    result = confirmed.json()["data"]
    assert result["imported_count"] == len(row_ids)
    replay = send_wire(client, project, body)
    assert replay.status_code == 201 and replay.json() == confirmed.json()
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Feedback)) == len(row_ids)
        assert session.scalar(select(func.count()).select_from(FeedbackImportBatch)) == 1
        assert session.scalar(select(func.count()).select_from(SourceAnchor)) == len(row_ids)
        batch = session.get(FeedbackImportBatch, UUID(result["import_batch_id"]))
        assert batch.source_snapshot["extracted_row_count"] == 3
        assert len(batch.source_snapshot["rows"]) == len(row_ids)
        for edit, saved in zip(body["edits"], batch.source_snapshot["rows"], strict=True):
            original_row = original[int(edit["row_id"]) - 1]
            assert saved["extracted_content"] == original_row["fields"]["content"]
            assert saved["imported_content"] == edit["content"]
            assert saved["was_edited"] == (edit["content"] != original_row["fields"]["content"])
            anchor = session.scalar(
                select(SourceAnchor).where(
                    SourceAnchor.feedback_id == UUID(saved["feedback_id"]),
                )
            )
            assert anchor.quote == original_row["fields"]["content"]
            assert anchor.page == original_row["location"]["page"]
            assert anchor.geometry["trusted"]
            assert anchor.geometry["rects"] == original_row["geometry"]["rects"]
        assert (
            session.get(SourceDocument, UUID(draft["document_id"])).content == SAMPLE.read_bytes()
        )


def test_legacy_browser_preview_fails_digest_then_fresh_v2_edit_subset_succeeds(client):
    project = create_project(client)["id"]
    draft = draft_for(client, project)
    body = selected_body(draft, ("1", "3"), True)
    claims = claims_for(client, draft)
    claims.pop("rows_digest_version")
    claims["rows_digest"] = digest(draft["rows"])
    replace_claims(client, body, claims)
    rejected = send_wire(client, project, body)
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "IMPORT_PREVIEW_INVALID"
    assert rejected.json()["error"]["message"] == "Original preview rows were modified"
    assert_no_import(client, draft)
    fresh = draft_for(client, project)
    assert claims_for(client, fresh)["rows_digest_version"] == ROWS_DIGEST_VERSION
    confirmed = send_wire(client, project, selected_body(fresh, ("1", "3"), True))
    assert confirmed.status_code == 201, confirmed.text
    assert confirmed.json()["data"]["imported_count"] == 2


@pytest.mark.parametrize(
    ("kind", "message"),
    [
        ("original_content", "Original preview rows were modified"),
        ("selection_in_originals", "Original preview rows were modified"),
        ("geometry", "Original preview rows were modified"),
        ("unknown_version", "Unsupported preview digest version; extract again"),
        ("unknown_row", "Duplicate or unknown preview row"),
        ("empty_edit", "Invalid feedback fields; correct or remove this row"),
    ],
)
def test_confirm_rejection_stage_is_distinguishable_and_atomic(client, kind, message):
    project = create_project(client)["id"]
    draft = draft_for(client, project)
    body = selected_body(draft, ("1", "3"), True)
    if kind == "original_content":
        body["original_rows"][0]["fields"]["content"] += " modified"
    elif kind == "selection_in_originals":
        body["original_rows"][1]["selected"] = False
    elif kind == "geometry":
        body["original_rows"][0]["geometry"]["width"] += 1
    elif kind == "unknown_version":
        claims = claims_for(client, draft)
        claims["rows_digest_version"] = "unknown_version"
        replace_claims(client, body, claims)
    elif kind == "unknown_row":
        body["edits"][0]["row_id"] = "4"
    elif kind == "empty_edit":
        body["edits"][0]["content"] = "   "
    rejected = send_wire(client, project, body)
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "IMPORT_PREVIEW_INVALID"
    assert rejected.json()["error"]["message"] == message
    assert_no_import(client, draft)
