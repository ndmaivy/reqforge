"""Independent PostgreSQL transactions for finding decisions and High-risk approval."""

import os
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Event
from unittest.mock import patch
from uuid import UUID

import pytest
from sqlalchemy import text

from app.core.exceptions import InvalidStateTransition
from app.db.models import ConsistencyFinding
from app.db.models.enums import IssueStatus
from app.modules.analysis.service import AnalysisService
from app.modules.requirements.schemas import RequirementApprovalRequest
from app.modules.requirements.service import RequirementService
from tests.api.test_analysis_duplicates import stop_worker
from tests.api.test_remaining_gaps import finding_setup, validated_high
from tests.api.test_validation_correctness import _history
from tests.integration.test_review_transitions_postgres import _reviewers
from tests.integration.test_validation_locking_postgres import _assert_blocked, _target

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"),
    reason="Requires guarded disposable PostgreSQL",
)


def competing_action(
    client, project, subject, kind, note, started, user, reached=None, release=None, rollback=False
):
    with client.app.state.session_factory() as session:
        started.put(session.scalar(text("SELECT pg_backend_pid()")))
        commit = session.commit

        def held_commit():
            if release is not None:
                reached.put(True)
                assert release.wait(8)
            if rollback:
                raise RuntimeError("Injected commit failure")
            commit()

        try:
            with patch.object(session, "commit", side_effect=held_commit):
                if kind == "finding":
                    AnalysisService(session, client.app.state.ai_client).transition_finding(
                        UUID(project), UUID(subject), IssueStatus.DISMISSED, user, note
                    )
                else:
                    RequirementService(session).approve(
                        UUID(project),
                        UUID(subject),
                        RequirementApprovalRequest(
                            acknowledge_open_high_issues=True, review_note=note
                        ),
                        user,
                    )
            return "COMMITTED"
        except InvalidStateTransition:
            session.rollback()
            return "CONFLICT"
        except RuntimeError:
            session.rollback()
            if not rollback:
                raise
            return "ROLLED_BACK"


@pytest.mark.parametrize("kind", ["finding", "approval"])
@pytest.mark.parametrize("rollback", [False, True])
def test_human_decisions_block_reload_and_preserve_only_committed_reason(client, kind, rollback):
    reached_commit = Queue()
    engine = _target(client)
    if kind == "finding":
        project, _, row = finding_setup(client)
        subject = row["id"]
    else:
        project, subject, _ = validated_high(client)
    first_actor, second_actor = _reviewers(client, project)
    stop_worker(client)
    release = Event()
    first_started, second_started = Queue(), Queue()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(
            competing_action,
            client,
            project,
            subject,
            kind,
            "First reason",
            first_started,
            first_actor,
            reached_commit,
            release,
            rollback,
        )
        first_pid = first_started.get(timeout=5)
        assert reached_commit.get(timeout=5)
        second = pool.submit(
            competing_action,
            client,
            project,
            subject,
            kind,
            "Second reason",
            second_started,
            second_actor,
        )
        try:
            second_pid = second_started.get(timeout=5)
            _assert_blocked(engine, second_pid, first_pid)
        finally:
            release.set()
        assert first.result(timeout=5) == ("ROLLED_BACK" if rollback else "COMMITTED")
        assert second.result(timeout=5) == ("COMMITTED" if rollback else "CONFLICT")
    winner = "Second reason" if rollback else "First reason"
    if kind == "finding":
        with client.app.state.session_factory() as session:
            row = session.get(ConsistencyFinding, UUID(subject))
            assert row.status is IssueStatus.DISMISSED
            assert row.resolution_note == winner and row.resolved_at and row.resolved_by_id
    else:
        history = _history(client, project, subject)
        assert len(history) == 1 and history[0]["review_note"] == winner
        assert history[0]["validation_status_snapshot"] == "CURRENT"
        assert history[0]["proposal_snapshot"]["approval_context"]["acknowledged_open_high_issues"]
