import { useMemo, useCallback, useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate, useParams } from "react-router";
import { toast, Toaster } from "sonner";
import { LanguageProvider, useLanguage } from "./i18n/LanguageContext";
import { RouteState } from "./components/RouteState";
import { RouteContent } from "./components/RouteContent";
import { matchingPath, needPath, projectPath, resolveWorkspacePath, safeReturnPath, workspaceRoutes, workspaceScreens } from "../utils/routing";
import type { WorkspaceScreen } from "../utils/routing";
import { Sidebar, GlobalSidebar } from "./components/Sidebar";
import { TopBar } from "./components/TopBar";
import { ProjectsPage } from "./components/ProjectsPage";
import { Dashboard, FeedbackManagement, UserNeeds, Requirements, Analysis, MatchingReview, Reports, ProjectSettings, PublicFeedbackPage } from "./routePages";
import { AuthPage } from "./components/AuthPage";
import type {
  Project, Platform, FeedbackItem, FeedbackCategory, FeedbackSource,
  Requirement, RequirementIssue, RequirementStatus, RequirementType, Activity,
} from "./data/mockData";
import type { CreateProjectFormData } from "./components/ProjectsPage";
import {
  ApiError,
  clearAccessToken,
  getAccessToken,
  getErrorMessage,
  setAccessToken,
  UNAUTHORIZED_EVENT,
} from "../services/api";
import { getCurrentUser } from "../services/auth";
import type { AuthResponse, AuthUser } from "../types/auth";
import {
  createProject as createProjectRequest,
  archiveProject as archiveProjectRequest,
  getProject,
  leaveProject as leaveProjectRequest,
  listProjects,
  updateProject as updateProjectRequest,
} from "../services/projects";
import type { ProjectDto, ProjectUpdateRequest } from "../types/project";
import {
  archiveFeedback as archiveFeedbackRequest,
  deleteFeedback as deleteFeedbackRequest,
  createFeedback as createFeedbackRequest,
  getFeedback as getFeedbackRequest,
  previewFeedbackImport as previewFeedbackImportRequest,
  confirmFeedbackImport as confirmFeedbackImportRequest,
  listFeedback,
  listSimilarFeedback,
  updateFeedback as updateFeedbackRequest,
} from "../services/feedback";
import type { FeedbackCreateRequest, FeedbackDto, FeedbackImportResult, SimilarFeedbackDto } from "../types/feedback";
import {
  pollAnalysisRun,
  listAnalysisRuns,
  listConsistencyFindings,
  startFeedbackAnalysis,
  startConsistencyCheck,
  startRequirementGeneration,
  startRequirementValidation,
  transitionConsistencyFinding,
} from "../services/analysis";
import type { AnalysisRunDto, ConsistencyFindingDto, FeedbackAnalysisRequest } from "../types/analysis";
import {
  confirmNeed as confirmNeedRequest,
  getNeedTrends,
  getNeed as getNeedRequest,
  listNeeds,
  markNeedEvidenceReviewed,
  deleteNeed,
  rejectNeed as rejectNeedRequest,
  updateNeed as updateNeedRequest,
} from "../services/needs";
import type {
  UserNeedDetailDto,
  UserNeedDto,
  UserNeedUpdateRequest,
  UserNeedViewModel,
} from "../types/userNeed";
import {
  approveRequirement as approveRequirementRequest,
  archiveRequirement as archiveRequirementRequest,
  reopenRequirement as reopenRequirementRequest,
  createRequirement as createRequirementRequest,
  dismissRequirementIssue,
  getRequirement as getRequirementRequest,
  getRequirementEvidence,
  listRequirementIssues,
  listRequirements,
  rejectRequirement as rejectRequirementRequest,
  resolveRequirementIssue,
  updateRequirement as updateRequirementRequest,
  createRequirementRevisionSuggestion as createRequirementRevisionSuggestionRequest,
} from "../services/requirements";
import type {
  RequirementApprovalRequest,
  RequirementCreateRequest,
  RequirementDetailDto,
  RequirementDto,
  RequirementEvidenceDto,
  RequirementIssueDto,
  RequirementTypeDto,
  RequirementUpdateRequest,
  RequirementViewModel,
  RequirementRevisionSuggestionDto,
} from "../types/requirement";
import { getConfidenceDisplay } from "../utils/confidence";

type Screen = WorkspaceScreen;

const supportedPlatforms: Platform[] = ["Web", "Mobile", "Desktop", "Web + Mobile", "Other"];
const supportedFeedbackSources: FeedbackSource[] = [
  "Interview", "Survey", "Usability Test", "App Review", "Support", "Email",
  "Public Feedback Form", "Manual Record", "Other",
];
const feedbackCategories: Record<string, FeedbackCategory> = {
  USABILITY: "Usability",
  FEATURE_REQUEST: "Feature Request",
  BUG: "Bug",
  COMPLAINT: "Complaint",
  SUGGESTION: "Suggestion",
  NON_FUNCTIONAL: "Non-functional",
};

const feedbackCategoryToDto: Record<FeedbackCategory, string | null> = {
  Unclassified: null,
  Usability: "USABILITY",
  "Feature Request": "FEATURE_REQUEST",
  Bug: "BUG",
  Complaint: "COMPLAINT",
  Suggestion: "SUGGESTION",
  "Non-functional": "NON_FUNCTIONAL",
};

function toUiProject(project: ProjectDto): Project {
  const platform = supportedPlatforms.includes(project.platform as Platform)
    ? (project.platform as Platform)
    : "Other";

  return {
    id: project.id,
    name: project.name,
    description: project.description ?? "",
    platform,
    status: project.status === "ARCHIVED" ? "Archived" : "Active",
    feedbackCount: 0,
    needsCount: 0,
    requirementsCount: 0,
    openIssues: 0,
    updatedAt: project.updated_at.slice(0, 10),
    goal: project.goal ?? undefined,
    targetUsers: project.target_users.join(", ") || undefined,
    mainFeatures: project.main_features.join(", ") || undefined,
    productName: project.product_name ?? undefined,
    additionalContext: project.additional_context ?? undefined,
    currentUserRole: project.current_user_role ?? undefined,
    archivedAt: project.archived_at ?? undefined,
  };
}

