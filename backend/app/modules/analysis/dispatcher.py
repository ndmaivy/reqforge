from __future__ import annotations

import asyncio
import logging
import time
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
from app.modules.analysis.validation_evidence import (
    RETRIEVAL_ALGORITHM_VERSION,
    RETRIEVAL_METHOD,
    retrieve_validation_evidence,
)
from app.modules.needs.service import UserNeedService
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
        feedback_ids = [UUID(item) for item in (run.input_snapshot or {})["feedback_ids"]]
        project = active_project(session, run.project_id)
        found_items = lock_inputs(session, Feedback, feedback_ids)
        if any(
            item.project_id != run.project_id or item.status is not FeedbackStatus.NEW
            for item in found_items
        ):
            raise InvalidStateTransition("Analysis requires new feedback in the same project")
        items_by_id = {item.id: item for item in found_items}
        if len(items_by_id) != len(feedback_ids):
            raise AIOutputValidationError(
                "Analysis input references feedback that no longer exists"
            )
        items = [items_by_id[feedback_id] for feedback_id in feedback_ids]
        all_feedback_ids = set(feedback_ids)
        batch_size = int((run.input_snapshot or {}).get("batch_size", 10))
        batch_size = max(1, batch_size)
        feedback_results = []
        candidate_needs = []

        for batch_start in range(0, len(items), batch_size):
            batch = items[batch_start : batch_start + batch_size]
            existing_needs = list(
                session.scalars(
                    select(UserNeed).where(
                        UserNeed.project_id == run.project_id,
                        UserNeed.status.in_([UserNeedStatus.CANDIDATE, UserNeedStatus.CONFIRMED]),
                    )
                )
            )
            all_project_needs = {
                need.id: need
                for need in session.scalars(
                    select(UserNeed).where(UserNeed.project_id == run.project_id)
                )
            }
            context = {
                "project": self._project_data(project),
                "feedback": [self._feedback_data(item) for item in batch],
                "existing_needs": [self._need_data(need) for need in existing_needs],
            }
            output = await self.ai_client.analyze_feedback(context)
            expected_ids = {item.id for item in batch}
            result_ids = {result.feedback_id for result in output.feedback_results}
            if result_ids != expected_ids:
                raise AIOutputValidationError("AI must return exactly one result per feedback item")
            batch_items_by_id = {item.id: item for item in batch}
            for result in output.feedback_results:
                if any(
                    similar_id not in all_feedback_ids for similar_id in result.similar_feedback_ids
                ):
                    raise AIOutputValidationError("AI returned an unknown similar feedback id")
                item = batch_items_by_id[result.feedback_id]
                item.category = result.category
                item.is_noise = result.is_noise
                item.status = FeedbackStatus.ANALYZED
            needs_by_id = {need.id: need for need in existing_needs}
            need_service = UserNeedService(session)
            for candidate in output.candidate_needs:
                source_ids = list(dict.fromkeys(candidate.source_feedback_ids))
                if not set(source_ids).issubset(expected_ids):
                    raise AIOutputValidationError("AI candidate need references unknown feedback")
                if candidate.matched_existing_need_id:
                    need = needs_by_id.get(candidate.matched_existing_need_id)
                    referenced_need = all_project_needs.get(candidate.matched_existing_need_id)
                    if referenced_need is None:
                        raise CrossProjectReferenceError("AI matched a need outside the project")
                    if need is not None:
                        need_service.link_feedback(need, source_ids)
                    else:
                        # Rejected needs are intentionally excluded from matching. Treat an
                        # accidental rejected match as an unmatched signal and create a fresh
                        # candidate instead of reviving or linking the rejected need.
                        need_service.create_candidate(
                            run.project_id,
                            candidate.title,
                            candidate.description,
                            source_ids,
                            Decimal(str(candidate.confidence))
                            if candidate.confidence is not None
                            else None,
                            run.id,
                        )
                else:
                    need_service.create_candidate(
                        run.project_id,
                        candidate.title,
                        candidate.description,
                        source_ids,
                        (
                            Decimal(str(candidate.confidence))
                            if candidate.confidence is not None
                            else None
                        ),
                        run.id,
                    )
            feedback_results.extend(output.feedback_results)
            candidate_needs.extend(output.candidate_needs)

        self._persist_similarity(session, run, items, feedback_results)

        matched_existing = {
            feedback_id: candidate.matched_existing_need_id
            for candidate in candidate_needs
            for feedback_id in candidate.source_feedback_ids
            if candidate.matched_existing_need_id is not None
        }
        linked_rows = list(
            session.scalars(
                select(FeedbackNeedLink)
                .where(FeedbackNeedLink.feedback_id.in_(all_feedback_ids))
                .order_by(FeedbackNeedLink.created_at.desc())
            )
        )
        latest_link: dict[UUID, FeedbackNeedLink] = {}
        for link in linked_rows:
            latest_link.setdefault(link.feedback_id, link)
        mappings = []
        for feedback_id in all_feedback_ids:
            link = latest_link.get(feedback_id)
            if link is None:
                mappings.append({"feedback_id": str(feedback_id), "outcome": "NO_NEED"})
            else:
                outcome = (
                    "MATCH_EXISTING"
                    if matched_existing.get(feedback_id) == link.need_id
                    else "CREATED_NEW"
                )
                mappings.append(
                    {
                        "feedback_id": str(feedback_id),
                        "need_id": str(link.need_id),
                        "need_title": link.need.title,
                        "linked_at": link.created_at.isoformat(),
                        "outcome": outcome,
                    }
                )

        stage_run_data(
            run,
            "output_json",
            {
                "feedback_results": [item.model_dump(mode="json") for item in feedback_results],
                "candidate_needs": [item.model_dump(mode="json") for item in candidate_needs],
                "feedback_mappings": mappings,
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
            )
        stage_run_data(run, "output_json", output.model_dump(mode="json"))

    async def _validate_requirement(self, session: Session, run: AnalysisRun) -> None:
        requirement_id = UUID((run.input_snapshot or {})["requirement_id"])
        requirement = session.scalar(
            select(Requirement)
            .where(Requirement.id == requirement_id)
            .options(
                selectinload(Requirement.need_links)
                .selectinload(NeedRequirementLink.need)
                .selectinload(UserNeed.feedback_links)
                .selectinload(FeedbackNeedLink.feedback)
            )
        )
        if requirement is None or requirement.project_id != run.project_id:
            raise CrossProjectReferenceError("Requirement does not belong to the analysis project")
        project = session.get(Project, run.project_id)
        needs = sorted(
            (link.need for link in requirement.need_links), key=lambda item: str(item.id)
        )
        grouping_links = [
            feedback_link
            for need in needs
            for feedback_link in sorted(
                need.feedback_links,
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
                "requirement_content_fingerprint": {
                    "version": FINGERPRINT_VERSION,
                    "sha256": content_fingerprint(context["requirement"]),
                },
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
        existing_open = list(
            session.scalars(
                select(ConsistencyFinding).where(
                    ConsistencyFinding.project_id == run.project_id,
                    ConsistencyFinding.status == IssueStatus.OPEN,
                )
            )
        )
        for finding in existing_open:
            finding.status = IssueStatus.RESOLVED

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
            if linked is None and requirement.source_reference is None:
                findings.append(
                    ConsistencyFinding(
                        project_id=run.project_id,
                        analysis_run_id=run.id,
                        requirement_id=requirement.id,
                        finding_type=ConsistencyFindingType.REQUIREMENT_WITHOUT_EVIDENCE,
                        severity=IssueSeverity.MEDIUM,
                        description=f"Requirement has no traceable evidence: {requirement.title}",
                        suggestion="Link a confirmed need or add an external source reference.",
                    )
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
                AnalysisDispatcher._feedback_data(link.feedback) for link in need.feedback_links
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
