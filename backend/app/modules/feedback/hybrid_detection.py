"""Explicit bounded LLM observations; never mutate feedback or issue BA decisions."""

import asyncio
import time
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.ai.contradictions import DETECTION_VERSION, PROMPT_VERSION, ContradictionJudgment
from app.core.exceptions import AIOutputValidationError, AITimeoutError, DomainError, NotFoundError
from app.db.models import Feedback, FeedbackDetectionRun, Project
from app.db.models.enums import FeedbackStatus, ProjectRole
from app.modules.feedback.contradiction_candidates import (
    RETRIEVAL_VERSION,
    feedback_text,
    fingerprint,
    retrieve_pairs,
)
from app.modules.feedback.contradictions import recognize_intent
from app.modules.projects.service import ProjectService


class DetectionError(DomainError):
    code = "CONTRADICTION_DETECTION_UNAVAILABLE"
    status_code = 409


class DetectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    idempotency_key: str = Field(min_length=1, max_length=128)
    allow_external_processing: bool = False


def rule_opposes(a, b):
    left = recognize_intent(a["content"], a.get("context"), a.get("user_segment"))
    right = recognize_intent(b["content"], b.get("context"), b.get("user_segment"))
    return bool(
        left
        and right
        and left.signature == right.signature
        and left.evidence.polarity != right.evidence.polarity
    )


async def classify_candidates(candidates, ai, pair_timeout, run_timeout):
    """Rules never restrict retrieval. Budget covers retries and all pair calls."""
    deadline = time.monotonic() + run_timeout
    results = []
    for candidate in candidates:
        a, b = candidate.a, candidate.b
        started = time.monotonic()
        row = {
            "a_id": a["id"],
            "b_id": b["id"],
            "fingerprint": fingerprint(a, b),
            "rank": candidate.rank,
            "retrieval_score": candidate.score,
            "model": ai.model_name,
            "prompt_version": PROMPT_VERSION,
            "detection_version": DETECTION_VERSION,
            "source": "LLM",
            "judgment": None,
            "error_code": None,
            "prompt_tokens": None,
            "completion_tokens": None,
            "provider_requests": None,
        }
        if rule_opposes(a, b):
            row["source"] = "RULE"
            row.update(provider_requests=0, prompt_tokens=0, completion_tokens=0)
        elif deadline <= started:
            row["error_code"] = "RUN_BUDGET_EXHAUSTED"
        else:
            try:
                # IDs and timestamps stay local. No notes, source metadata or auth is sent.
                context = {
                    side: {k: text[k] for k in ("content", "context", "user_segment")}
                    for side, text in (("a", a), ("b", b))
                }
                completion = await asyncio.wait_for(
                    ai.classify_contradiction(context),
                    timeout=min(pair_timeout, deadline - started),
                )
                judgment = ContradictionJudgment.model_validate(completion.judgment)
                judgment.verify_quotes(a["content"], b["content"])
                row.update(
                    judgment=judgment.model_dump(),
                    prompt_tokens=completion.prompt_tokens,
                    completion_tokens=completion.completion_tokens,
                    provider_requests=completion.provider_requests,
                )
            except (TimeoutError, AITimeoutError):
                row["error_code"] = "DETECTION_TIMEOUT"
            except (ValidationError, ValueError, AIOutputValidationError):
                row["error_code"] = "INVALID_OUTPUT_OR_CITATION"
            except Exception:
                # Never expose provider body, credentials or feedback in error messages.
                row["error_code"] = "PROVIDER_FAILURE"
        row["latency_ms"] = round((time.monotonic() - started) * 1000, 3)
        results.append(row)
    return results


def current_llm_results(session, project_id, items):
    """Only current source-bound observations may authorize the existing review path."""
    by_id = {str(item.id): feedback_text(item) for item in items}
    query = (
        select(FeedbackDetectionRun)
        .where(
            FeedbackDetectionRun.project_id == project_id,
            FeedbackDetectionRun.status == "COMPLETED",
        )
        .order_by(FeedbackDetectionRun.created_at.desc(), FeedbackDetectionRun.id.desc())
    )
    seen, output = set(), {}
    for run in session.scalars(query).yield_per(20):
        for result in run.results:
            key = result["a_id"], result["b_id"]
            if key in seen or any(k not in by_id for k in key):
                continue
            a, b = (by_id[k] for k in key)
            if result["fingerprint"] != fingerprint(a, b):
                continue
            if (
                result.get("detection_version") != DETECTION_VERSION
                or result.get("prompt_version") != PROMPT_VERSION
            ):
                continue
            if result.get("source") != "LLM" or result.get("judgment") is None:
                continue
            try:
                judgment = ContradictionJudgment.model_validate(result["judgment"])
                judgment.verify_quotes(a["content"], b["content"])
            except (ValidationError, ValueError):
                continue
            seen.add(key)
            if judgment.relation == "CONTRADICTS":
                output[key] = {**result, "run_id": str(run.id)}
    return output