function toUiFeedback(feedback: FeedbackDto): FeedbackItem {
  const normalizedSource = (feedback.source ?? "")
    .replace(/_/g, " ")
    .trim()
    .toLowerCase();
  const source = supportedFeedbackSources.find(
    (item) => item.toLowerCase() === normalizedSource,
  ) ?? "Other";
  const categoryKey = (feedback.category ?? "").trim().toUpperCase().replace(/[\s-]+/g, "_");
  const status = feedback.status === "ANALYZED"
    ? "Analyzed"
    : feedback.status === "ARCHIVED"
      ? "Archived"
      : "New";
  const dateValue = feedback.feedback_date ?? feedback.created_at;
  const parsedDate = new Date(dateValue);

  return {
    id: feedback.id,
    projectId: feedback.project_id,
    text: feedback.content,
    category: feedbackCategories[categoryKey] ?? "Unclassified",
    source,
    status,
    date: Number.isNaN(parsedDate.getTime())
      ? ""
      : new Intl.DateTimeFormat("en-GB", {
          day: "2-digit",
          month: "short",
          year: "numeric",
        }).format(parsedDate),
    origin: feedback.origin,
    sourceMetadata: feedback.source_metadata,
    sourceMetadataEditable: feedback.source_metadata_editable,
    sourceDocument: feedback.source_document,
    sourceDocumentAttachable: feedback.source_document_attachable,
    recordedAt: feedback.recorded_at,
    createdAt: feedback.created_at,
    isNoise: feedback.is_noise,
    excluded: Boolean(feedback.exclusion),
    userSegment: feedback.user_segment ?? undefined,
    context: feedback.context ?? undefined,
    notes: feedback.notes ?? undefined,
    publicFormId: feedback.public_form_id ?? undefined,
    submittedById: feedback.submitted_by_id ?? undefined,
    archivedAt: feedback.archived_at ?? undefined,
    groupedNeeds: (feedback.grouped_needs ?? []).map((item) => ({ needId: item.need_id, needTitle: item.need_title, linkedAt: item.linked_at })),
  };
}

function toUiNeed(
  need: UserNeedDto,
  evidenceCount = need.evidence_count,
  trend?: string,
): UserNeedViewModel {
  const { score, level: confidence } = getConfidenceDisplay(need.confidence);

  return {
    id: need.id,
    projectId: need.project_id,
    title: need.title,
    description: need.description,
    status: need.status === "CONFIRMED" ? "Confirmed" : need.status === "REJECTED" ? "Rejected" : "Candidate",
    confidence,
    confidenceScore: score,
    feedbackIds: [],
    evidenceCount,
    newEvidenceCount: need.new_evidence_count,
    latestEvidenceAt: need.latest_evidence_at,
    requirementCount: need.requirement_count,
    trend,
  };
}

const requirementStatuses: Record<RequirementDto["status"], RequirementStatus> = {
  DRAFT: "Draft",
  NEEDS_REVIEW: "Needs Review",
  APPROVED: "Approved",
  REJECTED: "Rejected",
  ARCHIVED: "Archived",
};

const requirementTypes: Record<RequirementTypeDto, RequirementType> = {
  FUNCTIONAL: "Functional",
  USABILITY: "Usability",
  INTERACTION: "Interaction",
  ACCESSIBILITY: "Accessibility",
  NON_FUNCTIONAL: "Non-functional",
};

function toUiRequirement(
  requirement: RequirementDto | RequirementDetailDto,
  previous?: RequirementViewModel,
): RequirementViewModel {
  const { score, level: confidence } = getConfidenceDisplay(requirement.confidence);
  const sourceNeedIds = "needs" in requirement
    ? requirement.needs.map((need) => need.id)
    : previous?.sourceNeedIds ?? [];
  const issueCount = "issues" in requirement
    ? requirement.issues.filter((issue) => issue.status === "OPEN").length
    : previous?.issueCount ?? 0;

  return {
    id: requirement.id,
    projectId: requirement.project_id,
    title: requirement.title,
    description: requirement.description,
    type: requirementTypes[requirement.type],
    status: requirementStatuses[requirement.status],
    confidence,
    confidenceScore: score,
    contentETag: requirement.content_etag ?? null,
    currentVersionNumber: requirement.current_version_number ?? null,
    versionHistoryStatus: requirement.version_history_status ?? "NOT_RECORDED",
    issueCount,
    sourceNeedId: sourceNeedIds[0],
    sourceNeedIds,
    sourceType: requirement.source_type,
    sourceReference: requirement.source_reference ?? undefined,
    additionalContext: requirement.additional_context ?? undefined,
    createdAt: requirement.created_at,
    updatedAt: requirement.updated_at,
    validationOutdated: "validation_outdated" in requirement
      ? requirement.validation_outdated
      : previous?.validationOutdated ?? true,
    latestValidationRunId: "latest_validation_run_id" in requirement
      ? requirement.latest_validation_run_id
      : previous?.latestValidationRunId ?? null,
    validationEvidence: "validation_evidence" in requirement && Array.isArray(requirement.validation_evidence)
      ? requirement.validation_evidence
      : previous?.validationEvidence ?? [],
  };
}

function issueType(value: string): RequirementIssue["type"] {
  const normalized = value.toUpperCase().replace(/[\s-]+/g, "_");
  if (normalized.includes("MISSING")) return "Missing Information";
  if (normalized.includes("ASSUMPTION") || normalized.includes("UNSUPPORTED")) return "Unsupported Assumption";
  if (normalized.includes("DRIFT")) return "Intent Drift";
  return "Inconsistency";
}

function issueSeverity(value: string): RequirementIssue["severity"] {
  return value.toUpperCase() === "HIGH" ? "High" : value.toUpperCase() === "MEDIUM" ? "Medium" : "Low";
}

function issueStatus(value: string): RequirementIssue["status"] {
  return value.toUpperCase() === "RESOLVED" ? "Resolved" : value.toUpperCase() === "DISMISSED" ? "Dismissed" : "Open";
}

