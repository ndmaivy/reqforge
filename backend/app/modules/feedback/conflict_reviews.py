"""Option A: decisions are atomic; only provably unused NEW feedback can be excluded."""

import hashlib
import json
from datetime import UTC
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError

from app.core.exceptions import DomainError, FeedbackNotFound, ImportUndoBlocked, NotFoundError
from app.db.models import (
    Feedback,
    FeedbackConflictCase,
    FeedbackConflictReviewEvent,
    FeedbackExclusion,
    Project,
)
from app.db.models.enums import FeedbackStatus, ProjectRole
from app.modules.feedback.contradictions import ALGORITHM_VERSION, detect_pairs
from app.modules.feedback.import_batches import ImportBatchService
from app.modules.projects.service import ProjectService

REVIEW_TABLES = frozenset(
    {
        "feedback_conflict_cases",
        "feedback_conflict_review_events",
        "feedback_exclusions",
        # Observations alone are not downstream Need/Requirement consumption.
        "feedback_detection_runs",
    }
)


class ConflictReviewError(DomainError):
    code = "CONFLICT_REVIEW_CONFLICT"
    status_code = 409


class ConflictResolution(BaseModel):
    model_config = ConfigDict(extra="forbid")
    feedback_a_id: UUID
    feedback_b_id: UUID
    expected_token: str = Field(pattern=r"^[a-f0-9]{64}$")
    resolution: Literal["KEEP_A_EXCLUDE_B", "KEEP_B_EXCLUDE_A", "NEEDS_CLARIFICATION"]
    review_note: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def validate_resolution(self):
        if self.feedback_a_id.int >= self.feedback_b_id.int:
            raise ValueError("Feedback IDs must be distinct and in canonical order")
        self.review_note = (self.review_note or "").strip() or None
        if self.resolution != "NEEDS_CLARIFICATION" and self.review_note is None:
            raise ValueError("A nonblank reason is required to exclude feedback")
        return self


def snapshot(item, session):
    from app.modules.feedback.schemas import FeedbackOriginResponse
    from app.modules.feedback.service import FeedbackService

    updated = item.updated_at
    if updated is not None and updated.tzinfo is None:
        updated = updated.replace(tzinfo=UTC)
    return {
        "id": str(item.id),
        "project_id": str(item.project_id),
        "content": item.content,
        "context": item.context,
        "user_segment": item.user_segment,
        "source": item.source,
        "notes": item.notes,
        "category": item.category,
        "is_noise": item.is_noise,
        "feedback_date": item.feedback_date.isoformat() if item.feedback_date else None,
        "import_batch_id": str(item.import_batch_id) if item.import_batch_id else None,
        "submitted_by_id": str(item.submitted_by_id) if item.submitted_by_id else None,
        "public_form_id": str(item.public_form_id) if item.public_form_id else None,
        "origin": FeedbackOriginResponse.model_validate(
            FeedbackService(session).describe_origin(item)
        ).model_dump(mode="json"),
        "status": item.status.value,
        "updated_at": updated.isoformat() if updated else None,
        "excluded": item.exclusion is not None,
    }


