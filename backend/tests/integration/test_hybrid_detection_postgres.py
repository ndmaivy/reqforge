"""Provider-gated overlap across sessions, only on pinned disposable PostgreSQL."""

import asyncio
import os
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.db.models import Feedback, FeedbackDetectionRun, FeedbackExclusion, Project, User
from app.modules.feedback.hybrid_detection import (
    DetectionError,
    DetectionRequest,
    HybridDetectionService,
)
from tests.api.test_hybrid_detection import setup
from tests.integration.test_validation_locking_postgres import _target
from tests.unit.test_hybrid_contradictions import Fake

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="Requires pinned disposable PostgreSQL"
)


def test_overlapping_idempotency_and_project_reservation_release_locks_before_provider(client):
    _target(client)
    project, _ = setup(client)
    with client.app.state.session_factory() as session:
        user = session.scalar(select(User.id).where(User.email == "test@example.com"))

    async def exercise():
        entered, release = asyncio.Event(), asyncio.Event()

        class Gated(Fake):
            async def classify_contradiction(self, context):
                entered.set()
                await release.wait()
                return await super().classify_contradiction(context)

        ai = Gated()
        with (
            client.app.state.session_factory() as first,
            client.app.state.session_factory() as second,
        ):
            service = HybridDetectionService(first, client.app.state.settings, ai)
            task = asyncio.create_task(
                service.detect(UUID(project), user, DetectionRequest(idempotency_key="overlap"))
            )
            await asyncio.wait_for(entered.wait(), 3)
            try:
                # Independent transaction proves no Project or Feedback locks span network I/O.
                second.scalar(
                    select(Project).where(Project.id == UUID(project)).with_for_update(nowait=True)
                )
                second.scalars(
                    select(Feedback)
                    .where(Feedback.project_id == UUID(project))
                    .with_for_update(nowait=True)
                ).all()
                second.rollback()
                repeated = await HybridDetectionService(
                    second, client.app.state.settings, ai
                ).detect(UUID(project), user, DetectionRequest(idempotency_key="overlap"))
                assert repeated["status"] == "RUNNING"
                with pytest.raises(DetectionError, match="already in progress"):
                    await HybridDetectionService(second, client.app.state.settings, ai).detect(
                        UUID(project), user, DetectionRequest(idempotency_key="different")
                    )
            finally:
                release.set()
            result = await asyncio.wait_for(task, 3)
            assert result["status"] == "COMPLETED"
        assert len(ai.calls) == 1

    asyncio.run(exercise())
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(FeedbackDetectionRun)) == 1
        assert session.scalar(select(func.count()).select_from(FeedbackExclusion)) == 0
