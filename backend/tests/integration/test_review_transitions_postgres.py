"""Two-reviewer transitions on real, guarded disposable PostgreSQL sessions."""

import os
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from queue import Queue
from threading import Event
from unittest.mock import patch
from uuid import UUID

import pytest
from sqlalchemy import select, text

from app.core.exceptions import InvalidStateTransition
from app.db.models import Requirement, User, UserNeed
from app.modules.needs.schemas import UserNeedUpdate
from app.modules.needs.service import UserNeedService
from app.modules.requirements.schemas import RequirementApprovalRequest, RequirementUpdate
from app.modules.requirements.service import RequirementService
from tests.api.test_analysis_duplicates import dispatch, run_data, setup_input, start
from tests.api.test_review_decision_history import _candidate_need, _project
from tests.integration.test_validation_locking_postgres import _assert_blocked, _target

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="Requires guarded disposable PostgreSQL API TEST"
)


class ForcedRollback(Exception):
    pass


def _reviewers(client, project):
    created = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Second reviewer",
            "email": "second-reviewer@example.test",
            "password": "test-reviewer-password",
        },
    )
    assert created.status_code == 201
    assert (
        client.post(
            f"/api/v1/projects/{project}/members",
            json={
                "email": "second-reviewer@example.test",
                "role": "EDITOR",
            },
        ).status_code
        == 201
    )
    with client.app.state.session_factory() as session:
        owner = session.scalar(select(User.id).where(User.email == "test@example.com"))
    return owner, UUID(created.json()["data"]["user"]["id"])


def _subject(client, kind, approved=False):
    if kind == "need":
        project = _project(client)
        identifier = _candidate_need(client, project, ai_generated=True)
        validation = None
    else:
        project, need = setup_input(client, "generation")
        generation = start(client, project, "generation", need).json()["data"]["analysis_run_id"]
        dispatch(client, generation)
        identifier = client.get(f"/api/v1/projects/{project}/requirements").json()["data"][0]["id"]
        # Worker is deliberately stopped: dispatch the deterministic validation explicitly.
        response = client.post(
            f"/api/v1/projects/{project}/analysis/requirements/{identifier}/validate",
            headers={"Idempotency-Key": identifier},
        )
        assert response.status_code == 202
        validation = response.json()["data"]["analysis_run_id"]
        dispatch(client, validation)
        assert run_data(client, project, validation)["status"] == "COMPLETED"
        if approved:
            assert (
                client.post(
                    f"/api/v1/projects/{project}/requirements/{identifier}/approve", json={}
                ).status_code
                == 200
            )
    return project, identifier, validation


def _action(
    client,
    project,
    identifier,
    kind,
    action,
    reviewer,
    pids,
    ready=None,
    release=None,
    rollback=False,
):
    with client.app.state.session_factory() as session:
        session.execute(text("SET LOCAL lock_timeout = '10s'"))
        session.execute(text("SET LOCAL statement_timeout = '15s'"))
        # Deliberately preload stale ORM state before attempting to acquire the subject lock.
        cached = session.get(UserNeed if kind == "need" else Requirement, UUID(identifier))
        assert cached is not None
        pids.put(session.scalar(text("SELECT pg_backend_pid()")))
        base_token = (
            RequirementService(session).get(cached.id).content_etag
            if kind == "requirement"
            else None
        )
        commit = session.commit

        def commit_or_rollback():
            session.flush()  # Include both entity and event in the uncommitted transaction.
            if ready is not None:
                ready.set()
                assert release.wait(8), "Must release review transaction"
            if rollback:
                raise ForcedRollback
            commit()

        try:
            with patch.object(session, "commit", side_effect=commit_or_rollback):
                service = (
                    UserNeedService(session) if kind == "need" else RequirementService(session)
                )
                if action == "approve":
                    service.approve(
                        UUID(project), cached.id, RequirementApprovalRequest(), reviewer
                    )
                elif action == "edit":
                    payload_type = UserNeedUpdate if kind == "need" else RequirementUpdate
                    service.update(
                        UUID(project),
                        cached.id,
                        payload_type(
                            description="A changed requirement now needs a new validation result."
                        ),
                        reviewer,
                        **({"if_match": base_token} if kind == "requirement" else {}),
                    )
                else:
                    getattr(service, action)(UUID(project), cached.id, reviewer)
            return "COMMITTED"
        except InvalidStateTransition as error:
            assert error.status_code == 409
            session.rollback()
            return "CONFLICT"
        except ForcedRollback:
            session.rollback()
            return "ROLLED_BACK"


