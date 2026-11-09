"""Atomic ownership using the existing monotonic attempt and heartbeat columns."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm.attributes import set_committed_value

from app.db.models import AnalysisRun
from app.db.models.enums import AnalysisStatus


class LeaseLost(Exception):
    pass


def stage_run_data(run, field, value):
    # Artifact flushes must not acquire a run UPDATE lock before ownership fencing.
    # Final owned_update persists these values atomically with COMPLETED.
    set_committed_value(run, field, value)


class AnalysisLeases:
    def __init__(self, session_factory, lease_seconds: int = 300):
        self.session_factory = session_factory
        self.lease_seconds = lease_seconds

    @staticmethod
    def now(session):
        if session.bind.dialect.name == "postgresql":
            return session.scalar(select(func.clock_timestamp()))
        return datetime.now(UTC)

    def claim(self, run_id: UUID) -> int | None:
        with self.session_factory() as session:
            now = self.now(session)
            token = session.scalar(
                update(AnalysisRun)
                .where(
                    AnalysisRun.id == run_id,
                    AnalysisRun.status == AnalysisStatus.PENDING,
                    AnalysisRun.attempt_count < AnalysisRun.max_attempts,
                    or_(AnalysisRun.next_attempt_at.is_(None), AnalysisRun.next_attempt_at <= now),
                )
                .values(
                    status=AnalysisStatus.RUNNING,
                    attempt_count=AnalysisRun.attempt_count + 1,
                    started_at=now,
                    heartbeat_at=now,
                    next_attempt_at=None,
                    error_code=None,
                    error_message=None,
                )
                .returning(AnalysisRun.attempt_count)
            )
            session.commit()
            return token

    def owned_update(self, session, run_id, token, **values):
        now = self.now(session)
        cutoff = (
            func.clock_timestamp() - timedelta(seconds=self.lease_seconds)
            if session.bind.dialect.name == "postgresql"
            else now - timedelta(seconds=self.lease_seconds)
        )
        return (
            session.execute(
                update(AnalysisRun)
                .where(
                    AnalysisRun.id == run_id,
                    AnalysisRun.status == AnalysisStatus.RUNNING,
                    AnalysisRun.attempt_count == token,
                    AnalysisRun.heartbeat_at >= cutoff,
                )
                .values(**values)
                .execution_options(synchronize_session=False)
            ).rowcount
            == 1
        )

    def renew(self, run_id: UUID, token: int) -> bool:
        with self.session_factory() as session:
            renewed = self.owned_update(session, run_id, token, heartbeat_at=self.now(session))
            session.commit()
            return renewed

    def fail(self, run_id, token, error_code, message, terminal=False):
        with self.session_factory() as session:
            run = session.get(AnalysisRun, run_id)
            if run is None:
                return
            terminal = terminal or token >= run.max_attempts
            now = self.now(session)
            self.owned_update(
                session,
                run_id,
                token,
                status=AnalysisStatus.FAILED if terminal else AnalysisStatus.PENDING,
                error_code=error_code,
                error_message=message[:4000],
                completed_at=now if terminal else None,
                next_attempt_at=None if terminal else now + timedelta(seconds=2 ** (token - 1)),
            )
            session.commit()

    def recover(self) -> int:
        with self.session_factory() as session:
            now = self.now(session)
            stale = list(
                session.scalars(
                    select(AnalysisRun)
                    .where(
                        or_(
                            (AnalysisRun.status == AnalysisStatus.RUNNING)
                            & or_(
                                AnalysisRun.heartbeat_at.is_(None),
                                AnalysisRun.heartbeat_at
                                < now - timedelta(seconds=self.lease_seconds),
                            ),
                            (AnalysisRun.status == AnalysisStatus.PENDING)
                            & (AnalysisRun.attempt_count >= AnalysisRun.max_attempts),
                        ),
                    )
                    .order_by(AnalysisRun.id)
                    .limit(100)
                    .with_for_update(skip_locked=True, key_share=True)
                )
            )
            for run in stale:
                pending = run.status is AnalysisStatus.PENDING
                exhausted = run.attempt_count >= run.max_attempts
                run.status = AnalysisStatus.FAILED if exhausted else AnalysisStatus.PENDING
                run.completed_at = now if exhausted else None
                run.next_attempt_at = None if exhausted else now
                run.error_code = (
                    "ATTEMPTS_EXHAUSTED"
                    if pending
                    else "STALE_RUN_EXHAUSTED"
                    if exhausted
                    else "STALE_RUN_RECOVERED"
                )
                run.error_message = "Worker lease expired before a committed result"
            session.commit()
            return len(stale)
