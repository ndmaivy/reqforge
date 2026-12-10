"""Real files and parser, isolated test DB; no paid AI or Manual data."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.db.models import (
    Feedback,
    FeedbackImportBatch,
    SourceAnchor,
    SourceDocument,
)
from app.modules.documents.service import DocumentService
from tests.api.test_document_import_preview import base, payload, preview
from tests.api.test_projects_feedback import create_project
from tests.fixtures.document_builders import pdf


def documents(project):
    return f"/api/v1/projects/{project}/documents"


def citations(client, project, **params):
    return client.get(f"/api/v1/projects/{project}/source-citations", params=params)


def import_pdf(client, project, pages=None):
    raw = pdf(pages or ["1. First feedback.\n2. Second feedback."])
    response = preview(client, project, "source.pdf", raw)
    assert response.status_code == 200, response.text
    draft = response.json()["data"]
    body = payload(draft)
    result = client.post(base(project) + "/confirm", json=body)
    assert result.status_code == 201, result.text
    return raw, draft, body, result.json()["data"]


def test_original_file_edit_snapshot_anchor_replay_and_undo(client):
    project = create_project(client)["id"]
    raw = pdf(["1. First feedback."])
    draft = preview(client, project, "source.pdf", raw).json()["data"]
    body = payload(draft)
    body["edits"][0]["content"] = "BA changed the imported feedback."
    one = client.post(base(project) + "/confirm", json=body)
    two = client.post(base(project) + "/confirm", json=body)
    assert one.status_code == two.status_code == 201
    assert one.json() == two.json()
    fid = one.json()["data"]["feedback_ids"][0]
    evidence = citations(client, project, feedback_id=fid).json()["data"]
    assert evidence[0]["quote"] == "First feedback."
    assert evidence[0]["geometry"]["trusted"]
    document = client.get(documents(project) + "/" + draft["document_id"]).json()["data"]
    assert document["status"] == "AVAILABLE"
    assert "content" not in document and "storage_key" not in document
    original = client.get(documents(project) + "/" + draft["document_id"] + "/content")
    assert original.content == raw
    assert original.headers["cache-control"] == "private, no-store"
    image = client.get(documents(project) + "/" + draft["document_id"] + "/pages/1")
    assert image.status_code == 200 and image.content.startswith(b"\x89PNG")
    with client.app.state.session_factory() as session:
        saved = deepcopy(session.scalar(select(FeedbackImportBatch)).source_snapshot)
        assert session.scalar(select(func.count()).select_from(SourceAnchor)) == 1
    batch = one.json()["data"]["import_batch_id"]
    assert (
        client.post(f"/api/v1/projects/{project}/feedback/import-batches/{batch}/undo").status_code
        == 200
    )
    assert citations(client, project, feedback_id=fid).status_code == 404
    assert client.get(documents(project) + "/" + draft["document_id"] + "/content").content == raw
    with client.app.state.session_factory() as session:
        assert session.scalar(select(FeedbackImportBatch)).source_snapshot == saved
        assert session.scalar(select(func.count()).select_from(SourceAnchor)) == 1


def test_page_local_repeated_quote_does_not_choose_first_occurrence(client):
    project = create_project(client)["id"]
    _, _, _, result = import_pdf(client, project, ["1. Same feedback.", "1. Same feedback."])
    evidence = [
        citations(client, project, feedback_id=fid).json()["data"][0]
        for fid in result["feedback_ids"]
    ]
    assert [c["page"] for c in evidence] == [1, 2]
    assert all(c["geometry"]["trusted"] for c in evidence)
    _, _, _, ambiguous = import_pdf(client, project, ["1. Same feedback.\n2. Same feedback."])
    assert all(
        not citations(client, project, feedback_id=fid).json()["data"][0]["geometry"]["trusted"]
        for fid in ambiguous["feedback_ids"]
    )


def test_cancel_expiry_quota_and_tampered_geometry(client):
    project = create_project(client)["id"]
    draft = preview(client, project).json()["data"]
    path = documents(project) + "/" + draft["document_id"]
    assert client.delete(path + "/staging").status_code == 204
    assert client.get(path).status_code == 404
    assert client.post(base(project) + "/confirm", json=payload(draft)).status_code == 404
    draft = preview(client, project, "source.pdf", pdf(["1. A feedback."])).json()["data"]
    body = payload(draft)
    body["original_rows"][0]["geometry"]["rects"] = [[0, 0, 1, 1]]
    assert client.post(base(project) + "/confirm", json=body).status_code == 422
    # Simulate expiry without modifying an immutable available document.
    with client.app.state.session_factory() as session:
        row = session.get(SourceDocument, UUID(draft["document_id"]))
        now = datetime.now(UTC) + timedelta(hours=2)
        with patch("app.modules.documents.service.datetime") as clock:
            clock.now.return_value = now
            assert (
                DocumentService(session).purge_expired(row.project_id, row.uploaded_by_id) is None
            )
        session.commit()
    assert client.get(documents(project) + "/" + draft["document_id"]).status_code == 404
    assert client.get(f"/api/v1/projects/{project}/feedback").json()["meta"]["total"] == 0


def test_cross_project_missing_files_and_legacy_remain_explicit(client):
    project, other = create_project(client)["id"], create_project(client, "Other")["id"]
    _, draft, _, result = import_pdf(client, project)
    for suffix in ("", "/content", "/pages/1"):
        assert client.get(documents(other) + "/" + draft["document_id"] + suffix).status_code == 404
    assert citations(client, other, feedback_id=result["feedback_ids"][0]).status_code == 404
    assert client.get(documents(project) + f"/{uuid4()}/content").status_code == 404
    legacy = client.post(
        f"/api/v1/projects/{project}/feedback", json={"content": "Legacy text."}
    ).json()["data"]
    assert citations(client, project, feedback_id=legacy["id"]).json()["data"] == []


def test_document_and_anchor_immutable_at_application_layer(client):
    project = create_project(client)["id"]
    import_pdf(client, project)
    with client.app.state.session_factory() as session:
        document = session.scalar(select(SourceDocument))
        document.filename = "tampered.pdf"
        with pytest.raises(ValueError, match="immutable"):
            session.flush()
        session.rollback()
        anchor = session.scalar(select(SourceAnchor))
        session.delete(anchor)
        with pytest.raises(ValueError, match="immutable"):
            session.flush()


def test_confirmation_error_rolls_back_promotion_feedback_and_anchors(client):
    project = create_project(client)["id"]
    draft = preview(client, project).json()["data"]
    with patch.object(DocumentService, "save_anchor", side_effect=RuntimeError("injected")):
        with pytest.raises(RuntimeError, match="injected"):
            client.post(base(project) + "/confirm", json=payload(draft))
    with client.app.state.session_factory() as session:
        assert session.scalar(select(SourceDocument)).status == "STAGED"
        assert session.scalar(select(func.count()).select_from(Feedback)) == 0
        assert session.scalar(select(func.count()).select_from(SourceAnchor)) == 0
        assert session.scalar(select(func.count()).select_from(FeedbackImportBatch)) == 0
    assert client.post(base(project) + "/confirm", json=payload(draft)).status_code == 201


def test_requirement_upload_binding_and_legacy_reference_is_not_verification(client):
    project = create_project(client)["id"]
    response = client.post(
        documents(project), files={"file": ("policy.pdf", pdf(["1. A policy."]))}
    )
    assert response.status_code == 201, response.text
    document = response.json()["data"]
    body = {
        "title": "Policy",
        "description": "A requirement.",
        "type": "FUNCTIONAL",
        "source_document_id": document["id"],
    }
    created = client.post(f"/api/v1/projects/{project}/requirements", json=body)
    assert created.status_code == 201, created.text
    requirement = created.json()["data"]
    assert requirement["source_reference"] == "DOC:" + document["id"]
    assert len(citations(client, project, requirement_id=requirement["id"]).json()["data"]) == 1
    assert client.delete(documents(project) + "/" + document["id"] + "/staging").status_code == 409
    other = create_project(client, "Other")["id"]
    assert client.post(f"/api/v1/projects/{other}/requirements", json=body).status_code == 404
    body.pop("source_document_id")
    body["source_reference"] = "DOC:" + document["id"]  # A forged code is not a citation.
    fake = client.post(f"/api/v1/projects/{project}/requirements", json=body).json()["data"]
    assert citations(client, project, requirement_id=fake["id"]).json()["data"] == []


def test_validation_binding_does_not_fallback_to_live_sources(client):
    from app.db.models import AnalysisRun
    from app.db.models.enums import AnalysisStatus, AnalysisType

    project = create_project(client)["id"]
    _, _, _, imported = import_pdf(client, project)
    fid = UUID(imported["feedback_ids"][0])
    requirement = client.post(
        f"/api/v1/projects/{project}/requirements",
        json={
            "title": "Validation",
            "description": "A requirement.",
            "type": "FUNCTIONAL",
        },
    ).json()["data"]
    with client.app.state.session_factory() as session:
        binding = DocumentService(session).feedback_citation(UUID(project), fid)
        run = AnalysisRun(
            project_id=UUID(project),
            analysis_type=AnalysisType.REQUIREMENT_VALIDATION,
            status=AnalysisStatus.COMPLETED,
            idempotency_key=str(uuid4()),
            input_snapshot={"requirement_id": requirement["id"], "source_citations": [binding]},
        )
        session.add(run)
        session.commit()
        run_id = str(run.id)
        feedback = session.get(Feedback, fid)
        feedback.content = "Changed live content."
        session.commit()
    saved = citations(client, project, requirement_id=requirement["id"], validation_run_id=run_id)
    assert saved.json()["data"][0]["quote"] == "First feedback."
    with client.app.state.session_factory() as session:
        run = session.get(AnalysisRun, UUID(run_id))
        run.input_snapshot = {"requirement_id": requirement["id"]}  # Explicit legacy fixture.
        session.commit()
    assert (
        citations(
            client, project, requirement_id=requirement["id"], validation_run_id=run_id
        ).json()["data"]
        == []
    )


def test_viewer_reads_available_sources_but_not_private_staging_or_uploads(client):
    project = create_project(client)["id"]
    _, draft, _, result = import_pdf(client, project)
    pending = preview(client, project).json()["data"]
    account = client.post(
        "/api/v1/auth/register",
        json={
            "email": "source-viewer@example.test",
            "full_name": "Viewer",
            "password": "test-password-123",
        },
    ).json()["data"]
    headers = {"Authorization": "Bearer " + account["access_token"]}
    assert (
        client.post(
            f"/api/v1/projects/{project}/members",
            json={
                "email": "source-viewer@example.test",
                "role": "VIEWER",
            },
        ).status_code
        == 201
    )
    assert (
        client.get(
            documents(project) + "/" + draft["document_id"] + "/content", headers=headers
        ).status_code
        == 200
    )
    assert (
        client.get(documents(project) + "/" + pending["document_id"], headers=headers).status_code
        == 404
    )
    assert (
        client.post(
            documents(project),
            headers=headers,
            files={
                "file": ("x.pdf", pdf(["1. New feedback."])),
            },
        ).status_code
        == 403
    )
    assert (
        client.delete(
            documents(project) + "/" + draft["document_id"] + "/staging", headers=headers
        ).status_code
        == 403
    )
    response = client.get(
        f"/api/v1/projects/{project}/source-citations",
        headers=headers,
        params={"feedback_id": result["feedback_ids"][0]},
    )
    assert response.status_code == 200 and len(response.json()["data"]) == 1


def test_consistency_cannot_be_satisfied_by_forged_document_code(client):
    from tests.api.test_validation_evidence import _wait_run

    project = create_project(client)["id"]
    requirement = client.post(
        f"/api/v1/projects/{project}/requirements",
        json={
            "title": "Unverified",
            "description": "A requirement.",
            "type": "FUNCTIONAL",
            "source_reference": "DOC:" + str(uuid4()),
        },
    ).json()["data"]
    run = client.post(
        f"/api/v1/projects/{project}/analysis/consistency",
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert run.status_code == 202, run.text
    completed = _wait_run(client, project, run.json()["data"]["analysis_run_id"])
    assert completed["status"] == "COMPLETED", completed
    findings = client.get(f"/api/v1/projects/{project}/consistency-findings").json()["data"]
    assert any(
        item["requirement_id"] == requirement["id"]
        and item["finding_type"] == "REQUIREMENT_WITHOUT_EVIDENCE"
        for item in findings
    )


def test_import_need_generation_validation_trace_survives_archive_and_blocked_edits(client):
    from tests.api.test_analysis_duplicates import dispatch, start, stop_worker

    stop_worker(client)
    project = create_project(client)["id"]
    _, _, _, imported = import_pdf(
        client, project, ["1. Users need a preview of medication reminders."]
    )
    feedback_id = imported["feedback_ids"][0]
    analysis = start(client, project, "feedback", feedback_id).json()["data"]["analysis_run_id"]
    dispatch(client, analysis)
    need = client.get(f"/api/v1/projects/{project}/needs").json()["data"][0]
    need_sources = citations(client, project, need_id=need["id"]).json()["data"]
    assert need_sources[0]["feedback_id"] == feedback_id
    assert client.post(f"/api/v1/projects/{project}/needs/{need['id']}/confirm").status_code == 200
    generation = start(client, project, "generation", need["id"]).json()["data"]["analysis_run_id"]
    dispatch(client, generation)
    requirement = client.get(f"/api/v1/projects/{project}/requirements").json()["data"][0]
    requirement_id = requirement["id"]
    assert citations(client, project, requirement_id=requirement_id).json()["data"] == need_sources
    validation = client.post(
        f"/api/v1/projects/{project}/analysis/requirements/{requirement_id}/validate",
        headers={"Idempotency-Key": str(uuid4())},
    ).json()["data"]["analysis_run_id"]
    dispatch(client, validation)
    run_path = f"/api/v1/projects/{project}/analysis-runs/{validation}"
    before = client.get(run_path).json()["data"]
    assert before["status"] == "COMPLETED", before
    captured = citations(
        client, project, requirement_id=requirement_id, validation_run_id=validation
    ).json()["data"]
    assert captured == need_sources
    assert (
        client.patch(
            f"/api/v1/projects/{project}/feedback/{feedback_id}",
            json={"content": "Edited live feedback after validation."},
        ).status_code
        == 409  # Existing Analyze-once lifecycle: analyzed Feedback is not editable.
    )
    assert (
        client.post(f"/api/v1/projects/{project}/feedback/{feedback_id}/archive").status_code == 200
    )
    assert (
        citations(
            client, project, requirement_id=requirement_id, validation_run_id=validation
        ).json()["data"]
        == captured
    )
    assert client.get(run_path).json()["data"] == before
    detail = client.get(f"/api/v1/projects/{project}/requirements/{requirement_id}").json()["data"]
    assert not detail["validation_outdated"]
    assert (
        client.post(
            f"/api/v1/projects/{project}/requirements/{requirement_id}/approve",
            json={"acknowledge_open_high_issues": True, "review_note": "TEST review"},
            headers={"If-Match": detail["content_etag"]},
        ).status_code
        == 200
    )
    history = client.get(
        f"/api/v1/projects/{project}/requirements/{requirement_id}/review-decisions"
    ).json()["data"]
    assert history[0]["validation_analysis_run_id"] == validation


def test_legacy_import_retains_old_snapshot_without_inventing_uploaded_bytes(client):
    project = UUID(create_project(client)["id"])
    actor = UUID(client.get("/api/v1/auth/me").json()["data"]["id"])
    feedback_id, batch_id = uuid4(), uuid4()
    original = {
        "format": "PDF",
        "rows": [
            {
                "feedback_id": str(feedback_id),
                "location": {"format": "PDF", "page": 2},
                "extracted_content": "Historical quote.",
                "imported_content": "Historical quote.",
                "was_edited": False,
            }
        ],
    }
    with client.app.state.session_factory() as session:
        session.add(
            FeedbackImportBatch(
                id=batch_id,
                project_id=project,
                filename="old-source.pdf",
                imported_by_id=actor,
                imported_count=1,
                feedback_ids=[str(feedback_id)],
                source_snapshot=deepcopy(original),
                created_at=datetime.now(UTC),
            )
        )
        session.flush()
        session.add(
            Feedback(
                id=feedback_id,
                project_id=project,
                import_batch_id=batch_id,
                content="Historical quote.",
            )
        )
        session.commit()
    detail = client.get(f"/api/v1/projects/{project}/feedback/{feedback_id}")
    assert detail.status_code == 200
    assert detail.json()["data"]["origin"]["import_batch"]["filename"] == "old-source.pdf"
    assert citations(client, project, feedback_id=feedback_id).json()["data"] == []
    with client.app.state.session_factory() as session:
        assert session.get(FeedbackImportBatch, batch_id).source_snapshot == original
        assert session.scalar(select(func.count()).select_from(SourceDocument)) == 0


@pytest.mark.parametrize("transport", ["json_numbers", "node_json_stringify"])
def test_vietnamese_pdf_confirm_survives_browser_json_roundtrip(client, transport):
    """A browser changes JSON 595.0 to 595 without changing page geometry."""
    import json
    import shutil
    import subprocess
    from pathlib import Path

    project = create_project(client)["id"]
    sample = (
        Path(__file__).parents[3] / "docs/manual_e2e_samples/source_documents_phase1/01_text_vi.pdf"
    )
    raw = sample.read_bytes()
    response = preview(client, project, sample.name, raw)
    assert response.status_code == 200, response.text
    draft = response.json()["data"]
    assert len(draft["rows"]) == 3
    body = payload(draft)
    body["edits"] = [
        {"row_id": "1", "content": "BA edited the first feedback."},
        {"row_id": "3", "content": draft["rows"][2]["fields"]["content"]},
    ]
    if transport == "node_json_stringify":
        if not shutil.which("node"):
            pytest.skip("Node is optional in backend CI; json_numbers case always runs")
        serialized = subprocess.run(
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
        sent = json.loads(serialized)
    else:

        def numeric_value(number):
            value = float(number)
            return int(value) if value.is_integer() else value

        sent = json.loads(json.dumps(body, ensure_ascii=False), parse_float=numeric_value)
    assert type(sent["original_rows"][0]["geometry"]["width"]) is int
    confirmed = client.post(base(project) + "/confirm", json=sent)
    assert confirmed.status_code == 201, confirmed.text
    result = confirmed.json()["data"]
    assert result["imported_count"] == 2
    replay = client.post(base(project) + "/confirm", json=sent)
    assert replay.status_code == 201 and replay.json() == confirmed.json()
    source = citations(client, project, feedback_id=result["feedback_ids"][0]).json()["data"][0]
    assert source["quote"] == "Tôi muốn đăng nhập bằng tài khoản Google."
    assert source["geometry"]["trusted"]
    assert client.get(documents(project) + "/" + draft["document_id"] + "/content").content == raw


@pytest.mark.parametrize("kind", ["coordinate", "dimension", "nan"])
def test_canonical_preview_digest_still_blocks_geometry_tampering(client, kind):
    import json

    project = create_project(client)["id"]
    draft = preview(client, project, "x.pdf", pdf(["1. A feedback."])).json()["data"]
    body = payload(draft)
    geometry = body["original_rows"][0]["geometry"]
    if kind == "coordinate":
        geometry["rects"][0][0] += 0.01
    elif kind == "dimension":
        geometry["width"] += 1
    else:
        geometry["width"] = float("nan")
    response = client.post(
        base(project) + "/confirm",
        content=json.dumps(body),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "IMPORT_PREVIEW_INVALID"
    with client.app.state.session_factory() as session:
        assert session.get(SourceDocument, UUID(draft["document_id"])).status == "STAGED"
        assert session.scalar(select(func.count()).select_from(Feedback)) == 0
        assert session.scalar(select(func.count()).select_from(FeedbackImportBatch)) == 0
        assert session.scalar(select(func.count()).select_from(SourceAnchor)) == 0


def test_old_raw_digest_preview_and_saved_confirmation_remain_compatible(client):
    import jwt

    from app.modules.feedback.import_preview import digest

    project = create_project(client)["id"]
    draft = preview(client, project, "old.pdf", pdf(["1. Legacy preview."])).json()["data"]
    settings = client.app.state.settings
    claims = jwt.decode(
        draft["preview_token"],
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        options={"verify_aud": False},
    )
    claims.pop("rows_digest_version")
    claims["rows_digest"] = digest(draft["rows"])
    draft["preview_token"] = jwt.encode(
        claims, settings.jwt_secret_key, algorithm=settings.jwt_algorithm
    )
    body = payload(draft)
    confirmed = client.post(base(project) + "/confirm", json=body)
    assert confirmed.status_code == 201, confirmed.text
    with client.app.state.session_factory() as session:
        saved = deepcopy(session.scalar(select(FeedbackImportBatch)).source_snapshot)
    replay = client.post(base(project) + "/confirm", json=body)
    assert replay.status_code == 201 and replay.json() == confirmed.json()
    with client.app.state.session_factory() as session:
        assert session.scalar(select(FeedbackImportBatch)).source_snapshot == saved
