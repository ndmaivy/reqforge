from datetime import UTC, datetime
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest

from app.db.models import Feedback
from tests.api.test_feedback_import_undo import batch_path, import_rows
from tests.api.test_projects_feedback import create_project


def stamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def imported(client, project, filename, when, count=2):
    with patch("app.modules.feedback.import_preview.datetime") as clock:
        # Preview expiry uses real time; only the confirmation/import timestamp is fixed.
        clock.now.side_effect = [datetime.now(UTC), stamp(when)]
        return import_rows(client, project, filename, count)


@pytest.fixture
def dataset(client):
    project = create_project(client)["id"]
    a = imported(client, project, "survey_A.csv", "2026-11-16T17:00:00Z")
    b = imported(client, project, "survey_B.csv", "2026-11-17T17:00:00Z")
    manual = client.post(
        f"/api/v1/projects/{project}/feedback", json={"content": "Manual", "source": "SURVEY"}
    ).json()["data"]["id"]
    with client.app.state.session_factory() as session:
        session.get(Feedback, UUID(manual)).created_at = stamp("2026-11-17T16:59:59.999999Z")
        public = Feedback(
            project_id=UUID(project),
            content="Public",
            public_submission_key="saved-public-marker",
            created_at=stamp("2026-11-16T16:59:59Z"),
        )
        legacy = Feedback(
            project_id=UUID(project),
            content="Legacy",
            source="Manual Record",
            created_at=stamp("2026-11-17T17:00:00Z"),
        )
        session.add_all([public, legacy])
        for identifier in a["feedback_ids"] + b["feedback_ids"]:
            item = session.get(Feedback, UUID(identifier))
            item.created_at = stamp("2000-01-01T00:00:00Z")
            item.updated_at = stamp("2030-01-01T00:00:00Z")
            item.feedback_date = stamp("1999-01-01T00:00:00Z")
        session.commit()
        return project, a, b, manual, str(public.id), str(legacy.id)


def listing(client, project, **filters):
    response = client.get(f"/api/v1/projects/{project}/feedback", params=filters)
    assert response.status_code == 200, response.text
    return response.json()


def ids(result):
    return {row["id"] for row in result["data"]}


def test_vietnam_day_is_inclusive_at_start_exclusive_at_next_midnight(dataset, client):
    project, a, b, manual, public, legacy = dataset
    day = listing(
        client,
        project,
        recorded_from="2026-11-17T00:00:00+07:00",
        recorded_before="2026-11-18T00:00:00+07:00",
    )
    assert ids(day) == set(a["feedback_ids"]) | {manual}
    assert day["meta"]["total"] == 3
    for row in day["data"]:
        expected = (
            "2026-11-16T17:00:00"
            if row["id"] in a["feedback_ids"]
            else "2026-11-17T16:59:59.999999"
        )
        assert row["recorded_at"].startswith(expected)
    combined = listing(
        client,
        project,
        recorded_from="2026-11-17T00:00:00+07:00",
        recorded_before="2026-11-19T00:00:00+07:00",
    )
    assert ids(combined) == set(a["feedback_ids"] + b["feedback_ids"]) | {manual, legacy}
    assert public not in ids(combined)
    # Legacy API contract remains collection/feedback_date, not ingestion.
    assert set(a["feedback_ids"] + b["feedback_ids"]) <= ids(
        listing(client, project, date_from="1999-01-01T00:00:00Z", date_to="1999-01-02T00:00:00Z")
    )


def test_batch_filter_and_combined_dates_are_applied_before_pagination(dataset, client):
    project, a, b, *_ = dataset
    params = dict(
        import_batch_id=b["import_batch_id"],
        recorded_from="2026-11-18T00:00:00+07:00",
        recorded_before="2026-11-19T00:00:00+07:00",
        page_size=1,
    )
    full = listing(client, project, **{**params, "page_size": 100})
    assert ids(full) == set(b["feedback_ids"])
    assert ids(listing(client, project, search=b["feedback_ids"][0])) == {b["feedback_ids"][0]}
    pages = [listing(client, project, **params, page=page) for page in (1, 2, 3)]
    assert all(page["meta"]["total"] == 2 for page in pages)
    assert [row["id"] for page in pages for row in page["data"]] == [
        row["id"] for row in full["data"]
    ]
    assert pages[2]["data"] == []
    assert (
        listing(
            client,
            project,
            import_batch_id=a["import_batch_id"],
            recorded_from="2026-11-17T17:00:00Z",
        )["meta"]["total"]
        == 0
    )


@pytest.mark.parametrize("kind", ["FILE_IMPORT", "MANUAL", "PUBLIC_FORM", "UNKNOWN"])
def test_origin_filters_match_imp03_attribution_including_legacy(dataset, client, kind):
    project, a, _, manual, _, _ = dataset
    with client.app.state.session_factory() as session:
        owner = session.get(Feedback, UUID(manual)).submitted_by_id
        session.add_all(
            [
                Feedback(
                    project_id=UUID(project),
                    content="Blank marker",
                    public_submission_key="\t\u00a0",
                ),
                Feedback(
                    project_id=UUID(project),
                    content="Unlisted in original batch",
                    import_batch_id=UUID(a["import_batch_id"]),
                    submitted_by_id=owner,
                ),
            ]
        )
        session.commit()
    all_rows = listing(client, project)["data"]
    expected = set()
    for row in all_rows:
        origin = client.get(f"/api/v1/projects/{project}/feedback/{row['id']}").json()["data"][
            "origin"
        ]["kind"]
        if origin == kind:
            expected.add(row["id"])
    assert ids(listing(client, project, origin_kind=kind)) == expected