class ConflictReviewService:
    def __init__(self, session, llm_enabled=False):
        self.session = session
        self.llm_enabled = llm_enabled
        self.projects = ProjectService(session)

    def _case(self, project_id, a, b):
        return self.session.scalar(
            select(FeedbackConflictCase)
            .where(
                FeedbackConflictCase.project_id == project_id,
                FeedbackConflictCase.feedback_a_id == a,
                FeedbackConflictCase.feedback_b_id == b,
            )
            .execution_options(populate_existing=True)
        )

    def _metadata(self, case):
        event = (
            None
            if case is None
            else self.session.scalar(
                select(FeedbackConflictReviewEvent)
                .where(FeedbackConflictReviewEvent.case_id == case.id)
                .order_by(FeedbackConflictReviewEvent.sequence.desc())
                .limit(1)
            )
        )
        return {
            "case_id": str(case.id) if case else None,
            "revision": case.revision if case else 0,
            "status": case.status if case else "UNREVIEWED",
            "latest_event": self.event_data(event) if event else None,
        }

    @staticmethod
    def event_data(event):
        return {
            "id": str(event.id),
            "sequence": event.sequence,
            "resolution": event.resolution,
            "reviewer_id": str(event.reviewer_id),
            "decided_at": event.decided_at.isoformat(),
            "review_note": event.review_note,
            "snapshot": event.snapshot,
            "excluded_feedback_id": str(event.excluded_feedback_id)
            if event.excluded_feedback_id
            else None,
        }

    def inspect(self, project_id, a, b, user_id):
        self.projects.get(project_id, user_id)
        items = list(
            self.session.scalars(
                select(Feedback)
                .where(
                    Feedback.id.in_([a, b]),
                    Feedback.project_id == project_id,
                )
                .order_by(Feedback.id)
                .execution_options(populate_existing=True)
            )
        )
        if len(items) != 2:
            raise FeedbackNotFound("Feedback pair not found")
        case = self._case(project_id, a, b)
        state = self._metadata(case)
        state["feedback"] = [snapshot(item, self.session) for item in items]
        state["token"] = hashlib.sha256(
            json.dumps(
                {
                    "feedback": state["feedback"],
                    "revision": state["revision"],
                    "algorithm": ALGORITHM_VERSION,
                },
                sort_keys=True,
                ensure_ascii=False,
            ).encode()
        ).hexdigest()
        pairs, _, _ = detect_pairs(items, 1, 1)
        if not pairs and self.llm_enabled:
            from app.modules.feedback.contradictions import llm_pair
            from app.modules.feedback.hybrid_detection import current_llm_results

            result = current_llm_results(self.session, project_id, items).get((str(a), str(b)))
            if result is not None:
                pairs = [llm_pair({str(item.id): item for item in items}, result)]
                # A newer classification invalidates a previously opened BA draft.
                state["token"] = hashlib.sha256(
                    (state["token"] + json.dumps(result, sort_keys=True)).encode()
                ).hexdigest()
        state["pair"] = pairs[0].model_dump(mode="json") if pairs else None
        state["pair_available"] = bool(pairs) and all(
            item.status is not FeedbackStatus.ARCHIVED for item in items
        )
        return state

    def list(self, project_id, user_id, page, page_size):
        self.projects.get(project_id, user_id)
        query = select(FeedbackConflictCase).where(FeedbackConflictCase.project_id == project_id)
        rows = list(
            self.session.scalars(
                query.order_by(
                    FeedbackConflictCase.created_at.desc(),
                    FeedbackConflictCase.id.desc(),
                )
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        total = self.session.scalar(select(func.count()).select_from(query.subquery())) or 0
        return [self._metadata(row) for row in rows], total

    def history(self, project_id, case_id, user_id, page, page_size):
        self.projects.get(project_id, user_id)
        case = self.session.scalar(
            select(FeedbackConflictCase).where(
                FeedbackConflictCase.id == case_id,
                FeedbackConflictCase.project_id == project_id,
            )
        )
        if case is None:
            raise NotFoundError("Conflict case not found")
        query = select(FeedbackConflictReviewEvent).where(
            FeedbackConflictReviewEvent.case_id == case.id
        )
        rows = self.session.scalars(
            query.order_by(FeedbackConflictReviewEvent.sequence.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return [self.event_data(row) for row in rows], self.session.scalar(
            select(func.count()).select_from(query.subquery())
        ) or 0

    def resolve(self, project_id, payload, user_id):
        self.projects.get(project_id, user_id, ProjectRole.EDITOR)
        try:
            # Fail fast: matching locks Feedback before Project; never wait in reverse order.
            self.session.scalar(
                select(Project.id).where(Project.id == project_id).with_for_update(nowait=True)
            )
            self.session.get(Project, project_id, populate_existing=True)
            self.projects.get(project_id, user_id, ProjectRole.EDITOR)
            items = list(
                self.session.scalars(
                    select(Feedback)
                    .where(
                        Feedback.project_id == project_id,
                        Feedback.id.in_([payload.feedback_a_id, payload.feedback_b_id]),
                    )
                    .order_by(Feedback.id)
                    .with_for_update(nowait=True)
                    .execution_options(populate_existing=True)
                )
            )
            if len(items) != 2:
                raise FeedbackNotFound("Feedback pair not found")
            current = self.inspect(
                project_id, payload.feedback_a_id, payload.feedback_b_id, user_id
            )
            if current["token"] != payload.expected_token:
                raise ConflictReviewError(
                    "Feedback or review state changed",
                    {
                        "reason": "stale",
                        "current": current,
                    },
                )
            if current["status"] == "RESOLVED" or not current["pair_available"]:
                raise ConflictReviewError(
                    "Conflict is resolved or no longer current",
                    {
                        "reason": "not_current",
                        "current": current,
                    },
                )
            excluded = kept = None
            if payload.resolution != "NEEDS_CLARIFICATION":
                already_excluded = next(
                    (item for item in items if item.exclusion is not None), None
                )
                if already_excluded is not None:
                    raise ConflictReviewError(
                        "Feedback is already excluded",
                        {
                            "reason": "already_excluded",
                            "feedback_id": str(already_excluded.id),
                            "feedback_status": already_excluded.status.value,
                            "current": current,
                        },
                    )
                excluded, kept = (
                    (items[1], items[0])
                    if payload.resolution == "KEEP_A_EXCLUDE_B"
                    else (items[0], items[1])
                )
                if excluded.status is not FeedbackStatus.NEW:
                    raise ConflictReviewError(
                        "Only unused NEW feedback can be excluded",
                        {
                            "reason": "not_new",
                            "feedback_id": str(excluded.id),
                            "feedback_status": excluded.status.value,
                            "current": current,
                        },
                    )
                try:
                    # Review-only snapshots do not constitute AI/evidence consumption.
                    ImportBatchService(self.session)._guard_history(
                        project_id,
                        {str(excluded.id)},
                        ignore_tables=REVIEW_TABLES,
                        strict_manifest=True,
                    )
                except ImportUndoBlocked as exc:
                    raise ConflictReviewError(
                        "Cannot prove feedback is unused",
                        {
                            "reason": exc.details["reason"],
                            "feedback_id": str(excluded.id),
                            "feedback_status": excluded.status.value,
                            "current": current,
                        },
                    ) from exc
            case = self._case(project_id, payload.feedback_a_id, payload.feedback_b_id)
            if case is None:
                case = FeedbackConflictCase(
                    project_id=project_id,
                    feedback_a_id=payload.feedback_a_id,
                    feedback_b_id=payload.feedback_b_id,
                    revision=0,
                    status="UNREVIEWED",
                )
                self.session.add(case)
                self.session.flush()
            case.revision += 1
            case.status = "RESOLVED" if excluded else "CLARIFICATION_REQUIRED"
            event = FeedbackConflictReviewEvent(
                case_id=case.id,
                project_id=project_id,
                sequence=case.revision,
                resolution=payload.resolution,
                reviewer_id=user_id,
                review_note=payload.review_note,
                snapshot={
                    "feedback": current["feedback"],
                    "pair": current["pair"],
                    "previous_revision": current["revision"],
                    "algorithm_version": "feedback_hybrid_v1"
                    if current["pair"].get("detection_source") == "LLM"
                    else ALGORITHM_VERSION,
                },
                excluded_feedback_id=excluded.id if excluded else None,
                kept_feedback_id=kept.id if kept else None,
            )
            self.session.add(event)
            self.session.flush()
            if excluded:
                self.session.add(
                    FeedbackExclusion(
                        feedback_id=excluded.id, project_id=project_id, event_id=event.id
                    )
                )
            self.session.commit()
            return self.inspect(project_id, payload.feedback_a_id, payload.feedback_b_id, user_id)
        except DBAPIError as exc:
            self.session.rollback()
            if getattr(exc.orig, "sqlstate", None) in {"55P03", "40P01", "23505"}:
                current = self.inspect(
                    project_id, payload.feedback_a_id, payload.feedback_b_id, user_id
                )
                raise ConflictReviewError(
                    "Conflict review is busy; reload before retrying",
                    {"reason": "busy", "current": current},
                ) from exc
            raise
        except Exception:
            self.session.rollback()
            raise
