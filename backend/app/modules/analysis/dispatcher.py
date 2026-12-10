from __future__ import annotations

import asyncio
import logging
import time
from copy import deepcopy
from datetime import UTC, datetime
from decimal import Decimal
from difflib import SequenceMatcher
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.ai.client import AIClient
from app.ai.schemas.requirement_validation import ValidationIssue
from app.core.exceptions import (
    AIOutputValidationError,
    CrossProjectReferenceError,
    InvalidStateTransition,
)
from app.db.models import (
    AnalysisRun,
    ConsistencyFinding,
    Feedback,
    FeedbackNeedLink,
    FeedbackSimilarityLink,
    NeedRequirementLink,
    Project,
    Requirement,
    RequirementIssue,
    UserNeed,
    ValidationEvidenceLink,
)
from app.db.models.enums import (
    AnalysisStatus,
    AnalysisType,
    ConsistencyFindingType,
    FeedbackStatus,
    GeneratedByType,
    IssueSeverity,
    IssueStatus,
    RequirementStatus,
    UserNeedStatus,
    ValidationEvidenceOrigin,
)
from app.modules.analysis.input_guards import active_project, ensure_no_requirements, lock_inputs
from app.modules.analysis.leases import AnalysisLeases, LeaseLost, stage_run_data
from app.modules.analysis.need_matching.pipeline import (
    MatchingPublication,
    load_matching_input,
    verify_analysis_output,
)
from app.modules.analysis.need_matching.policy import feedback_snapshot
from app.modules.analysis.validation_evidence import (
    RETRIEVAL_ALGORITHM_VERSION,
    RETRIEVAL_METHOD,
    retrieve_validation_evidence,
)
from app.modules.feedback.eligibility import assert_eligible, live_feedback_links
from app.modules.requirements import versions
from app.modules.requirements.repository import RequirementRepository
from app.modules.requirements.service import RequirementService
from app.modules.requirements.validation_snapshot import FINGERPRINT_VERSION, content_fingerprint

logger = logging.getLogger(__name__)


