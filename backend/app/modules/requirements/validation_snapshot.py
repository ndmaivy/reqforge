"""Read validation input without substituting mutable entity data for historical input."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from app.db.models import AnalysisRun, Requirement, ValidationEvidenceLink
from app.db.models.enums import AnalysisStatus, AnalysisType, FeedbackStatus

FINGERPRINT_VERSION = "requirement_content_v1"
CONTENT_FIELDS = ("title", "description", "type")


def content_fingerprint(content: dict[str, Any]) -> str | None:
    # These are the Requirement content fields actually supplied to the validator.
    # Lifecycle/reviewer/timestamps are deliberately not part of content identity.
    if any(
        not isinstance(content.get(key), str) or not content[key].strip() for key in CONTENT_FIELDS
    ):
        return None
    canonical = json.dumps(
        {key: content[key] for key in CONTENT_FIELDS},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validation_is_current(
    requirement: Requirement,
    run: AnalysisRun | None,
    reopened_at: datetime | None = None,
) -> bool:
    if (
        run is None
        or run.status is not AnalysisStatus.COMPLETED
        or run.completed_at is None
        or run.analysis_type is not AnalysisType.REQUIREMENT_VALIDATION
        or run.project_id != requirement.project_id
    ):
        return False
    snapshot = run.input_snapshot or {}
    if not isinstance(snapshot, dict):
        return False
    context = snapshot.get("context")
    if not isinstance(context, dict) or snapshot.get("requirement_id") != str(requirement.id):
        return False
    evaluated = context.get("requirement")
    if not isinstance(evaluated, dict) or evaluated.get("id") != str(requirement.id):
        return False
    evaluated_hash = content_fingerprint(evaluated)
    if evaluated_hash is None:
        return False
    fingerprint = snapshot.get("requirement_content_fingerprint")
    # Legacy runs can be verified from their complete context. Never fall back to timestamps.
    if fingerprint is not None and fingerprint != {
        "version": FINGERPRINT_VERSION,
        "sha256": evaluated_hash,
    }:
        return False
    current_hash = content_fingerprint(
        {
            "title": requirement.title,
            "description": requirement.description,
            "type": requirement.type.value,
        }
    )
    if evaluated_hash != current_hash:
        return False
    # Reopen is an explicit request for a new review cycle, unlike metadata-only Approve.
    if reopened_at is not None:
        captured = snapshot.get("validation_context_captured_at")
        if captured is not None:
            try:
                evaluated_at = datetime.fromisoformat(captured)
            except (TypeError, ValueError):
                return False
        else:
            evaluated_at = run.started_at or run.created_at
        if evaluated_at is None or _as_utc(evaluated_at) <= _as_utc(reopened_at):
            return False
    return True


def evidence_snapshot(run: AnalysisRun, link: ValidationEvidenceLink) -> dict[str, Any]:
    snapshot = run.input_snapshot or {}
    context = snapshot.get("context") if isinstance(snapshot, dict) else None
    evidence = []
    if isinstance(context, dict):
        key = (
            "grouping_evidence"
            if link.evidence_origin.value == "GROUPING_EVIDENCE"
            else "validation_evidence_candidates"
        )
        evidence = context.get(key, [])
    matches = (
        [
            item
            for item in evidence
            if isinstance(item, dict)
            and item.get("feedback_id") == str(link.feedback_id)
            and isinstance(item.get("content"), str)
        ]
        if isinstance(evidence, list)
        else []
    )
    contents = {item["content"] for item in matches}
    if len(contents) != 1:
        return {"feedback_content": None, "feedback_status": None, "snapshot_available": False}
    status = matches[0].get("status")
    # Older contexts have content but no historical status. Do not borrow live status.
    return {
        "feedback_content": matches[0]["content"],
        "feedback_status": (
            status if isinstance(status, str) and status in set(FeedbackStatus) else None
        ),
        "snapshot_available": True,
    }


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