@pytest.mark.parametrize(
    "params",
    [
        {"recorded_from": "2026-11-17T00:00:00"},
        {"recorded_from": "invalid"},
        {"recorded_from": "2026-11-17T00:00:00Z", "recorded_before": "2026-11-17T00:00:00Z"},
        {"recorded_from": "2026-11-18T00:00:00Z", "recorded_before": "2026-11-17T00:00:00Z"},
        {"origin_kind": "FAKE"},
        {"import_batch_id": "not-a-uuid"},
        {"channel": "FAKE"},
        {"tab": "FAKE"},
    ],
)
def test_invalid_filter_contract_is_422(client, params):
    project = create_project(client)["id"]
    assert client.get(f"/api/v1/projects/{project}/feedback", params=params).status_code == 422


def test_project_and_batch_scope_and_incompatible_origin_filters(dataset, client):
    project, a, *_ = dataset
    other = create_project(client)["id"]
    foreign = imported(client, other, "foreign.csv", "2026-11-17T00:00:00Z")
    assert ids(listing(client, project)).isdisjoint(foreign["feedback_ids"])
    path = f"/api/v1/projects/{project}/feedback"
    assert (
        client.get(path, params={"import_batch_id": foreign["import_batch_id"]}).status_code == 404
    )
    assert client.get(path, params={"import_batch_id": str(uuid4())}).status_code == 404
    bad = client.get(
        path, params={"import_batch_id": a["import_batch_id"], "origin_kind": "MANUAL"}
    )
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "INVALID_FEEDBACK_FILTER"


def test_history_dates_filename_literal_status_and_undo_counts(dataset, client):
    project, a, b, *_ = dataset
    wildcard = imported(client, project, "literal_%_.csv", "2026-11-17T01:00:00Z", 1)
    path = f"/api/v1/projects/{project}/feedback/import-batches"
    response = client.get(
        path,
        params={
            "recorded_from": "2026-11-17T00:00:00+07:00",
            "recorded_before": "2026-11-18T00:00:00+07:00",
            "page_size": 1,
        },
    ).json()
    assert (
        response["meta"]["total"] == 2 and response["data"][0]["id"] == wildcard["import_batch_id"]
    )
    literal = client.get(path, params={"filename": "%_"}).json()
    assert [row["id"] for row in literal["data"]] == [wildcard["import_batch_id"]]
    assert client.get(path, params={"filename": "SURVEY_A"}).json()["meta"]["total"] == 1
    assert client.post(batch_path(project, b["import_batch_id"]) + "/undo").status_code == 200
    assert listing(client, project, import_batch_id=b["import_batch_id"])["meta"]["total"] == 0
    undone = client.get(path, params={"status": "UNDONE"}).json()
    assert undone["meta"]["total"] == 1 and undone["data"][0]["id"] == b["import_batch_id"]
    assert client.get(path, params={"status": "ACTIVE"}).json()["meta"]["total"] == 2
    assert ids(listing(client, project, import_batch_id=a["import_batch_id"])) == set(
        a["feedback_ids"]
    )
    for invalid in (
        {"status": "BAD"},
        {"filename": "x" * 256},
        {"recorded_from": "2026-11-18T00:00:00Z", "recorded_before": "2026-11-17T00:00:00Z"},
    ):
        assert client.get(path, params=invalid).status_code == 422


def test_active_server_sort_channel_and_category_filter_legacy_values(client):
    project = create_project(client)["id"]
    root = f"/api/v1/projects/{project}/feedback"
    first = client.post(root, json={"content": "CSV-like channel", "source": "SURVEY"}).json()[
        "data"
    ]
    second = client.post(root, json={"content": "Other source", "source": "Custom tool"}).json()[
        "data"
    ]
    with client.app.state.session_factory() as session:
        row = session.get(Feedback, UUID(first["id"]))
        from app.db.models.enums import FeedbackStatus

        row.status = FeedbackStatus.ANALYZED
        session.commit()
    active = listing(client, project, tab="ACTIVE")
    assert [row["id"] for row in active["data"]] == [second["id"], first["id"]]
    assert ids(listing(client, project, channel="SURVEY")) == {first["id"]}
    assert ids(listing(client, project, channel="OTHER")) == {second["id"]}
    assert listing(client, project, category="UNCLASSIFIED")["meta"]["total"] == 2
    assert client.post(root + "/" + second["id"] + "/archive").status_code == 200
    assert ids(listing(client, project, tab="ARCHIVED")) == {second["id"]}
    assert ids(listing(client, project, tab="ACTIVE")) == {first["id"]}


@pytest.mark.parametrize(
    "start,before",
    [
        ("2026-03-08T00:00:00-05:00", "2026-03-09T00:00:00-04:00"),
        ("2026-11-01T00:00:00-04:00", "2026-11-02T00:00:00-05:00"),
    ],
)
def test_dst_day_offset_boundaries_include_exactly_the_selected_civil_day(client, start, before):
    from datetime import UTC, timedelta

    project = create_project(client)["id"]
    with client.app.state.session_factory() as session:
        rows = [
            Feedback(project_id=UUID(project), content=f"DST row {index}", created_at=value)
            for index, value in enumerate(
                [
                    stamp(start).astimezone(UTC),
                    stamp(before).astimezone(UTC) - timedelta(microseconds=1),
                    stamp(before).astimezone(UTC),
                ]
            )
        ]
        session.add_all(rows)
        session.commit()
        expected = {str(rows[0].id), str(rows[1].id)}
    result = listing(client, project, recorded_from=start, recorded_before=before)
    assert ids(result) == expected and result["meta"]["total"] == 2
    assert result["filter_version"] == "ingestion_v1"
