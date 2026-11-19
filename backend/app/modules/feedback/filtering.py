"""Read-only ingestion filters; preserve the legacy feedback_date API contract."""

from datetime import UTC, datetime

from sqlalchemy import String, and_, cast, func, or_, select

from app.core.exceptions import InvalidDateRange
from app.db.models import Feedback, FeedbackImportBatch

# Python str.strip whitespace, for consistency with describe_origin, including legacy keys.
WHITESPACE = (
    " \t\n\r\v\f\x1c\x1d\x1e\x1f\x85\xa0\u1680\u2000\u2001\u2002\u2003"
    "\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
)


def utc_window(start: datetime | None, before: datetime | None):
    values = []
    for value in (start, before):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise InvalidDateRange("Ingestion boundaries require an explicit timezone offset")
        values.append(value.astimezone(UTC) if value is not None else None)
    if values[0] is not None and values[1] is not None and values[0] >= values[1]:
        raise InvalidDateRange("Start must precede the exclusive end boundary")
    return tuple(values)


def origin_expressions(session):
    """SQL equivalent of IMP-03 attribution, with exact original manifest membership."""
    sqlite = session.get_bind().dialect.name == "sqlite"
    identifier = cast(Feedback.id, String)
    if sqlite:
        identifier = func.printf(
            "%s-%s-%s-%s-%s",
            func.substr(identifier, 1, 8),
            func.substr(identifier, 9, 4),
            func.substr(identifier, 13, 4),
            func.substr(identifier, 17, 4),
            func.substr(identifier, 21, 12),
        )
        entries = func.json_each(FeedbackImportBatch.feedback_ids).table_valued("value")
    else:
        entries = (
            func.jsonb_array_elements_text(FeedbackImportBatch.feedback_ids)
            .table_valued("value")
            .render_derived()
        )
    matches = (
        select(func.count())
        .select_from(entries)
        .where(entries.c.value == identifier)
        .correlate(Feedback, FeedbackImportBatch)
        .scalar_subquery()
    )
    imported_at = (
        select(FeedbackImportBatch.created_at)
        .where(
            FeedbackImportBatch.id == Feedback.import_batch_id,
            FeedbackImportBatch.project_id == Feedback.project_id,
            FeedbackImportBatch.status == "ACTIVE",
            matches == 1,
        )
        .correlate(Feedback)
        .scalar_subquery()
    )
    key = func.coalesce(Feedback.public_submission_key, "")
    trimmed = func.trim(key, WHITESPACE) if sqlite else func.btrim(key, WHITESPACE)
    public_marker = or_(Feedback.public_form_id.is_not(None), func.length(trimmed) > 0)
    public = and_(Feedback.import_batch_id.is_(None), public_marker)
    manual = and_(
        Feedback.import_batch_id.is_(None), ~public_marker, Feedback.submitted_by_id.is_not(None)
    )
    file = imported_at.is_not(None)
    return func.coalesce(imported_at, Feedback.created_at), {
        "FILE_IMPORT": file,
        "PUBLIC_FORM": public,
        "MANUAL": manual,
        "UNKNOWN": ~or_(file, public, manual),
    }