class HybridDetectionService:
    def __init__(self, session, settings, ai):
        self.session, self.settings, self.ai = session, settings, ai

    def get(self, project_id, run_id, user_id):
        ProjectService(self.session).get(project_id, user_id)
        run = self.session.scalar(
            select(FeedbackDetectionRun).where(
                FeedbackDetectionRun.id == run_id,
                FeedbackDetectionRun.project_id == project_id,
            )
        )
        if run is None:
            raise NotFoundError("Detection run not found")
        return self.describe(run)

    @staticmethod
    def describe(run):
        return {
            "id": str(run.id),
            "status": run.status,
            "model": run.model,
            "snapshot": run.snapshot,
            "results": run.results,
            "created_at": run.created_at.isoformat(),
        }

    async def detect(self, project_id, user_id, payload):
        ProjectService(self.session).get(project_id, user_id, ProjectRole.EDITOR)
        if not self.settings.contradiction_llm_enabled:
            raise DetectionError("LLM contradiction detection is disabled")
        external = self.settings.llm_provider != "stub"
        if external and not (
            self.settings.contradiction_allow_external and payload.allow_external_processing
        ):
            raise DetectionError("External processing requires server opt-in and explicit consent")
        key_query = select(FeedbackDetectionRun).where(
            FeedbackDetectionRun.project_id == project_id,
            FeedbackDetectionRun.created_by_id == user_id,
            FeedbackDetectionRun.idempotency_key == payload.idempotency_key,
        )
        try:
            # Serialize reservation only. Never hold locks while calling the provider.
            self.session.scalar(
                select(Project.id).where(Project.id == project_id).with_for_update(nowait=True)
            )
            existing = self.session.scalar(key_query)
            if existing is not None:
                if existing.status == "RUNNING" and datetime.fromisoformat(
                    existing.snapshot["deadline"]
                ) <= datetime.now(UTC):
                    existing.status = "FAILED"
                    self.session.commit()
                else:
                    self.session.rollback()
                return self.describe(existing)
            now = datetime.now(UTC)
            running = self.session.scalars(
                select(FeedbackDetectionRun).where(
                    FeedbackDetectionRun.project_id == project_id,
                    FeedbackDetectionRun.status == "RUNNING",
                )
            ).all()
            for pending in running:
                if datetime.fromisoformat(pending.snapshot["deadline"]) > now:
                    raise DetectionError("A detection run is already in progress")
                pending.status = "FAILED"
            items = list(
                self.session.scalars(
                    select(Feedback)
                    .where(
                        Feedback.project_id == project_id,
                        Feedback.status != FeedbackStatus.ARCHIVED,
                        ~Feedback.exclusion.has(),
                    )
                    .order_by(Feedback.id)
                    .limit(self.settings.contradiction_max_feedback + 1)
                )
            )
            if len(items) > self.settings.contradiction_max_feedback:
                raise DetectionError("Project exceeds bounded detection pool; no data sent")
            texts = [feedback_text(item) for item in items]
            if any(
                len(item[k]) > 3000
                for item in texts
                for k in ("content", "context", "user_segment")
            ):
                raise DetectionError("Feedback exceeds detection text limit; no data sent")
            candidates = retrieve_pairs(texts, self.settings.contradiction_candidate_limit)
            run = FeedbackDetectionRun(
                created_at=now,
                project_id=project_id,
                created_by_id=user_id,
                idempotency_key=payload.idempotency_key,
                status="RUNNING",
                model=self.ai.model_name,
                results=[],
                snapshot={
                    "feedback": texts,
                    "candidate_limit": self.settings.contradiction_candidate_limit,
                    "retrieval_version": RETRIEVAL_VERSION,
                    "prompt_version": PROMPT_VERSION,
                    "detection_version": DETECTION_VERSION,
                    "external_processing_consented": external and payload.allow_external_processing,
                    "deadline": (
                        now
                        + timedelta(seconds=self.settings.contradiction_run_timeout_seconds + 10)
                    ).isoformat(),
                },
            )
            self.session.add(run)
            self.session.commit()
        except IntegrityError:
            self.session.rollback()
            existing = self.session.scalar(key_query)
            if existing is not None:
                return self.describe(existing)
            raise DetectionError("Concurrent detection reservation; reload before retry") from None
        except DBAPIError:
            self.session.rollback()
            raise DetectionError("Detection reservation busy; reload before retry") from None
        except Exception:
            self.session.rollback()
            raise
        results = await classify_candidates(
            candidates,
            self.ai,
            self.settings.contradiction_pair_timeout_seconds,
            self.settings.contradiction_run_timeout_seconds,
        )
        # Access may have been revoked during the network call. No result is published then.
        self.session.expire_all()
        ProjectService(self.session).get(project_id, user_id, ProjectRole.EDITOR)
        self.session.refresh(run)
        if run.status == "RUNNING":
            run.results, run.status = results, "COMPLETED"
            self.session.commit()
        return self.describe(run)
