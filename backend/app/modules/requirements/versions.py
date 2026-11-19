"""Version writes are owned by the caller transaction, under the subject row lock."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import (
    InvalidStateTransition,
    NotFoundError,
    RequirementPreconditionRequired,
    RequirementVersionConflict,
)
from app.db.models import AnalysisRun, NeedRequirementLink, Requirement, RequirementVersion
from app.db.models.enums import AnalysisType
from app.modules.requirements.validation_snapshot import FINGERPRINT_VERSION, content_fingerprint

SCHEMA_VERSION = "requirement_version_snapshot_v1"
TRACKED_FIELDS = (
    "title",
    "description",
    "type",
    "source_type",
    "source_reference",
    "additional_context",
)


def snapshot(requirement, need_ids=None):
    data = {key: getattr(requirement, key) for key in TRACKED_FIELDS}
    data["type"] = requirement.type.value
    data["source_type"] = requirement.source_type.value
    data["source_need_ids"] = sorted(
        str(value)
        for value in (
            need_ids if need_ids is not None else [link.need_id for link in requirement.need_links]
        )
    )
    data["generated_by"] = requirement.generated_by.value
    data["confidence"] = str(requirement.confidence) if requirement.confidence is not None else None
    data["source_analysis_run_id"] = (
        str(requirement.source_analysis_run_id) if requirement.source_analysis_run_id else None
    )
    return data


def document_hash(data):
    values = {key: data[key] for key in (*TRACKED_FIELDS, "source_need_ids")}
    return hashlib.sha256(
        json.dumps(values, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def binding(head):
    return (
        {
            "id": str(head.id),
            "version_number": head.version_number,
            "content_hash": head.content_hash,
            "binding": "EXACT_SNAPSHOT",
        }
        if head
        else {
            "id": None,
            "version_number": None,
            "content_hash": None,
            "binding": "UNVERSIONED_AT_CAPTURE",
        }
    )


def attach(requirement, head):
    requirement._version_head = head
    requirement.current_version_id = head.id if head else None
    requirement.current_version_number = head.version_number if head else None
    requirement.recorded_edit_count = head.version_number - 1 if head else None
    requirement.version_history_status = (
        "INCONSISTENT"
        if head and head.content_hash != document_hash(snapshot(requirement))
        else "RECORDED"
        if head
        else "NOT_RECORDED"
    )
    return requirement


def head_for(session, requirement):
    return session.scalar(
        select(RequirementVersion)
        .where(
            RequirementVersion.requirement_id == requirement.id,
            RequirementVersion.project_id == requirement.project_id,
        )
        .order_by(RequirementVersion.version_number.desc())
        .limit(1)
    )


def ensure_consistent(requirement, head, data):
    if head and head.content_hash != document_hash(data):
        raise InvalidStateTransition("Requirement version history differs from current content")


def etag(requirement, data=None):
    data = data if data is not None else snapshot(requirement)
    number = getattr(requirement, "current_version_number", None)
    marker = f"v{number}" if number else "unversioned"
    return f'"req-{requirement.id}-{marker}-{document_hash(data)}"'


def check_precondition(requirement, token, *, required=False):
    if token is None:
        if required:
            raise RequirementPreconditionRequired(
                "Read the requirement and send its If-Match token"
            )
        return
    if token != etag(requirement):
        raise RequirementVersionConflict("Requirement content changed; reload before saving")


def append_version(
    session: Session,
    requirement,
    kind,
    *,
    actor_id=None,
    initiated_by=None,
    run_id=None,
    need_ids=None,
    changed_fields=None,
):
    # Initial creation or callers holding FOR UPDATE on this Requirement only.
    if kind == "AI_GENERATION" and run_id is None:
        raise InvalidStateTransition("AI creation requires verified Generation run provenance")
    head = head_for(session, requirement)
    if need_ids is None:
        need_ids = list(
            session.scalars(
                select(NeedRequirementLink.need_id).where(
                    NeedRequirementLink.requirement_id == requirement.id
                )
            )
        )
    data = snapshot(requirement, need_ids)
    source_run = requirement.source_analysis_run_id
    for identifier in {value for value in (source_run, run_id) if value is not None}:
        run = session.get(AnalysisRun, identifier)
        if run is None or run.project_id != requirement.project_id:
            raise InvalidStateTransition("Version provenance must belong to the same project")
        if run_id == identifier and run.analysis_type is not AnalysisType.REQUIREMENT_GENERATION:
            raise InvalidStateTransition("AI creation provenance must be a generation run")
    row = RequirementVersion(
        project_id=requirement.project_id,
        requirement_id=requirement.id,
        version_number=(head.version_number if head else 0) + 1,
        snapshot_schema_version=SCHEMA_VERSION,
        content_snapshot=deepcopy(data),
        content_hash=document_hash(data),
        validation_fingerprint=content_fingerprint(data),
        validation_fingerprint_version=FINGERPRINT_VERSION,
        change_kind=kind,
        actor_type="AI"
        if kind == "AI_GENERATION"
        else "SYSTEM"
        if kind == "LEGACY_CAPTURE"
        else "HUMAN",
        actor_user_id=actor_id,
        initiated_by_user_id=initiated_by,
        change_analysis_run_id=run_id,
        proposal_source_analysis_run_id=source_run,
        changed_fields=list(changed_fields or []),
        recorded_at=datetime.now(UTC),
    )
    session.add(row)
    session.flush()
    attach(requirement, row)
    return row


def capture_legacy(session, requirement, initiated_by):
    head = head_for(session, requirement)
    ensure_consistent(requirement, head, snapshot(requirement))
    return head or append_version(session, requirement, "LEGACY_CAPTURE", initiated_by=initiated_by)


def read_statement(statement):
    """Same SQL/MVCC snapshot for live content and immutable head; no FK cycle/counter."""
    latest = (
        select(RequirementVersion.id)
        .where(RequirementVersion.requirement_id == Requirement.id)
        .order_by(RequirementVersion.version_number.desc())
        .limit(1)
        .correlate(Requirement)
        .scalar_subquery()
    )
    return (
        statement.add_columns(RequirementVersion)
        .outerjoin(RequirementVersion, RequirementVersion.id == latest)
        .execution_options(populate_existing=True)
    )


def get_version(session, requirement, number):
    row = session.scalar(
        select(RequirementVersion).where(
            RequirementVersion.requirement_id == requirement.id,
            RequirementVersion.project_id == requirement.project_id,
            RequirementVersion.version_number == number,
        )
    )
    if row is None:
        raise NotFoundError("Requirement version not found")
    return row


def list_versions(session, requirement, page, page_size):
    query = select(RequirementVersion).where(
        RequirementVersion.requirement_id == requirement.id,
        RequirementVersion.project_id == requirement.project_id,
    )
    count = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(RequirementVersion.version_number.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(rows), count


def valid_run_binding(session, requirement, run):
    value = (run.input_snapshot or {}).get("requirement_version")
    if value is None:
        return True  # Existing complete-context AUD-001 fallback; no historical rewrites.
    if not isinstance(value, dict):
        return False
    if value == binding(None):
        return True
    try:
        row = session.get(RequirementVersion, UUID(value["id"]))
        evaluated = run.input_snapshot["context"]["requirement"]
        return bool(
            row
            and row.requirement_id == requirement.id
            and row.project_id == requirement.project_id
            and binding(row) == value
            and row.validation_fingerprint == content_fingerprint(evaluated)
        )
    except (KeyError, ValueError, TypeError):
        return False
