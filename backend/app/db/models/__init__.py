"""Import all ORM models so Alembic can discover their metadata."""

from app.db.models.analysis_run import AnalysisRun
from app.db.models.consistency_finding import ConsistencyFinding
from app.db.models.feedback import Feedback
from app.db.models.feedback_conflict import (
    FeedbackConflictCase,
    FeedbackConflictReviewEvent,
    FeedbackExclusion,
)
from app.db.models.feedback_detection_run import FeedbackDetectionRun
from app.db.models.feedback_import_batch import FeedbackImportBatch
from app.db.models.feedback_matching_proposal import FeedbackMatchingProposal
from app.db.models.feedback_need_link import FeedbackNeedLink
from app.db.models.feedback_similarity_link import FeedbackSimilarityLink
from app.db.models.need_requirement_link import NeedRequirementLink
from app.db.models.project import Project
from app.db.models.project_member import ProjectMember
from app.db.models.public_feedback_form import PublicFeedbackForm
from app.db.models.requirement import Requirement
from app.db.models.requirement_baseline import RequirementBaseline
from app.db.models.requirement_issue import RequirementIssue
from app.db.models.requirement_version import RequirementVersion
from app.db.models.review_decision_event import ReviewDecisionEvent
from app.db.models.source_document import (
    RequirementDocumentCitation,
    SourceAnchor,
    SourceDocument,
)
from app.db.models.user import User
from app.db.models.user_need import UserNeed
from app.db.models.user_need_evidence_review import UserNeedEvidenceReview
from app.db.models.validation_evidence_link import ValidationEvidenceLink

__all__ = [
    "AnalysisRun",
    "ConsistencyFinding",
    "Feedback",
    "FeedbackDetectionRun",
    "FeedbackConflictCase",
    "FeedbackConflictReviewEvent",
    "FeedbackExclusion",
    "FeedbackImportBatch",
    "FeedbackMatchingProposal",
    "FeedbackNeedLink",
    "FeedbackSimilarityLink",
    "NeedRequirementLink",
    "Project",
    "ProjectMember",
    "PublicFeedbackForm",
    "Requirement",
    "RequirementBaseline",
    "RequirementIssue",
    "RequirementVersion",
    "ReviewDecisionEvent",
    "RequirementDocumentCitation",
    "SourceAnchor",
    "SourceDocument",
    "User",
    "UserNeed",
    "UserNeedEvidenceReview",
    "ValidationEvidenceLink",
]
