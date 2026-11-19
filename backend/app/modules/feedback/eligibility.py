"""Shared live-processing eligibility, independent of archived status and AI confidence."""

from sqlalchemy import exists, select

from app.core.exceptions import InvalidStateTransition
from app.db.models import Feedback, FeedbackExclusion
from app.modules.analysis.input_guards import lock_inputs


def eligible_feedback():
    return ~exists(
        select(FeedbackExclusion.feedback_id).where(
            FeedbackExclusion.feedback_id == Feedback.id,
        )
    )


def ensure_eligible(session, identifiers):
    # Lock before checking so new links cannot race a CON-02 exclusion transaction.
    items = lock_inputs(session, Feedback, identifiers)
    assert_eligible(session, identifiers)
    return items


def assert_eligible(session, identifiers):
    """Caller owns the Feedback row locks; preserve existing worker locking seams."""
    if (
        session.scalar(
            select(FeedbackExclusion.feedback_id)
            .where(
                FeedbackExclusion.feedback_id.in_(identifiers),
            )
            .limit(1)
        )
        is not None
    ):
        raise InvalidStateTransition("Excluded feedback cannot participate in new processing")


def live_feedback_links(links):
    return [link for link in links if link.feedback.exclusion is None]