function toUiRequirementIssue(issue: RequirementIssueDto, projectId: string): RequirementIssue {
  return {
    id: issue.id,
    requirementId: issue.requirement_id,
    projectId,
    type: issueType(issue.issue_type),
    severity: issueSeverity(issue.severity),
    description: issue.description,
    suggestion: issue.suggestion?.trim() || "",
    problematicText: issue.evidence,
    suggestedChange: issue.suggested_change,
    suggestedRequirement: issue.suggested_requirement,
    sourceAnalysisRunId: issue.source_analysis_run_id,
    relatedRequirementId: issue.requirement_id,
    status: issueStatus(issue.status),
    origin: "requirement",
  };
}

function toUiConsistencyFinding(finding: ConsistencyFindingDto): RequirementIssue {
  return {
    id: finding.id,
    relatedRequirementId: finding.requirement_id,
    sourceAnalysisRunId: finding.analysis_run_id,
    requirementId: finding.requirement_id ?? finding.need_id ?? "Project",
    projectId: finding.project_id,
    type: issueType(finding.finding_type),
    severity: issueSeverity(finding.severity),
    description: finding.description,
    suggestion: finding.suggestion ?? finding.evidence ?? "Review this cross-project finding.",
    status: issueStatus(finding.status),
    origin: "consistency",
    resolutionNote: finding.resolution_note,
    resolvedById: finding.resolved_by_id,
    resolvedAt: finding.resolved_at,
    relatedDismissals: finding.related_dismissals,
  };
}