@pytest.mark.parametrize(
    "kind,first_action,second_action,approved,rollback,second_result,final,decisions",
    [
        ("need", "confirm", "confirm", False, False, "CONFLICT", "CONFIRMED", ["CONFIRMED"]),
        ("need", "confirm", "reject", False, False, "CONFLICT", "CONFIRMED", ["CONFIRMED"]),
        ("need", "reject", "confirm", False, False, "CONFLICT", "REJECTED", ["REJECTED"]),
        ("need", "reject", "reject", False, False, "CONFLICT", "REJECTED", ["REJECTED"]),
        ("need", "confirm", "edit", False, False, "CONFLICT", "CONFIRMED", ["CONFIRMED"]),
        ("need", "edit", "confirm", False, False, "COMMITTED", "CONFIRMED", ["CONFIRMED"]),
        ("requirement", "approve", "approve", False, False, "CONFLICT", "APPROVED", ["APPROVED"]),
        ("requirement", "approve", "reject", False, False, "CONFLICT", "APPROVED", ["APPROVED"]),
        ("requirement", "reject", "approve", False, False, "CONFLICT", "REJECTED", ["REJECTED"]),
        ("requirement", "reject", "reject", False, False, "CONFLICT", "REJECTED", ["REJECTED"]),
        ("requirement", "approve", "edit", False, False, "CONFLICT", "APPROVED", ["APPROVED"]),
        ("requirement", "edit", "approve", False, False, "CONFLICT", "NEEDS_REVIEW", []),
        ("requirement", "reopen", "reopen", True, False, "CONFLICT", "NEEDS_REVIEW", ["REOPENED"]),
        ("requirement", "reopen", "approve", True, False, "CONFLICT", "NEEDS_REVIEW", ["REOPENED"]),
        (
            "requirement",
            "approve",
            "reopen",
            False,
            False,
            "COMMITTED",
            "NEEDS_REVIEW",
            ["APPROVED", "REOPENED"],
        ),
        (
            "requirement",
            "reopen",
            "reject",
            True,
            False,
            "COMMITTED",
            "REJECTED",
            ["REOPENED", "REJECTED"],
        ),
        ("need", "confirm", "reject", False, True, "COMMITTED", "REJECTED", ["REJECTED"]),
        ("requirement", "approve", "approve", False, True, "COMMITTED", "APPROVED", ["APPROVED"]),
        ("requirement", "edit", "approve", False, True, "COMMITTED", "APPROVED", ["APPROVED"]),
    ],
)
def test_two_reviewers_serialize_and_reload_after_wait(
    client,
    kind,
    first_action,
    second_action,
    approved,
    rollback,
    second_result,
    final,
    decisions,
):
    engine = _target(client)
    project, identifier, validation = _subject(client, kind, approved)
    reviewers = _reviewers(client, project)
    route = (
        f"/api/v1/projects/{project}/{'needs' if kind == 'need' else 'requirements'}/{identifier}"
    )
    before_history = deepcopy(client.get(f"{route}/review-decisions").json()["data"])
    with client.app.state.session_factory() as session:
        model = session.get(UserNeed if kind == "need" else Requirement, UUID(identifier))
        source = str(model.source_analysis_run_id)
        confidence = str(model.confidence)
        original_description = model.description
    ready, release = Event(), Event()
    pids_a, pids_b = Queue(), Queue()
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(
            _action,
            client,
            project,
            identifier,
            kind,
            first_action,
            reviewers[0],
            pids_a,
            ready,
            release,
            rollback,
        )
        try:
            assert ready.wait(5)
            holder = pids_a.get(timeout=2)
            second = executor.submit(
                _action, client, project, identifier, kind, second_action, reviewers[1], pids_b
            )
            waiter = pids_b.get(timeout=2)
            assert holder != waiter
            _assert_blocked(engine, waiter, holder)
            assert not second.done()
        finally:
            release.set()
        assert first.result(timeout=10) == ("ROLLED_BACK" if rollback else "COMMITTED")
        assert second.result(timeout=10) == second_result
    detail = client.get(route).json()["data"]
    assert detail["status"] == final
    history = client.get(f"{route}/review-decisions").json()["data"]
    assert history[len(decisions) :] == before_history
    new_events = list(reversed(history[: len(decisions)])) if decisions else []
    assert [event["decision"] for event in new_events] == decisions
    previous = "CANDIDATE" if kind == "need" else "APPROVED" if approved else "NEEDS_REVIEW"
    for index, event in enumerate(new_events):
        assert event["previous_status"] == previous
        previous = event["new_status"]
        assert event["source_analysis_run_id"] == source
        assert event["ai_confidence_snapshot"] == confidence
        expected_description = (
            "A changed requirement now needs a new validation result."
            if first_action == "edit" and not rollback
            else original_description
        )
        assert event["proposal_snapshot"]["description"] == expected_description
        expected_reviewer = (
            reviewers[1] if rollback or index == 1 or first_action == "edit" else reviewers[0]
        )
        assert event["reviewer_id"] == str(expected_reviewer)
        assert event["validation_analysis_run_id"] == validation
        if kind == "requirement":
            expected = "OUTDATED" if event["decision"] == "REJECTED" and approved else "CURRENT"
            assert event["validation_status_snapshot"] == expected
    assert not decisions or previous == final
    if final == "APPROVED":
        assert not detail["validation_outdated"]
    elif kind == "requirement" and (
        first_action in {"edit", "reopen"} or second_action == "reopen"
    ):
        assert detail["validation_outdated"]