class AnalysisDispatcher:
    """Execute analysis with atomic claims, renewable leases, and fenced publication."""

    def __init__(self, session_factory: sessionmaker[Session], ai_client: AIClient) -> None:
        self.session_factory = session_factory
        self.ai_client = ai_client
        self.leases = AnalysisLeases(session_factory)

    async def _heartbeat(self, run_id, token, owner, lost):
        while True:
            await asyncio.sleep(min(self.leases.lease_seconds / 3, 30))
            try:
                renewed = await asyncio.to_thread(self.leases.renew, run_id, token)
            except SQLAlchemyError:
                logger.warning("analysis_heartbeat_failed run_id=%s", run_id)
                continue
            if not renewed:
                lost.set()
                owner.cancel()
                return

    async def dispatch(self, run_id: UUID) -> None:
        token = await asyncio.to_thread(self.leases.claim, run_id)
        if token is None:
            return
        started = time.perf_counter()
        lost = asyncio.Event()
        owner = asyncio.current_task()
        heartbeat = asyncio.create_task(self._heartbeat(run_id, token, owner, lost))
        try:
            with self.session_factory() as session:
                run = session.get(AnalysisRun, run_id)
                if (
                    run is None
                    or run.status is not AnalysisStatus.RUNNING
                    or run.attempt_count != token
                ):
                    return
                try:
                    if run.analysis_type is AnalysisType.FEEDBACK_ANALYSIS:
                        await self._analyze_feedback(session, run)
                    elif run.analysis_type is AnalysisType.REQUIREMENT_GENERATION:
                        await self._generate_requirements(session, run)
                    elif run.analysis_type is AnalysisType.REQUIREMENT_VALIDATION:
                        await self._validate_requirement(session, run)
                    elif run.analysis_type is AnalysisType.CONSISTENCY_CHECK:
                        await self._check_consistency(session, run)
                    else:
                        raise ValueError(f"Unsupported analysis type: {run.analysis_type}")
                    # Flush artifacts tentatively, then fence ownership in the same transaction.
                    # Any lost lease rolls back artifacts, snapshots and issue reconciliation.
                    session.flush()
                    now = self.leases.now(session)
                    if not self.leases.owned_update(
                        session,
                        run_id,
                        token,
                        status=AnalysisStatus.COMPLETED,
                        completed_at=now,
                        heartbeat_at=now,
                        input_snapshot=run.input_snapshot,
                        output_json=run.output_json,
                    ):
                        raise LeaseLost("Worker no longer owns this analysis attempt")
                    session.commit()
                    logger.info(
                        "analysis_completed analysis_run_id=%s attempt=%s operation=%s model=%s "
                        "duration_ms=%.2f status=COMPLETED",
                        run_id,
                        token,
                        run.analysis_type,
                        run.model,
                        (time.perf_counter() - started) * 1000,
                    )
                except asyncio.CancelledError:
                    session.rollback()
                    if lost.is_set():
                        return
                    await asyncio.to_thread(
                        self.leases.fail,
                        run_id,
                        token,
                        "WORKER_STOPPED",
                        "Worker stopped before commit",
                    )
                    raise
                except LeaseLost:
                    session.rollback()
                    logger.warning("analysis_ownership_lost run_id=%s attempt=%s", run_id, token)
                except Exception as exc:
                    session.rollback()
                    await asyncio.to_thread(
                        self.leases.fail,
                        run_id,
                        token,
                        type(exc).__name__.upper(),
                        f"{type(exc).__name__}: {exc}",
                        isinstance(exc, InvalidStateTransition),
                    )
                    logger.exception("analysis_failed analysis_run_id=%s", run_id)
        finally:
            heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)

    async def _analyze_feedback(self, session: Session, run: AnalysisRun) -> None:
        context, policy = load_matching_input(run)
        feedback_ids = [UUID(item) for item in (run.input_snapshot or {})["feedback_ids"]]
        active_project(session, run.project_id)
        items = lock_inputs(session, Feedback, feedback_ids)
        assert_eligible(session, feedback_ids)
        by_id = {item.id: item for item in items}
        expected = {UUID(item["id"]): item for item in context["feedback"]}
        if set(by_id) != set(feedback_ids) or set(expected) != set(feedback_ids):
            raise InvalidStateTransition("Analysis feedback snapshot is incomplete")
        if any(
            item.project_id != run.project_id
            or item.status is not FeedbackStatus.NEW
            or feedback_snapshot(item) != expected[item.id]
            for item in items
        ):
            raise InvalidStateTransition(
                "Analysis requires unchanged new feedback in the same project"
            )
        project_need_ids = set(
            session.scalars(select(UserNeed.id).where(UserNeed.project_id == run.project_id))
        )
        eligible_ids = {UUID(item["id"]) for item in context["existing_needs"]}
        batch_size = max(1, int((run.input_snapshot or {}).get("batch_size", 10)))
        outputs = []
        for start in range(0, len(feedback_ids), batch_size):
            batch_ids = feedback_ids[start : start + batch_size]
            # Provider adapters get fresh dictionaries, never the stored snapshot.
            batch_context = deepcopy(context)
            batch_context["feedback"] = [deepcopy(expected[identifier]) for identifier in batch_ids]
            output = await self.ai_client.analyze_feedback(batch_context)
            outputs.append((output, batch_ids))
        verify_analysis_output(outputs, set(feedback_ids), eligible_ids, project_need_ids)
        proposals, mappings = MatchingPublication(session, run, context, policy).apply(outputs)
        feedback_results = [item for output, _ in outputs for item in output.feedback_results]
        for classification in feedback_results:
            item = by_id[classification.feedback_id]
            item.category, item.is_noise = classification.category, classification.is_noise
            item.status = FeedbackStatus.ANALYZED
        self._persist_similarity(session, run, items, feedback_results)
        session.flush()
        links = {
            (link.feedback_id, link.need_id): link
            for link in session.scalars(
                select(FeedbackNeedLink).where(FeedbackNeedLink.feedback_id.in_(feedback_ids))
            )
        }
        for mapping in mappings:
            if mapping.get("need_id"):
                link = links[(UUID(mapping["feedback_id"]), UUID(mapping["need_id"]))]
                mapping["linked_at"] = link.created_at.isoformat()
        stage_run_data(
            run,
            "output_json",
            {
                "feedback_results": [item.model_dump(mode="json") for item in feedback_results],
                "candidate_needs": [
                    item.model_dump(mode="json")
                    for output, _ in outputs
                    for item in output.candidate_needs
                ],
                # Do not mislabel pending proposals as NO_NEED in legacy consumers.
                "feedback_mappings": mappings,
                "matching_review_required": sum(
                    row.status == "PENDING_REVIEW" for row in proposals
                ),
                "matching_summary": {
                    "processed_feedback_count": len(feedback_ids),
                    "pending_proposal_count": sum(
                        row.status == "PENDING_REVIEW" for row in proposals
                    ),
                    "pending_feedback_count": len(
                        {row.feedback_id for row in proposals if row.status == "PENDING_REVIEW"}
                    ),
                    "linked_existing_feedback_count": len(
                        {row.feedback_id for row in proposals if row.resolution == "LINK_EXISTING"}
                    ),
                    "created_need_count": len(
                        {row.final_need_id for row in proposals if row.resolution == "CREATE_NEW"}
                    ),
                    "no_need_feedback_count": len(
                        {row.feedback_id for row in proposals if row.status == "NO_NEED"}
                    ),
                },
                "matching_proposals": [
                    {
                        "id": str(row.id),
                        "feedback_id": str(row.feedback_id),
                        "decision": row.match_decision,
                        "status": row.status,
                        "reason": row.reason,
                        "matching_score": str(row.matching_score)
                        if row.matching_score is not None
                        else None,
                        "proposed_need_id": str(row.proposed_need_id)
                        if row.proposed_need_id
                        else None,
                    }
                    for row in proposals
                ],
            },
        )

    async def _generate_requirements(self, session: Session, run: AnalysisRun) -> None:
        need_ids = [UUID(item) for item in (run.input_snapshot or {})["need_ids"]]
        locked_needs = lock_inputs(session, UserNeed, need_ids)
        if len(locked_needs) != len(need_ids) or any(
            need.project_id != run.project_id or need.status is not UserNeedStatus.CONFIRMED
            for need in locked_needs
        ):
            raise InvalidStateTransition("Generation requires confirmed needs in the same project")
        ensure_no_requirements(session, need_ids)
        project = active_project(session, run.project_id)
        needs = list(
            session.scalars(
                select(UserNeed)
                .where(UserNeed.id.in_(need_ids))
                .options(
                    selectinload(UserNeed.feedback_links).selectinload(FeedbackNeedLink.feedback)
                )
            )
        )
        existing_requirements = list(
            session.scalars(select(Requirement).where(Requirement.project_id == run.project_id))
        )
        context = {
            "project": self._project_data(project),
            "needs": [self._need_data(need, include_feedback=True) for need in needs],
            "existing_requirements": [
                self._requirement_data(requirement) for requirement in existing_requirements
            ],
        }
        stage_run_data(run, "input_snapshot", {**(run.input_snapshot or {}), "context": context})
        output = await self.ai_client.generate_requirements(context)
        allowed_ids = set(need_ids)
        service = RequirementService(session)
        for candidate in output.requirements:
            if not set(candidate.source_need_ids).issubset(allowed_ids):
                raise AIOutputValidationError("AI requirement references an unknown user need")
            service.create_candidate(
                run.project_id,
                candidate.title,
                candidate.description,
                candidate.type,
                candidate.source_need_ids,
                GeneratedByType.AI,
                Decimal(str(candidate.confidence)) if candidate.confidence is not None else None,
                source_analysis_run_id=run.id,
                initiated_by=run.created_by_id,
            )
        stage_run_data(run, "output_json", output.model_dump(mode="json"))

    async def _validate_requirement(self, session: Session, run: AnalysisRun) -> None:
        requirement_id = UUID((run.input_snapshot or {})["requirement_id"])
        requirement = RequirementRepository(session).get(requirement_id, with_traceability=True)
        if requirement is None or requirement.project_id != run.project_id:
            raise CrossProjectReferenceError("Requirement does not belong to the analysis project")
        versions.ensure_consistent(
            requirement, getattr(requirement, "_version_head", None), versions.snapshot(requirement)
        )
        version_binding = versions.binding(getattr(requirement, "_version_head", None))
        project = session.get(Project, run.project_id)
        needs = sorted(
            (link.need for link in requirement.need_links), key=lambda item: str(item.id)
        )
        grouping_links = [
            feedback_link
            for need in needs
            for feedback_link in sorted(
                live_feedback_links(need.feedback_links),
                key=lambda item: (item.created_at, str(item.feedback_id)),
            )
        ]
        candidates = retrieve_validation_evidence(
            session,
            run.project_id,
            requirement,
            needs,
            int((run.input_snapshot or {}).get("validation_evidence_candidate_limit", 10)),
        )
        if any(link.feedback.project_id != run.project_id for link in grouping_links) or any(
            candidate.feedback.project_id != run.project_id for candidate in candidates
        ):
            raise CrossProjectReferenceError(
                "Validation evidence must belong to the analysis project"
            )
        grouping_evidence = [
            {
                "feedback_id": str(link.feedback.id),
                "user_need_id": str(link.need.id),
                "content": link.feedback.content,
                "status": link.feedback.status.value,
                "source": link.feedback.source,
                "feedback_date": (
                    link.feedback.feedback_date.isoformat() if link.feedback.feedback_date else None
                ),
                "linked_at": link.created_at.isoformat(),
                "relevance_score": (
                    str(link.relevance_score) if link.relevance_score is not None else None
                ),
            }
            for link in grouping_links
        ]
        validation_candidates = [
            {
                "feedback_id": str(candidate.feedback.id),
                "content": candidate.feedback.content,
                "status": candidate.feedback.status.value,
                "source": candidate.feedback.source,
                "feedback_date": (
                    candidate.feedback.feedback_date.isoformat()
                    if candidate.feedback.feedback_date
                    else None
                ),
                "retrieval_method": RETRIEVAL_METHOD,
                "retrieval_rank": candidate.retrieval_rank,
                "retrieval_score": str(candidate.retrieval_score),
                "character_similarity_score": str(candidate.character_similarity_score),
            }
            for candidate in candidates
        ]
        grouping_feedback = {link.feedback.id: link.feedback for link in grouping_links}
        candidate_feedback = {candidate.feedback.id: candidate.feedback for candidate in candidates}
        feedback = {**grouping_feedback, **candidate_feedback}
        existing = list(
            session.scalars(
                select(Requirement).where(
                    Requirement.project_id == run.project_id,
                    Requirement.id != requirement.id,
                    Requirement.status != RequirementStatus.ARCHIVED,
                )
            )
        )
        context = {
            "project": self._project_data(project),
            "requirement": self._requirement_data(requirement),
            "needs": [self._need_data(need) for need in needs],
            "feedback": [self._feedback_data(item) for item in feedback.values()],
            "grouping_evidence": grouping_evidence,
            "validation_evidence_candidates": validation_candidates,
            "existing_requirements": [self._requirement_data(item) for item in existing],
        }
        stage_run_data(
            run,
            "input_snapshot",
            {
                **(run.input_snapshot or {}),
                "retrieval_algorithm_version": RETRIEVAL_ALGORITHM_VERSION,
                "source_citations": self._source_citations(session, run.project_id, feedback),
                "requirement_content_fingerprint": {
                    "version": FINGERPRINT_VERSION,
                    "sha256": content_fingerprint(context["requirement"]),
                },
                "requirement_version": version_binding,
                "validation_context_captured_at": datetime.now(UTC).isoformat(),
                "validation_evidence_candidate_limit": int(
                    (run.input_snapshot or {}).get("validation_evidence_candidate_limit", 10)
                ),
                "context": context,
            },
        )
        for link in grouping_links:
            session.add(
                ValidationEvidenceLink(
                    analysis_run_id=run.id,
                    requirement_id=requirement.id,
                    user_need_id=link.need.id,
                    feedback_id=link.feedback.id,
                    evidence_origin=ValidationEvidenceOrigin.GROUPING_EVIDENCE,
                )
            )
        for candidate in candidates:
            session.add(
                ValidationEvidenceLink(
                    analysis_run_id=run.id,
                    requirement_id=requirement.id,
                    feedback_id=candidate.feedback.id,
                    evidence_origin=ValidationEvidenceOrigin.VALIDATION_EVIDENCE,
                    retrieval_method=RETRIEVAL_METHOD,
                    retrieval_rank=candidate.retrieval_rank,
                    retrieval_score=candidate.retrieval_score,
                    character_similarity_score=candidate.character_similarity_score,
                )
            )
        output = await self.ai_client.validate_requirement(context)
        allowed_feedback_ids = set(grouping_feedback) | set(candidate_feedback)
        assessments_by_id = {}
        for assessment in output.evidence_assessments:
            if assessment.feedback_id not in allowed_feedback_ids:
                raise AIOutputValidationError(
                    "AI returned a feedback id outside the validation evidence allowlist"
                )
            if assessment.feedback_id in assessments_by_id:
                raise AIOutputValidationError(
                    "AI returned duplicate validation evidence feedback ids"
                )
            assessments_by_id[assessment.feedback_id] = assessment
        if set(assessments_by_id) != allowed_feedback_ids:
            raise AIOutputValidationError(
                "AI must classify every grouping and validation evidence feedback id"
            )
        if RequirementRepository(session).lock_validation_publication(requirement.id) is None:
            raise AIOutputValidationError("The validated requirement no longer exists")
        session.flush()
        persisted_links = list(
            session.scalars(
                select(ValidationEvidenceLink).where(
                    ValidationEvidenceLink.analysis_run_id == run.id
                )
            )
        )
        for link in persisted_links:
            assessment = assessments_by_id[link.feedback_id]
            link.validation_relation = assessment.relation
            link.validation_rationale = assessment.rationale
        self._reconcile_issues(session, requirement.id, run.id, output.issues)
        stage_run_data(run, "output_json", output.model_dump(mode="json"))

    @staticmethod
    def _reconcile_issues(
        session: Session,
        requirement_id: UUID,
        analysis_run_id: UUID,
        findings: list[ValidationIssue],
    ) -> None:
        existing = list(
            session.scalars(
                select(RequirementIssue).where(
                    RequirementIssue.requirement_id == requirement_id,
                    RequirementIssue.status == IssueStatus.OPEN,
                )
            )
        )
        finding_keys = {(finding.type, finding.reason.strip()) for finding in findings}
        existing_by_key = {
            (issue.issue_type, issue.description.strip()): issue for issue in existing
        }
        for issue in existing:
            if (issue.issue_type, issue.description.strip()) not in finding_keys:
                issue.status = IssueStatus.RESOLVED
        for finding in findings:
            key = (finding.type, finding.reason.strip())
            confidence = (
                Decimal(str(finding.confidence)) if finding.confidence is not None else None
            )
            existing_issue = existing_by_key.get(key)
            if existing_issue is not None:
                # An open issue represents the current validation result. Refresh its
                # AI-derived fields and provenance when the same issue appears again.
                existing_issue.severity = finding.severity
                existing_issue.evidence = finding.problematic_text
                existing_issue.suggestion = finding.suggestion
                existing_issue.suggested_change = finding.suggested_change
                existing_issue.suggested_requirement = finding.suggested_requirement
                existing_issue.confidence = confidence
                existing_issue.source_analysis_run_id = analysis_run_id
                continue
            session.add(
                RequirementIssue(
                    requirement_id=requirement_id,
                    issue_type=finding.type,
                    severity=finding.severity,
                    description=finding.reason.strip(),
                    evidence=finding.problematic_text,
                    suggestion=finding.suggestion,
                    suggested_change=finding.suggested_change,
                    suggested_requirement=finding.suggested_requirement,
                    confidence=confidence,
                    status=IssueStatus.OPEN,
                    source_analysis_run_id=analysis_run_id,
                )
            )

    @staticmethod
    def _persist_similarity(
        session: Session, run: AnalysisRun, items: list[Feedback], feedback_results: list
    ) -> None:
        scores: dict[tuple[UUID, UUID], Decimal] = {}
        for result in feedback_results:
            for other_id in result.similar_feedback_ids:
                low, high = sorted((result.feedback_id, other_id), key=str)
                scores[(low, high)] = Decimal("1")
        for index, left in enumerate(items):
            for right in items[index + 1 :]:
                score = Decimal(
                    str(
                        round(
                            SequenceMatcher(
                                None, left.content.lower(), right.content.lower()
                            ).ratio(),
                            4,
                        )
                    )
                )
                if score >= Decimal("0.85"):
                    low, high = sorted((left.id, right.id), key=str)
                    scores[(low, high)] = max(scores.get((low, high), Decimal("0")), score)
        for (low, high), score in scores.items():
            link = session.get(FeedbackSimilarityLink, (low, high))
            if link is None:
                session.add(
                    FeedbackSimilarityLink(
                        feedback_low_id=low,
                        feedback_high_id=high,
                        score=score,
                        analysis_run_id=run.id,
                    )
                )
            elif score > link.score:
                link.score = score
                link.analysis_run_id = run.id

    @staticmethod
    async def _check_consistency(session: Session, run: AnalysisRun) -> None:
        from app.modules.analysis.finding_history import capture_evaluation

        existing_open = list(
            session.scalars(
                select(ConsistencyFinding)
                .where(
                    ConsistencyFinding.project_id == run.project_id,
                    ConsistencyFinding.status == IssueStatus.OPEN,
                )
                .order_by(ConsistencyFinding.id)
                .with_for_update()
            )
        )
        for finding in existing_open:
            finding.status = IssueStatus.RESOLVED
            finding.resolved_at = datetime.now(UTC)

        needs = list(
            session.scalars(
                select(UserNeed).where(
                    UserNeed.project_id == run.project_id,
                    UserNeed.status == UserNeedStatus.CONFIRMED,
                )
            )
        )
        requirements = list(
            session.scalars(
                select(Requirement).where(
                    Requirement.project_id == run.project_id,
                    Requirement.status != RequirementStatus.ARCHIVED,
                )
            )
        )
        linked_need_ids = set(session.scalars(select(NeedRequirementLink.need_id)))
        findings: list[ConsistencyFinding] = []
        for need in needs:
            if need.id not in linked_need_ids:
                findings.append(
                    ConsistencyFinding(
                        project_id=run.project_id,
                        analysis_run_id=run.id,
                        need_id=need.id,
                        finding_type=ConsistencyFindingType.UNCOVERED_NEED,
                        severity=IssueSeverity.MEDIUM,
                        description=f"Confirmed need is not covered: {need.title}",
                        suggestion="Create or link a requirement for this need.",
                    )
                )
        for requirement in requirements:
            linked = session.scalar(
                select(NeedRequirementLink).where(
                    NeedRequirementLink.requirement_id == requirement.id
                )
            )
            from app.db.models import RequirementDocumentCitation, SourceDocument

            verified = session.scalar(
                select(RequirementDocumentCitation.id)
                .join(SourceDocument)
                .where(
                    RequirementDocumentCitation.requirement_id == requirement.id,
                    RequirementDocumentCitation.project_id == run.project_id,
                    SourceDocument.status == "AVAILABLE",
                )
                .limit(1)
            )
            if linked is None and verified is None:
                findings.append(
                    ConsistencyFinding(
                        project_id=run.project_id,
                        analysis_run_id=run.id,
                        requirement_id=requirement.id,
                        finding_type=ConsistencyFindingType.REQUIREMENT_WITHOUT_EVIDENCE,
                        severity=IssueSeverity.MEDIUM,
                        description=f"Requirement has no traceable evidence: {requirement.title}",
                        suggestion="Link a confirmed need or upload a verifiable source document.",
                    )
                )
        subjects = {item.id: item for item in [*needs, *requirements]}
        for finding in findings:
            finding.created_at = datetime.now(UTC)
            capture_evaluation(
                session, finding, subjects[finding.need_id or finding.requirement_id]
            )
        session.add_all(findings)
        session.flush()
        stage_run_data(
            run,
            "output_json",
            {
                "finding_count": len(findings),
                "finding_ids": [str(item.id) for item in findings],
            },
        )

    @staticmethod
    def _source_citations(session, project_id, feedback):
        from app.modules.documents.service import DocumentService

        documents = DocumentService(session)
        return [
            citation
            for identifier in sorted(feedback, key=str)
            if (citation := documents.feedback_citation(project_id, identifier))
        ]

    @staticmethod
    def _project_data(project: Project | None) -> dict[str, Any]:
        if project is None:
            return {}
        return {
            "id": str(project.id),
            "name": project.name,
            "description": project.description,
            "goal": project.goal,
            "target_users": project.target_users,
            "platform": project.platform,
        }

    @staticmethod
    def _feedback_data(item: Feedback) -> dict[str, Any]:
        return {
            "id": str(item.id),
            "content": item.content,
            "source": item.source,
            "source_metadata": item.source_metadata,
            "feedback_date": item.feedback_date.isoformat() if item.feedback_date else None,
        }

    @staticmethod
    def _need_data(need: UserNeed, include_feedback: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": str(need.id),
            "title": need.title,
            "description": need.description,
            "status": need.status.value,
        }
        if include_feedback:
            data["feedback"] = [
                AnalysisDispatcher._feedback_data(link.feedback)
                for link in live_feedback_links(need.feedback_links)
            ]
        return data

    @staticmethod
    def _requirement_data(requirement: Requirement) -> dict[str, Any]:
        return {
            "id": str(requirement.id),
            "title": requirement.title,
            "description": requirement.description,
            "type": requirement.type.value,
            "status": requirement.status.value,
        }