function analysisRunActivity(run: AnalysisRunDto): Activity {
  const operation: Record<string, string> = {
    FEEDBACK_ANALYSIS: "Phân tích phản hồi",
    NEED_EXTRACTION: "Trích xuất nhu cầu",
    REQUIREMENT_GENERATION: "Tạo yêu cầu",
    REQUIREMENT_VALIDATION: "Kiểm tra yêu cầu",
    CONSISTENCY_CHECK: "Kiểm tra tính nhất quán",
  };
  const status: Record<string, string> = { COMPLETED: "hoàn tất", FAILED: "thất bại", PENDING: "đang chờ", RUNNING: "đang chạy" };
  return {
    id: run.id,
    projectId: run.project_id,
    text: `${operation[run.analysis_type] ?? "Phân tích"} ${status[run.status] ?? "đang xử lý"}${run.model ? ` (${run.model})` : ""}`,
    type: run.status === "FAILED" ? "issue" : run.analysis_type === "FEEDBACK_ANALYSIS" ? "feedback" : run.analysis_type === "REQUIREMENT_GENERATION" || run.analysis_type === "REQUIREMENT_VALIDATION" ? "requirement" : "issue",
    linkedScreen: "analysis",
    date: new Intl.DateTimeFormat("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(run.created_at)),
  };
}

function ReqForgeApp({ user, onLogout, initialProject = null, screen = "dashboard" }: {
  user: AuthUser;
  onLogout: () => void;
  initialProject?: Project | null;
  screen?: WorkspaceScreen;
}) {
  const routerNavigate = useNavigate();
  const location = useLocation();
  const { needId, requirementId, proposalId } = useParams();
  const [activeProject, setActiveProject] = useState<Project | null>(initialProject);
  const activeScreen = screen;

  // Global data state
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(true);
  const [projectsError, setProjectsError] = useState<string | null>(null);
  const [allFeedback, setAllFeedback] = useState<FeedbackItem[]>([]);
  const [feedbackLoading, setFeedbackLoading] = useState(false);
  const [feedbackError, setFeedbackError] = useState<string | null>(null);
  const [allNeeds, setAllNeeds] = useState<UserNeedViewModel[]>([]);
  const [needsLoading, setNeedsLoading] = useState(false);
  const [needsError, setNeedsError] = useState<string | null>(null);
  const [allRequirements, setAllRequirements] = useState<RequirementViewModel[]>([]);
  const [requirementsLoading, setRequirementsLoading] = useState(false);
  const [requirementsError, setRequirementsError] = useState<string | null>(null);
  const [allIssues, setAllIssues] = useState<RequirementIssue[]>([]);
  const [analysisRuns, setAnalysisRuns] = useState<AnalysisRunDto[]>([]);
  const [consistencyFindings, setConsistencyFindings] = useState<ConsistencyFindingDto[]>([]);

  // Dashboard actions belong to their history entry, so sidebar navigation cannot reopen them.
  const showAddFeedback = location.state?.action === "add-feedback";
  const showImportFeedback = location.state?.action === "import-feedback";
  const showGenerateReqs = location.state?.action === "generate-requirements";
  const showPublicLinkFromDash = location.state?.action === "public-feedback-link";
  const showAnalyzeFeedback = location.state?.action === "analyze-feedback";
  const closeNavigationAction = () => routerNavigate(location.pathname, { replace: true, state: null });
  const openMatchingReview = (target: import("../types/matching").MatchingTarget = {}) => {
    if (!activeProject) return;
    const filters = new URLSearchParams();
    if (target.analysisRunId) filters.set("analysis_run_id", target.analysisRunId);
    if (target.feedbackId) filters.set("feedback_id", target.feedbackId);
    if (filters.size) filters.set("status", "ALL");
    routerNavigate(`${matchingPath(activeProject.id, target.proposalId)}${filters.size ? `?${filters}` : ""}`);
  };
  const openNavigationAction = (screen: Screen, action: string) => {
    if (activeProject) routerNavigate(projectPath(activeProject.id, screen), { state: { action } });
  };

  const loadProjects = useCallback(async () => {
    setProjectsLoading(true);
    setProjectsError(null);
    try {
      const response = await listProjects();
      setProjects(response.data.map(toUiProject));
    } catch (error) {
      setProjectsError(getErrorMessage(error, "Unable to load projects."));
    } finally {
      setProjectsLoading(false);
    }
  }, []);

  const loadFeedback = useCallback(async (projectId: string) => {
    setFeedbackLoading(true);
    setFeedbackError(null);
    try {
      const response = await listFeedback(projectId);
      setAllFeedback(response.data.map(toUiFeedback));
    } catch (error) {
      setAllFeedback([]);
      setFeedbackError(getErrorMessage(error, "Unable to load feedback."));
    } finally {
      setFeedbackLoading(false);
    }
  }, []);

  const queryFeedback = useCallback(async (projectId: string, page: number, filters: import("../types/feedback").FeedbackListFilters) => {
    const response = await listFeedback(projectId, page, 20, filters);
    if (response.filter_version !== "ingestion_v1") throw new Error("FILTER_CONTRACT_UNAVAILABLE");
    return { ...response, data: response.data.map(toUiFeedback) };
  }, []);

  const loadNeeds = useCallback(async (projectId: string) => {
    setNeedsLoading(true);
    setNeedsError(null);
    try {
      const [response, trends] = await Promise.all([
        listNeeds(projectId),
        getNeedTrends(projectId).catch(() => null),
      ]);
      const trendByNeed = new Map(
        (trends?.series ?? []).map((series) => {
          const trend = series.classification === "RISING"
            ? `↑ ${series.delta} this period`
            : series.classification === "FALLING"
              ? `↓ ${Math.abs(series.delta)} this period`
              : series.classification === "NEW"
                ? "New this period"
                : "→ Stable";
          return [series.need_id, trend] as const;
        }),
      );
      setAllNeeds(response.data.map((need) => toUiNeed(need, need.evidence_count, trendByNeed.get(need.id))));
    } catch (error) {
      setAllNeeds([]);
      setNeedsError(getErrorMessage(error, "Unable to load user needs."));
    } finally {
      setNeedsLoading(false);
    }
  }, []);

  const searchNeeds = useCallback(async (query: string): Promise<void> => {
    if (!activeProject) return;
    const response = await listNeeds(activeProject.id, 1, 100, query ? { search: query } : {});
    setAllNeeds(response.data.map((need) => toUiNeed(need)));
  }, [activeProject?.id]);

  const loadRequirements = useCallback(async (projectId: string) => {
    setRequirementsLoading(true);
    setRequirementsError(null);
    try {
      const response = await listRequirements(projectId);
      setAllRequirements(response.data.map((requirement) => toUiRequirement(requirement)));
      const issueGroups = await Promise.all(
        response.data.map((requirement) => listRequirementIssues(projectId, requirement.id)),
      );
      setAllIssues(issueGroups.flat().map((issue) => toUiRequirementIssue(issue, projectId)));
    } catch (error) {
      setAllRequirements([]);
      setRequirementsError(getErrorMessage(error, "Unable to load requirements."));
    } finally {
      setRequirementsLoading(false);
    }
  }, []);

  const loadAnalysisData = useCallback(async (projectId: string) => {
    const [runs, findings] = await Promise.all([
      listAnalysisRuns(projectId),
      listConsistencyFindings(projectId),
    ]);
    setAnalysisRuns(runs.data);
    setConsistencyFindings(findings);
  }, []);

  useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  useEffect(() => {
    if (!activeProject) {
      setAllFeedback([]);
      setFeedbackError(null);
      setFeedbackLoading(false);
      setAllNeeds([]);
      setNeedsError(null);
      setNeedsLoading(false);
      setAllRequirements([]);
      setRequirementsError(null);
      setRequirementsLoading(false);
      setAllIssues([]);
      setAnalysisRuns([]);
      setConsistencyFindings([]);
      return;
    }
    void Promise.all([
      loadFeedback(activeProject.id),
      loadNeeds(activeProject.id),
      loadRequirements(activeProject.id),
      loadAnalysisData(activeProject.id),
    ]);
  }, [activeProject?.id, loadAnalysisData, loadFeedback, loadNeeds, loadRequirements]);

  // Derived — data for current project
  const proj = activeProject!;
  const projectFeedback = useMemo(() => activeProject ? allFeedback.filter((f) => f.projectId === activeProject.id) : [], [allFeedback, activeProject?.id]);
  const projectNeeds = activeProject ? allNeeds.filter((n) => n.projectId === activeProject.id) : [];
  const projectRequirements = activeProject ? allRequirements.filter((r) => r.projectId === activeProject.id) : [];
  const projectIssues = activeProject ? [
    ...allIssues.filter((i) => i.projectId === activeProject.id),
    ...consistencyFindings.filter((finding) => finding.project_id === activeProject.id).map(toUiConsistencyFinding),
  ] : [];
  const projectActivities = activeProject ? analysisRuns.filter((run) => run.project_id === activeProject.id).map(analysisRunActivity) : [];

  // Updaters
  const addFeedback = (item: FeedbackItem) => setAllFeedback((prev) => [item, ...prev]);
  const updateFeedback = (id: string, changes: Partial<FeedbackItem>) =>
    setAllFeedback((prev) => prev.map((f) => (f.id === id ? { ...f, ...changes } : f)));

  const recordFeedback = async (payload: FeedbackCreateRequest): Promise<void> => {
    if (!activeProject) throw new Error("No active project selected.");
    await createFeedbackRequest(activeProject.id, payload);
    await loadFeedback(activeProject.id);
  };

  const previewImport = async (file: File, pdfOcr = false) => {
    if (!activeProject) throw new Error("No active project");
    return previewFeedbackImportRequest(activeProject.id, file, pdfOcr);
  };
  const confirmImport = async (payload: import("../types/importPreview").ImportConfirmationRequest): Promise<FeedbackImportResult> => {
    if (!activeProject) throw new Error("No active project");
    const result = await confirmFeedbackImportRequest(activeProject.id, payload);
    await loadFeedback(activeProject.id);
    return result;
  };

  const loadFeedbackDetail = async (feedbackId: string): Promise<FeedbackItem> => {
    if (!activeProject) throw new Error("No active project selected.");
    return toUiFeedback(await getFeedbackRequest(activeProject.id, feedbackId));
  };

  const loadSimilarFeedback = async (feedbackId: string): Promise<SimilarFeedbackDto[]> => {
    if (!activeProject) throw new Error("No active project selected.");
    return listSimilarFeedback(activeProject.id, feedbackId);
  };

  const saveFeedback = async (
    feedbackId: string,
    content: string,
    category: FeedbackCategory,
    isNoise: boolean,
    metadata?: import("../types/feedback").FeedbackSourceMetadata | null,
    sourceDocumentId?: string,
  ): Promise<FeedbackItem> => {
    if (!activeProject) throw new Error("No active project selected.");
    const updated = toUiFeedback(
      await updateFeedbackRequest(activeProject.id, feedbackId, {
        content,
        category: feedbackCategoryToDto[category],
        is_noise: isNoise,
        ...(metadata !== undefined ? { source_metadata: metadata } : {}),
        ...(sourceDocumentId ? { source_document_id: sourceDocumentId } : {}),
      }),
    );
    setAllFeedback((prev) => prev.map((item) => (item.id === feedbackId ? updated : item)));
    return updated;
  };

  const archiveFeedback = async (feedbackId: string): Promise<FeedbackItem> => {
    if (!activeProject) throw new Error("No active project selected.");
    const archived = toUiFeedback(await archiveFeedbackRequest(activeProject.id, feedbackId));
    setAllFeedback((prev) => prev.map((item) => (item.id === feedbackId ? archived : item)));
    return archived;
  };

  const deleteFeedback = async (feedbackId: string): Promise<void> => {
    if (!activeProject) throw new Error("No active project selected.");
    await deleteFeedbackRequest(activeProject.id, feedbackId);
    setAllFeedback((prev) => prev.filter((item) => item.id !== feedbackId));
  };

  const analyzeFeedback = async (
    payload: FeedbackAnalysisRequest,
    signal?: AbortSignal,
  ): Promise<AnalysisRunDto> => {
    if (!activeProject) throw new Error("No active project selected.");
    const projectId = activeProject.id;
    const accepted = await startFeedbackAnalysis(projectId, payload, crypto.randomUUID());
    const run = await pollAnalysisRun(projectId, accepted.analysis_run_id, { signal });
    if (run.status === "FAILED") {
      throw new Error(run.error_message || "Feedback analysis failed.");
    }
    await Promise.all([loadFeedback(projectId), loadNeeds(projectId), loadAnalysisData(projectId)]);
    return run;
  };

  const loadNeedDetail = async (needId: string): Promise<UserNeedDetailDto> => {
    if (!activeProject) throw new Error("No active project selected.");
    return getNeedRequest(activeProject.id, needId);
  };

  const openNeedFromTraceability = (needId: string) => {
    if (activeProject) routerNavigate(needPath(activeProject.id, needId));
  };

  const replaceNeed = (need: UserNeedDto, evidenceCount = 0): UserNeedViewModel => {
    const previous = allNeeds.find((item) => item.id === need.id);
    const mapped = toUiNeed(need, evidenceCount || need.evidence_count || previous?.evidenceCount || 0, previous?.trend);
    mapped.newEvidenceCount = need.new_evidence_count ?? previous?.newEvidenceCount ?? 0;
    mapped.latestEvidenceAt = need.latest_evidence_at ?? previous?.latestEvidenceAt ?? null;
    mapped.requirementCount = need.requirement_count ?? previous?.requirementCount ?? 0;
    setAllNeeds((prev) => prev.map((item) => (item.id === mapped.id ? mapped : item)));
    return mapped;
  };

  const markNeedEvidenceRead = async (needId: string): Promise<void> => {
    if (!activeProject) throw new Error("No active project selected.");
    await markNeedEvidenceReviewed(activeProject.id, needId);
    await loadNeeds(activeProject.id);
  };

  const deleteUserNeed = async (needId: string): Promise<void> => {
    if (!activeProject) throw new Error("No active project selected.");
    await deleteNeed(activeProject.id, needId);
    await loadNeeds(activeProject.id);
  };

  const saveNeed = async (needId: string, payload: UserNeedUpdateRequest): Promise<UserNeedViewModel> => {
    if (!activeProject) throw new Error("No active project selected.");
    return replaceNeed(await updateNeedRequest(activeProject.id, needId, payload));
  };

  const confirmNeed = async (needId: string): Promise<UserNeedViewModel> => {
    if (!activeProject) throw new Error("No active project selected.");
    return replaceNeed(await confirmNeedRequest(activeProject.id, needId));
  };

  const rejectNeed = async (needId: string): Promise<UserNeedViewModel> => {
    if (!activeProject) throw new Error("No active project selected.");
    return replaceNeed(await rejectNeedRequest(activeProject.id, needId));
  };

  const storeRequirement = (requirement: RequirementViewModel): RequirementViewModel => {
    setAllRequirements((prev) => {
      const exists = prev.some((item) => item.id === requirement.id);
      return exists
        ? prev.map((item) => (item.id === requirement.id ? requirement : item))
        : [requirement, ...prev];
    });
    return requirement;
  };

  const loadRequirementDetail = async (requirementId: string): Promise<RequirementViewModel> => {
    if (!activeProject) throw new Error("No active project selected.");
    const current = allRequirements.find((item) => item.id === requirementId);
    return storeRequirement(
      toUiRequirement(await getRequirementRequest(activeProject.id, requirementId), current),
    );
  };

  const createRequirement = async (
    payload: RequirementCreateRequest,
  ): Promise<RequirementViewModel> => {
    if (!activeProject) throw new Error("No active project selected.");
    const created = await createRequirementRequest(activeProject.id, payload);
    return storeRequirement(
      toUiRequirement(await getRequirementRequest(activeProject.id, created.id)),
    );
  };

  const saveRequirement = async (
    requirementId: string,
    payload: RequirementUpdateRequest,
    ifMatch: string,
  ): Promise<RequirementViewModel> => {
    if (!activeProject) throw new Error("No active project selected.");
    await updateRequirementRequest(activeProject.id, requirementId, payload, ifMatch);
    return loadRequirementDetail(requirementId);
  };

  const approveRequirement = async (
    requirementId: string,
    payload: RequirementApprovalRequest,
  ): Promise<RequirementViewModel> => {
    if (!activeProject) throw new Error("No active project selected.");
    await approveRequirementRequest(activeProject.id, requirementId, payload);
    return loadRequirementDetail(requirementId);
  };

  const rejectRequirement = async (requirementId: string): Promise<RequirementViewModel> => {
    if (!activeProject) throw new Error("No active project selected.");
    await rejectRequirementRequest(activeProject.id, requirementId);
    return loadRequirementDetail(requirementId);
  };

  const archiveRequirement = async (requirementId: string): Promise<RequirementViewModel> => {
    if (!activeProject) throw new Error("No active project selected.");
    await archiveRequirementRequest(activeProject.id, requirementId);
    return loadRequirementDetail(requirementId);
  };

  const reopenRequirement = async (requirementId: string): Promise<RequirementViewModel> => {
    if (!activeProject) throw new Error("No active project selected.");
    const updated = toUiRequirement(await reopenRequirementRequest(activeProject.id, requirementId));
    setAllRequirements((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
    return updated;
  };

  const loadRequirementEvidence = async (
    requirementId: string,
  ): Promise<RequirementEvidenceDto> => {
    if (!activeProject) throw new Error("No active project selected.");
    return getRequirementEvidence(activeProject.id, requirementId);
  };

  const generateRequirements = async (
    needIds: string[],
    signal?: AbortSignal,
  ): Promise<AnalysisRunDto> => {
    if (!activeProject) throw new Error("No active project selected.");
    const projectId = activeProject.id;
    const accepted = await startRequirementGeneration(
      projectId,
      { need_ids: needIds },
      crypto.randomUUID(),
    );
    const run = await pollAnalysisRun(projectId, accepted.analysis_run_id, { signal });
    if (run.status === "FAILED") {
      throw new Error(run.error_message || "Requirement generation failed.");
    }
    await loadRequirements(projectId);
    return run;
  };

  const loadRequirementIssues = async (requirementId: string): Promise<RequirementIssueDto[]> => {
    if (!activeProject) throw new Error("No active project selected.");
    return listRequirementIssues(activeProject.id, requirementId);
  };

  const createRequirementRevisionSuggestion = async (
    requirementId: string,
    issueIds: string[],
  ): Promise<RequirementRevisionSuggestionDto> => {
    if (!activeProject) throw new Error("No active project selected.");
    return createRequirementRevisionSuggestionRequest(activeProject.id, requirementId, issueIds);
  };

  const transitionRequirementIssue = async (
    requirementId: string,
    issueId: string,
    action: "resolve" | "dismiss",
  ): Promise<RequirementIssueDto> => {
    if (!activeProject) throw new Error("No active project selected.");
    return action === "resolve"
      ? resolveRequirementIssue(activeProject.id, requirementId, issueId)
      : dismissRequirementIssue(activeProject.id, requirementId, issueId);
  };

  const validateRequirement = async (
    requirementId: string,
    signal?: AbortSignal,
  ): Promise<{
    run: AnalysisRunDto;
    requirement: RequirementViewModel;
    issues: RequirementIssueDto[];
  }> => {
    if (!activeProject) throw new Error("No active project selected.");
    const projectId = activeProject.id;
    const accepted = await startRequirementValidation(
      projectId,
      requirementId,
      crypto.randomUUID(),
    );
    const run = await pollAnalysisRun(projectId, accepted.analysis_run_id, { signal });
    if (run.status === "FAILED") {
      throw new Error(run.error_message || "Requirement validation failed.");
    }
    const [detail, issues] = await Promise.all([
      getRequirementRequest(projectId, requirementId),
      listRequirementIssues(projectId, requirementId),
    ]);
    const current = allRequirements.find((item) => item.id === requirementId);
    const requirement = storeRequirement(toUiRequirement(detail, current));
    return { run, requirement, issues };
  };

  const runConsistency = async (signal?: AbortSignal): Promise<AnalysisRunDto> => {
    if (!activeProject) throw new Error("No active project selected.");
    const projectId = activeProject.id;
    const accepted = await startConsistencyCheck(projectId, crypto.randomUUID());
    const run = await pollAnalysisRun(projectId, accepted.analysis_run_id, { signal });
    if (run.status === "FAILED") throw new Error(run.error_message || "Consistency check failed.");
    await loadAnalysisData(projectId);
    return run;
  };

  const transitionAnalysisIssue = async (
    issue: RequirementIssue,
    action: "resolve" | "dismiss",
    reason?: string,
  ): Promise<void> => {
    if (!activeProject) throw new Error("No active project selected.");
    if (issue.origin === "consistency") {
      const updated = await transitionConsistencyFinding(activeProject.id, issue.id, action, reason);
      setConsistencyFindings((current) => current.map((item) => item.id === updated.id ? updated : item));
      return;
    }
    const updated = action === "resolve"
      ? await resolveRequirementIssue(activeProject.id, issue.requirementId, issue.id)
      : await dismissRequirementIssue(activeProject.id, issue.requirementId, issue.id);
    setAllIssues((current) => current.map((item) => item.id === updated.id ? toUiRequirementIssue(updated, activeProject.id) : item));
  };

  const openProject = (project: Project) => routerNavigate(projectPath(project.id));

  const backToProjects = () => routerNavigate("/dashboard");

  const createProject = async (data: CreateProjectFormData): Promise<Project> => {
    const splitList = (value: string): string[] =>
      value.split(/[,;\n]/).map((item) => item.trim()).filter(Boolean);
    const created = await createProjectRequest({
      name: data.name,
      description: data.description,
      goal: data.goal || null,
      target_users: splitList(data.targetUsers),
      platform: data.platform,
      main_features: splitList(data.mainFeatures),
      additional_context: data.context || null,
    });
    const newProj = toUiProject(created);
    setProjects((prev) => [newProj, ...prev]);
    return newProj;
  };

  const updateActiveProject = async (payload: ProjectUpdateRequest): Promise<void> => {
    if (!activeProject) throw new Error("No active project selected.");
    const updated = toUiProject(await updateProjectRequest(activeProject.id, payload));
    setActiveProject(updated);
    setProjects((current) => current.map((project) => project.id === updated.id ? updated : project));
  };

  const archiveActiveProject = async (): Promise<void> => {
    if (!activeProject) throw new Error("No active project selected.");
    const updated = toUiProject(await archiveProjectRequest(activeProject.id));
    setProjects((current) => current.map((project) => project.id === updated.id ? updated : project));
    backToProjects();
    toast.success("Project archived");
  };

  const leaveActiveProject = async (): Promise<void> => {
    if (!activeProject) throw new Error("No active project selected.");
    const projectId = activeProject.id;
    await leaveProjectRequest(projectId);
    setProjects((current) => current.filter((project) => project.id !== projectId));
    backToProjects();
    toast.success("You left the project");
  };

  const navigate = (screen: string) => {
    if (activeProject && workspaceScreens.includes(screen as Screen)) {
      routerNavigate(projectPath(activeProject.id, screen as Screen));
    }
  };

  if (!activeProject) {
    return (
        <div className="flex h-screen overflow-hidden" style={{ fontFamily: "var(--font-sans)" }}>
          <GlobalSidebar user={user} />
          <div className="flex flex-col flex-1 overflow-hidden">
            <TopBar user={user} onLogout={onLogout} />
            <ProjectsPage
              projects={projects}
              loading={projectsLoading}
              loadError={projectsError}
              onRetry={loadProjects}
              onOpenProject={openProject}
              onCreateProject={createProject}
            />
          </div>
          <Toaster position="bottom-right" richColors />
        </div>
    );
  }

  return (
    <div className="flex h-screen overflow-hidden" style={{ fontFamily: "var(--font-sans)" }}>
      <Sidebar
        project={proj}
        allProjects={projects}
        activeScreen={activeScreen}
        feedbackCount={projectFeedback.filter((f) => f.status === "New" && !f.excluded).length}
        needsCount={projectNeeds.filter((n) => n.status === "Candidate").length}
        openIssues={projectIssues.filter((i) => i.status === "Open").length}
        user={user}
      />

      <div className="flex flex-col flex-1 overflow-hidden">
        <TopBar
          project={proj}
          activeScreen={activeScreen}
          user={user}
          onLogout={onLogout}
        />

        <div className="flex flex-1 overflow-hidden" style={{ background: "var(--background)" }}>
          <RouteContent routeKey={location.pathname}>
          {activeScreen === "dashboard" && (
            <Dashboard
              project={proj}
              feedback={projectFeedback}
              needs={projectNeeds}
              requirements={projectRequirements}
              activities={projectActivities}
              onNavigate={navigate}
              onOpenAddFeedback={() => openNavigationAction("feedback", "add-feedback")}
              onOpenImport={() => openNavigationAction("feedback", "import-feedback")}
              onRunAnalysis={() => openNavigationAction("feedback", "analyze-feedback")}
              onOpenGenerateReqs={() => openNavigationAction("requirements", "generate-requirements")}
              onOpenPublicLink={() => openNavigationAction("feedback", "public-feedback-link")}
              readOnly={proj.currentUserRole === "VIEWER" || proj.status === "Archived"}
            />
          )}

          {activeScreen === "feedback" && (
            <FeedbackManagement key={proj.id}
              project={proj}
              feedback={projectFeedback}
              loading={feedbackLoading}
              loadError={feedbackError}
              onRetry={() => loadFeedback(proj.id)}
              onQueryFeedback={queryFeedback}
              onRecordFeedback={recordFeedback}
              onPreviewImport={previewImport}
              onConfirmImport={confirmImport}
              onLoadFeedbackDetail={loadFeedbackDetail}
              onLoadSimilarFeedback={loadSimilarFeedback}
              onSaveFeedback={saveFeedback}
              onArchiveFeedback={archiveFeedback}
              onDeleteFeedback={deleteFeedback}
              onOpenNeed={openNeedFromTraceability}
              onOpenMatchingReview={openMatchingReview}
              onAnalyzeFeedback={analyzeFeedback}
              onNavigate={navigate}
              showAddModal={showAddFeedback}
              showImportModal={showImportFeedback}
              onCloseAddModal={closeNavigationAction}
              onCloseImportModal={closeNavigationAction}
              showPublicLinkModal={showPublicLinkFromDash}
              onClosePublicLinkModal={closeNavigationAction}
              showAnalyzeModal={showAnalyzeFeedback}
              onCloseAnalyzeModal={closeNavigationAction}
            />
          )}

          {activeScreen === "user-needs" && (
            <UserNeeds
              projectId={proj.id}
              needs={projectNeeds}
              requirements={projectRequirements}
              loading={needsLoading}
              loadError={needsError}
              onRetry={() => loadNeeds(proj.id)}
              onLoadNeedDetail={loadNeedDetail}
              onSaveNeed={saveNeed}
              onConfirmNeed={confirmNeed}
              onRejectNeed={rejectNeed}
              onMarkEvidenceReviewed={markNeedEvidenceRead}
              onDeleteNeed={deleteUserNeed}
              readOnly={proj.currentUserRole === "VIEWER" || proj.status === "Archived"}
              onOpenMatchingReview={() => openMatchingReview()}
              routeNeedId={needId ?? null}
              onSelectNeed={(id) => routerNavigate(id ? needPath(proj.id, id) : projectPath(proj.id, "user-needs"))}
              onSearchNeeds={searchNeeds}
            />
          )}

          {activeScreen === "requirements" && (
            <Requirements
              projectId={proj.id}
              requirements={projectRequirements}
              needs={projectNeeds}
              feedback={projectFeedback}
              loading={requirementsLoading}
              loadError={requirementsError}
              onRetry={() => loadRequirements(proj.id)}
              onGenerateRequirements={generateRequirements}
              onLoadRequirementDetail={loadRequirementDetail}
              onCreateRequirement={createRequirement}
              onSaveRequirement={saveRequirement}
              onApproveRequirement={approveRequirement}
              onRejectRequirement={rejectRequirement}
              onArchiveRequirement={archiveRequirement}
              onReopenRequirement={reopenRequirement}
              onLoadRequirementIssues={loadRequirementIssues}
              onCreateRevisionSuggestion={createRequirementRevisionSuggestion}
              onLoadRequirementEvidence={loadRequirementEvidence}
              onTransitionRequirementIssue={transitionRequirementIssue}
              onValidateRequirement={validateRequirement}
              readOnly={proj.currentUserRole === "VIEWER" || proj.status === "Archived"}
              routeRequirementId={requirementId ?? null}
              onSelectRequirement={(id) => routerNavigate(id ? `${projectPath(proj.id, "requirements")}/${encodeURIComponent(id)}` : projectPath(proj.id, "requirements"))}
              showGenerateModal={showGenerateReqs}
              onCloseGenerateModal={closeNavigationAction}
            />
          )}

          {activeScreen === "analysis" && (
            <Analysis
              projectId={proj.id}
              requirements={projectRequirements}
              issues={projectIssues}
              needs={projectNeeds}
              feedback={projectFeedback}
              runs={analysisRuns.filter((run) => run.project_id === proj.id)}
              onOpenMatchingReview={openMatchingReview}
              onRunConsistency={runConsistency}
              onTransitionIssue={transitionAnalysisIssue}
              readOnly={proj.currentUserRole === "VIEWER" || proj.status === "Archived"}
            />
          )}

          {activeScreen === "matching-review" && (
            <MatchingReview projectId={proj.id} proposalId={proposalId ?? null}
              readOnly={!["OWNER", "EDITOR"].includes(proj.currentUserRole ?? "") || proj.status === "Archived"}
              onResolved={async () => { await Promise.all([loadFeedback(proj.id), loadNeeds(proj.id), loadAnalysisData(proj.id)]); }} />
          )}

          {activeScreen === "reports" && <Reports projectId={proj.id} />}

          {activeScreen === "settings" && (
            <ProjectSettings
              project={proj}
              onUpdate={updateActiveProject}
              onArchive={archiveActiveProject}
              onLeave={leaveActiveProject}
            />
          )}
          </RouteContent>
        </div>
      </div>

      <Toaster position="bottom-right" richColors />
    </div>
  );
}

function ProjectWorkspace({ user, onLogout }: { user: AuthUser; onLogout: () => void }) {
  const { tr } = useLanguage();
  const location = useLocation();
  const route = resolveWorkspacePath(location.pathname);
  const projectId = route?.projectId;
  const [result, setResult] = useState<{ id: string; project?: Project; error?: string } | null>(null);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    setResult(null);
    void getProject(projectId).then((project) => {
      if (!cancelled) setResult({ id: projectId, project: toUiProject(project) });
    }).catch((error) => {
      if (!cancelled) setResult({ id: projectId, error: error instanceof ApiError && [403, 404, 422].includes(error.status ?? 0) ? tr.routing.unavailable : tr.routing.projectError });
    });
    return () => { cancelled = true; };
  }, [projectId, retry, tr.routing.projectError, tr.routing.unavailable]);

  if (!route || !projectId) return <RouteState />;
  if (!result || result.id !== projectId) return <RouteState loading />;
  if (!result.project) return <RouteState message={result.error} onRetry={() => setRetry((value) => value + 1)} />;
  return <ReqForgeApp key={projectId} user={user} onLogout={onLogout} initialProject={result.project} screen={route.screen} />;
}

function PublicFeedbackRoute() {
  const { token } = useParams();
  return <RouteContent routeKey={`public:${token}`}><PublicFeedbackPage key={token} token={token!} /></RouteContent>;
}

export default function App() {
  return <LanguageProvider><Routes>
    <Route path="/feedback/:token" element={<PublicFeedbackRoute />} />
    <Route path="*" element={<AuthenticatedApp />} />
  </Routes></LanguageProvider>;
}

function AuthenticatedApp() {
  const { tr } = useLanguage();
  const location = useLocation();
  const navigate = useNavigate();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [sessionLoading, setSessionLoading] = useState(true);
  const [sessionError, setSessionError] = useState(false);
  const [restoreAttempt, setRestoreAttempt] = useState(0);

  const logout = useCallback(() => {
    clearAccessToken();
    setUser(null);
    setSessionLoading(false);
    navigate("/login", { replace: true, state: null });
  }, [navigate]);

  useEffect(() => {
    let cancelled = false;
    const token = getAccessToken();
    const restoreSession = async () => {
      setSessionError(false);
      if (!token) { setSessionLoading(false); return; }
      setSessionLoading(true);
      try {
        const restored = await getCurrentUser();
        if (!cancelled && getAccessToken() === token) setUser(restored);
      } catch (error) {
        if (!cancelled) {
          if (error instanceof ApiError && error.status === 401) {
            clearAccessToken();
            setUser(null);
          } else setSessionError(true);
        }
      } finally {
        if (!cancelled) setSessionLoading(false);
      }
    };
    void restoreSession();
    return () => { cancelled = true; };
  }, [restoreAttempt]);

  useEffect(() => {
    const expired = () => {
      clearAccessToken();
      setUser(null);
      setSessionLoading(false);
    };
    window.addEventListener(UNAUTHORIZED_EVENT, expired);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, expired);
  }, []);

  const returnTo = safeReturnPath(location.state?.from);
  const handleAuthenticated = (response: AuthResponse) => {
    setAccessToken(response.access_token);
    setUser(response.user);
    setSessionLoading(false);
    navigate(returnTo, { replace: true });
  };

  if (sessionLoading) return <RouteState loading />;
  if (sessionError) return <RouteState message={tr.routing.sessionError} onRetry={() => setRestoreAttempt((value) => value + 1)} backTo="/login" />;
  const authPage = location.pathname === "/login" || location.pathname === "/register";
  if (!user) {
    if (!authPage) return <Navigate to="/login" replace state={{ from: safeReturnPath(location.pathname) }} />;
    return <AuthPage key={location.pathname} mode={location.pathname === "/register" ? "register" : "login"} returnTo={returnTo} onAuthenticated={handleAuthenticated} />;
  }
  if (authPage) return <Navigate to={returnTo} replace />;

  return <Routes>
    <Route path="/" element={<Navigate to="/dashboard" replace />} />
    <Route path="/projects" element={<Navigate to="/dashboard" replace />} />
    <Route path="/dashboard" element={<ReqForgeApp key="projects" user={user} onLogout={logout} />} />
    <Route path="/projects/:projectId" element={<ProjectIndex />} />
    {workspaceRoutes.map((route) => <Route key={route.path} path={route.path} element={<ProjectWorkspace user={user} onLogout={logout} />} />)}
    <Route path="*" element={<RouteState />} />
  </Routes>;
}

function ProjectIndex() {
  const { projectId } = useParams();
  const target = projectPath(projectId!);
  return resolveWorkspacePath(target) ? <Navigate to={target} replace /> : <RouteState />;
}
