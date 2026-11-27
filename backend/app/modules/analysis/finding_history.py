"""Conservative equivalence evidence, never automatic suppression of a new finding."""

import hashlib
import json

from sqlalchemy import select

from app.db.models import Feedback, FeedbackNeedLink, NeedRequirementLink


def capture_evaluation(session, finding, subject):
    fields = ("title", "description", "status", "updated_at")
    if finding.requirement_id:
        fields += ("type", "source_type", "source_reference", "additional_context")
    data = {
        "policy": "consistency_equivalence_v1",
        "project_id": str(finding.project_id),
        "finding_type": finding.finding_type.value,
        "subject_id": str(subject.id),
        "subject": {
            key: str(getattr(subject, key)) if getattr(subject, key) is not None else None
            for key in fields
        },
        "links": sorted(
            (str(link.need_id), str(link.requirement_id))
            for link in session.scalars(
                select(NeedRequirementLink).where(
                    NeedRequirementLink.need_id == finding.need_id
                    if finding.need_id
                    else NeedRequirementLink.requirement_id == finding.requirement_id
                )
            )
        ),
        "feedback": [],
    }
    if finding.need_id:
        rows = session.scalars(
            select(Feedback)
            .join(FeedbackNeedLink, FeedbackNeedLink.feedback_id == Feedback.id)
            .where(
                FeedbackNeedLink.need_id == finding.need_id,
                Feedback.project_id == finding.project_id,
            )
            .order_by(Feedback.id)
        ).unique()
        data["feedback"] = [
            {
                "id": str(row.id),
                "content": row.content,
                "status": row.status.value,
                "context": row.context,
                "source": row.source,
                "notes": row.notes,
                "source_metadata": row.source_metadata,
                "user_segment": row.user_segment,
                "updated_at": str(row.updated_at),
                "excluded": row.exclusion is not None,
            }
            for row in rows
        ]
    finding.evaluation_snapshot = data
    finding.evaluation_fingerprint = hashlib.sha256(
        json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def attach_history(findings):
    """Caller has project-authorized these rows. Legacy NULL snapshots never imply equivalence."""
    groups = {}
    for row in findings:
        if row.evaluation_fingerprint and row.status.value == "DISMISSED":
            groups.setdefault(row.evaluation_fingerprint, []).append(row)
    for row in findings:
        row.related_dismissals = [
            {
                "id": old.id,
                "analysis_run_id": old.analysis_run_id,
                "resolution_note": old.resolution_note,
                "resolved_by_id": old.resolved_by_id,
                "resolved_at": old.resolved_at,
            }
            for old in groups.get(row.evaluation_fingerprint, [])
            if old.id != row.id
            and old.project_id == row.project_id
            and (old.need_id, old.requirement_id, old.finding_type)
            == (row.need_id, row.requirement_id, row.finding_type)
            and (old.created_at, old.id.int) < (row.created_at, row.id.int)
        ]
    return findings
