import { useSearchParams } from "react-router";
import { validValidationId, validationRequirementPath } from "../../utils/validationHistory";
import { ValidationIssueGuidance } from "./ValidationIssueGuidance";
import { RequirementValidationHistory } from "./RequirementValidationHistory";
import { SourceEvidence } from "./SourceEvidence";
import { SourceDocumentPicker, type SourceUploadState } from "./SourceDocumentPicker";
import { useState, useMemo, useEffect, useRef } from "react";
import { Search, Sparkles, AlertTriangle, CheckCircle, X, ChevronRight, Edit2, Loader, Info, ExternalLink, ChevronDown, Plus, Shield, FileText, BookOpen } from "lucide-react";
import { toast } from "sonner";
import { Link } from "react-router";
import { needPath, projectPath, requirementPath } from "../../utils/routing";
import { RouteState } from "./RouteState";
import type { ConfidenceLevel, RequirementStatus, RequirementType, RequirementSourceType, FeedbackItem } from "../data/mockData";
import type { AnalysisRunDto } from "../../types/analysis";
import type {
  RequirementApprovalRequest,
  RequirementCreateRequest,
  RequirementEvidenceDto,
  RequirementIssueDto,
  RequirementRevisionSuggestionDto,
  RequirementTypeDto,
  RequirementUpdateRequest,
  RequirementValidationEvidenceDto,
  RequirementViewModel,
} from "../../types/requirement";
import type { UserNeedViewModel } from "../../types/userNeed";
import { ApiError, getErrorMessage } from "../../services/api";
import { Modal, ConfirmDialog } from "./Modal";
import { SimpleSelect } from "./SimpleSelect";
import { useLanguage } from "../i18n/LanguageContext";
import { RequirementSaveConflict } from "./RequirementSaveConflict";
import { RequirementVersionHistory } from "./RequirementVersionHistory";
import { ReviewHistory } from "./ReviewHistory";
import { getConfidenceDisplay } from "../../utils/confidence";

const statusCfg: Record<RequirementStatus, { bg: string; text: string; dot: string }> = {
  Draft: { bg: "#F1F5F9", text: "#64748B", dot: "#64748B" },
  "Needs Review": { bg: "#FFFBEB", text: "#D97706", dot: "#D97706" },
  Approved: { bg: "#ECFDF5", text: "#059669", dot: "#059669" },
  Rejected: { bg: "#FEF2F2", text: "#DC2626", dot: "#DC2626" },
  Archived: { bg: "#F1F5F9", text: "#94A3B8", dot: "#94A3B8" },
};

const typeCfg: Record<RequirementType, { bg: string; text: string }> = {
  Functional: { bg: "#EFF6FF", text: "#1E3A8A" },
  Usability: { bg: "#F5F3FF", text: "#6D28D9" },
  Interaction: { bg: "#ECFEFF", text: "#0E7490" },
  Accessibility: { bg: "#F0FDF4", text: "#15803D" },
  Security: { bg: "#FEF2F2", text: "#DC2626" },
  Performance: { bg: "#FFF7ED", text: "#C2410C" },
  "Non-functional": { bg: "#FFF7ED", text: "#C2410C" },
  Other: { bg: "#F8FAFC", text: "#64748B" },
};

const sourceCfg: Record<RequirementSourceType, { label: string; bg: string; text: string }> = {
  AI_FROM_USER_NEED: { label: "AI từ nhu cầu người dùng", bg: "#EFF6FF", text: "#1E3A8A" },
  MANUAL: { label: "Thủ công", bg: "#F1F5F9", text: "#64748B" },
  STAKEHOLDER: { label: "Yêu cầu bên liên quan", bg: "#F5F3FF", text: "#6D28D9" },
  POLICY: { label: "Chính sách", bg: "#FEF2F2", text: "#DC2626" },
  COMPLIANCE: { label: "Tuân thủ", bg: "#FEF3C7", text: "#D97706" },
  EXISTING_SPECIFICATION: { label: "Đặc tả hiện có", bg: "#F0FDF4", text: "#15803D" },
  TECHNICAL_CONSTRAINT: { label: "Ràng buộc kỹ thuật", bg: "#F8FAFC", text: "#475569" },
  OTHER: { label: "Khác", bg: "#F8FAFC", text: "#64748B" },
};

const REQ_TYPES: RequirementType[] = ["Functional", "Usability", "Interaction", "Accessibility", "Non-functional"];

function confidenceLabel(level: ConfidenceLevel, tr: ReturnType<typeof useLanguage>["tr"]): string {
  return level === "N/A" ? "N/A" : tr.common[level.toLowerCase() as "high" | "medium" | "low"];
}

function issueTypeLabel(type: string, tr: ReturnType<typeof useLanguage>["tr"]): string {
  const labels: Record<string, string> = {
    MISSING_INFORMATION: tr.requirements.issueMissingInformation,
    AMBIGUITY: tr.requirements.issueAmbiguity,
    INCONSISTENCY: tr.requirements.issueInconsistency,
    CONFLICT: tr.requirements.issueConflict,
  };
  return labels[type] ?? type.replaceAll("_", " ");
}

function requirementTypeLabel(type: RequirementType, tr: ReturnType<typeof useLanguage>["tr"]): string {
  const labels: Record<string, string> = { Functional: tr.requirements.typeFunctional, Usability: tr.requirements.typeUsability, Interaction: tr.requirements.typeInteraction, Accessibility: tr.requirements.typeAccessibility, "Non-functional": tr.requirements.typeNonFunctional };
  return labels[type] ?? type;
}
const REQ_SOURCE_OPTIONS: { value: RequirementSourceType; label: string }[] = [
  { value: "STAKEHOLDER", label: "Stakeholder Request" },
  { value: "EXISTING_SPECIFICATION", label: "Existing Specification" },
  { value: "POLICY", label: "Security Policy" },
  { value: "COMPLIANCE", label: "Compliance" },
  { value: "TECHNICAL_CONSTRAINT", label: "SLA / Technical Constraint" },
  { value: "MANUAL", label: "Manual Requirement" },
  { value: "OTHER", label: "Other" },
];

function toRequirementTypeDto(type: RequirementType): RequirementTypeDto {
  if (type === "Usability") return "USABILITY";
  if (type === "Interaction") return "INTERACTION";
  if (type === "Accessibility") return "ACCESSIBILITY";
  if (type === "Non-functional") return "NON_FUNCTIONAL";
  return "FUNCTIONAL";
}

function formatRequirementDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  }).format(date);
}

function formatRetrievalScore(value: number | string | null): string {
  if (value === null) return "—";
  const score = Number(value);
  return Number.isFinite(score) ? score.toFixed(4) : String(value);
}

function feedbackStatusLabel(
  status: RequirementValidationEvidenceDto["feedback_status"],
  tr: ReturnType<typeof useLanguage>["tr"],
): string {
  if (status === "NEW") return tr.requirements.feedbackNewStatus;
  if (status === "ANALYZED") return tr.requirements.feedbackAnalyzedStatus;
  if (status === "ARCHIVED") return tr.requirements.feedbackArchivedStatus;
  return "—";
}

interface ReqDetailProps {
  projectId: string;
  req: RequirementViewModel;
  needs: UserNeedViewModel[];
  feedback: FeedbackItem[];
  validationIssues: RequirementIssueDto[];
  evidence: RequirementEvidenceDto | null;
  issuesLoading: boolean;
  issuesError: string | null;
  actionBusy: boolean;
  onBack: () => void;
  onUpdate: (changes: RequirementUpdateRequest, ifMatch: string) => Promise<boolean>;
  onApprove: (payload: RequirementApprovalRequest) => Promise<boolean>;
  onReject: () => Promise<boolean>;
  onArchive: () => Promise<boolean>;
  onReopen: () => Promise<boolean>;
  onTransitionIssue: (issueId: string, action: "resolve" | "dismiss") => Promise<void>;
  onRetryIssues: () => Promise<void>;
  onCreateRevisionSuggestion: (issueIds: string[]) => Promise<RequirementRevisionSuggestionDto>;
  onValidate: (signal: AbortSignal) => Promise<AnalysisRunDto>;
  reviewHistoryRefreshToken: number;
  readOnly: boolean;
}

// ─── AI Validation types ───────────────────────────────────────────────────────
type ValidationStatus = "idle" | "running" | "complete" | "outdated" | "error";

// ─── ReqDetail component ───────────────────────────────────────────────────────
function ReqDetail({
  projectId,
  req,
  needs,
  feedback,
  validationIssues,
  evidence,
  issuesLoading,
  issuesError,
  actionBusy,
  onBack,
  onUpdate,
  onApprove,
  onReject,
  onArchive,
  onReopen,
  onTransitionIssue,
  onRetryIssues,
  onCreateRevisionSuggestion,
  onValidate,
  reviewHistoryRefreshToken,
  readOnly,
}: ReqDetailProps) {
  const { tr } = useLanguage();
  const [validationParams] = useSearchParams();
  const focusIssueId = validationParams.get("validation_issue");
  const contextRunId = validationParams.get("validation_run");

  // Edit state
  const [editing, setEditing] = useState(false);
  const [saveConflict, setSaveConflict] = useState<412 | 428 | null>(null);
  const [editTitle, setEditTitle] = useState(req.title);
  const [editDesc, setEditDesc] = useState(req.description);
  const [editETag, setEditETag] = useState(req.contentETag);
  const [revisionETag, setRevisionETag] = useState(req.contentETag);
  const [editType, setEditType] = useState<RequirementType>(req.type);

  // AI Validation state
  const [validationProgress, setValidationStatus] = useState<ValidationStatus>(
    req.latestValidationRunId ? (req.validationOutdated ? "outdated" : "complete") : "idle",
  );
  const validationStatus: ValidationStatus = validationProgress === "running" || validationProgress === "error"
    ? validationProgress : req.latestValidationRunId ? req.validationOutdated ? "outdated" : "complete" : "idle";
  const [validationError, setValidationError] = useState<string | null>(null);
  const [expandedIssues, setExpandedIssues] = useState<Set<string>>(new Set());
  const [historicalIssuesOpen, setHistoricalIssuesOpen] = useState(false);
  const [selectedIssueIds, setSelectedIssueIds] = useState<Set<string>>(new Set());
  const [revisionPreview, setRevisionPreview] = useState<RequirementRevisionSuggestionDto | null>(null);
  const [revisionDraft, setRevisionDraft] = useState("");
  const [revisionLoading, setRevisionLoading] = useState(false);
  const validationControllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    setValidationStatus(
      req.latestValidationRunId ? (req.validationOutdated ? "outdated" : "complete") : "idle",
    );
  }, [req.id, req.latestValidationRunId, req.validationOutdated]);

  useEffect(() => setSelectedIssueIds(new Set()), [req.id, req.latestValidationRunId]);
  useEffect(() => setHistoricalIssuesOpen(false), [req.id]);

  useEffect(() => () => validationControllerRef.current?.abort(), []);
  useEffect(() => {
    if (!validValidationId(focusIssueId)) return;
    const issue = validationIssues.find(item => item.id === focusIssueId && (!contextRunId || item.source_analysis_run_id === contextRunId));
    if (!issue) return;
    if (!req.latestValidationRunId || issue.source_analysis_run_id !== req.latestValidationRunId) {
      setHistoricalIssuesOpen(true);
    }
    setExpandedIssues(current => new Set([...current, issue.id]));
    const card = document.getElementById(`validation-issue-${issue.id}`);
    card?.scrollIntoView({ block: "center", behavior: "smooth" });
    card?.focus({ preventScroll: true });
  }, [focusIssueId, contextRunId, validationIssues, req.latestValidationRunId]);
  useEffect(() => {
    if (!historicalIssuesOpen || !validValidationId(focusIssueId)) return;
    const issue = validationIssues.find(item => item.id === focusIssueId && (!contextRunId || item.source_analysis_run_id === contextRunId));
    if (!issue) return;
    const card = document.getElementById(`validation-issue-${issue.id}`);
    card?.scrollIntoView({ block: "center", behavior: "smooth" });
    card?.focus({ preventScroll: true });
  }, [historicalIssuesOpen, focusIssueId, contextRunId, validationIssues]);
  const beginEdit = () => {
    setSaveConflict(null); setEditETag(req.contentETag); setEditTitle(req.title);
    setEditDesc(req.description); setEditType(req.type); setEditing(true);
  };


  // Modal state
  const [rejectModalOpen, setRejectModalOpen] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [rejectNote, setRejectNote] = useState("");
  const [approveWarningOpen, setApproveWarningOpen] = useState(false);
  const [approvalNote, setApprovalNote] = useState("");
  const [archiveConfirmOpen, setArchiveConfirmOpen] = useState(false);

  // Derived
  const sc = statusCfg[req.status];
  const tc = typeCfg[req.type];
  const confidence = getConfidenceDisplay(req.confidenceScore);
  const sourceNeed = needs.find((n) => n.id === req.sourceNeedId);
  const groupingValidationEvidence = req.validationEvidence.filter(
    (item) => item.evidence_origin === "GROUPING_EVIDENCE",
  );
  const openHighIssues = validationIssues.filter((issue) => issue.severity === "HIGH" && issue.status === "OPEN");
  // Presentation only: preserve the existing approval guard and all source records.
  const latestIssues = req.latestValidationRunId
    ? validationIssues.filter(issue => issue.source_analysis_run_id === req.latestValidationRunId)
    : [];
  const currentIssues = [...latestIssues.filter(issue => issue.status === "OPEN"), ...latestIssues.filter(issue => issue.status !== "OPEN")];
  const historicalIssues = validationIssues.filter(issue => !req.latestValidationRunId || issue.source_analysis_run_id !== req.latestValidationRunId);
  const openIssueCount = currentIssues.filter((issue) => issue.status === "OPEN").length;
  const issueCount = currentIssues.length;
  const independentValidationEvidence = req.validationEvidence.filter(
    (item: RequirementValidationEvidenceDto) =>
      item.evidence_origin === "VALIDATION_EVIDENCE"
      && (item.validation_relation === "SUPPORTS" || item.validation_relation === "CONTRADICTS"),
  );

  const rejectReasons = [
    "Incorrect interpretation",
    "Unsupported assumption",
    "Missing important information",
    "Duplicate requirement",
    "Out of scope",
    "Other",
  ];

  // ─── Handlers ────────────────────────────────────────────────────────────────
  const handleRunValidation = async () => {
    if (validationStatus === "running") return;
    const controller = new AbortController();
    validationControllerRef.current = controller;
    setValidationStatus("running");
    setValidationError(null);
    try {
      const run = await onValidate(controller.signal);
      if (run.status !== "COMPLETED") {
        throw new Error(run.error_message || "Requirement validation failed.");
      }
      setValidationStatus("complete");
      toast.success("AI validation completed");
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") return;
      const message = getErrorMessage(error, "Requirement validation failed.");
      setValidationError(message);
      setValidationStatus("error");
      toast.error(message);
    } finally {
      validationControllerRef.current = null;
    }
  };

  const openRevisionPreview = (result: RequirementRevisionSuggestionDto) => {
    setSaveConflict(null);
    setRevisionETag(req.contentETag);
    setRevisionPreview(result);
    setRevisionDraft(result.suggested_requirement);
  };

  const applySingleSuggestion = (issue: RequirementIssueDto) => {
    openRevisionPreview({
      current_requirement: req.description,
      suggested_requirement: issue.suggested_requirement || req.description,
      addressed_issues: [issue.id],
      conflict: null,
    });
  };

  const createBulkRevision = async () => {
    if (selectedIssueIds.size === 0 || revisionLoading) return;
    setRevisionLoading(true);
    try {
      openRevisionPreview(await onCreateRevisionSuggestion(Array.from(selectedIssueIds)));
    } catch (error) {
      toast.error(getErrorMessage(error, tr.requirements.revisionError));
    } finally {
      setRevisionLoading(false);
    }
  };

  const saveContent = async (changes: RequirementUpdateRequest, etag: string | null) => {
    setSaveConflict(null);
    if (!etag) { setSaveConflict(428); return false; }
    try { return await onUpdate(changes, etag); }
    catch (failure) {
      if (failure instanceof ApiError && (failure.status === 412 || failure.status === 428)) {
        setSaveConflict(failure.status);
        return false;
      }
      return false;
    }
  };

  const saveRevision = async () => {
    if (!revisionPreview || !revisionDraft.trim()) return;
    const saved = await saveContent({ description: revisionDraft.trim() }, revisionETag);
    if (!saved) return;
    setRevisionPreview(null);
    setSelectedIssueIds(new Set());
    toast.success(tr.requirements.contentSaved);
  };

  const handleSave = async () => {
    const saved = await saveContent({
      title: editTitle.trim(),
      description: editDesc.trim(),
      type: toRequirementTypeDto(editType),
    }, editETag);
    if (!saved) return;
    setEditing(false);
    toast.success(tr.requirements.contentSaved);
  };

  const handleApprove = async () => {
    if (req.validationOutdated) {
      toast.error(tr.requirements.validationOutdatedMsg);
      return;
    }
    if (openHighIssues.length > 0) {
      setApproveWarningOpen(true);
    } else {
      if (await onApprove({
        acknowledge_outdated_validation: false,
        acknowledge_open_high_issues: false,
        review_note: approvalNote.trim() || null,
      })) toast.success("Requirement approved");
    }
  };

  const handleApproveAnyway = async () => {
    if (req.validationOutdated) { toast.error(tr.requirements.validationOutdatedMsg); return; }
    if (openHighIssues.length && !approvalNote.trim()) {
      toast.error("Cần nhập lý do phê duyệt khi còn vấn đề High chưa đóng."); return;
    }
    if (await onApprove({
      acknowledge_outdated_validation: false,
      acknowledge_open_high_issues: openHighIssues.length > 0,
      review_note: approvalNote.trim() || null,
    })) {
      toast.success("Requirement approved with unresolved validation issue");
      setApproveWarningOpen(false);
    }
  };

  const handleReopen = async (): Promise<void> => {
    if (await onReopen()) toast.success(tr.requirements.reopened);
  };

  const handleRejectConfirm = async () => {
    if (await onReject()) {
      toast.success("Requirement rejected");
      setRejectModalOpen(false);
      onBack();
    }
  };

  const toggleIssue = (id: string) => {
    setExpandedIssues((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const renderValidationIssue = (issue: RequirementIssueDto) => {
    const isHistorical = !req.latestValidationRunId || issue.source_analysis_run_id !== req.latestValidationRunId;
    const ss =
      issue.severity === "HIGH"
        ? { bg: "#FEF2F2", color: "#DC2626" }
        : issue.severity === "MEDIUM"
        ? { bg: "#FEF3C7", color: "#D97706" }
        : { bg: "#EFF6FF", color: "#1E3A8A" };
    const expanded = expandedIssues.has(issue.id);
    const hasMore = !!(issue.suggestion || issue.suggested_change || issue.suggested_requirement || issue.confidence !== null);
    const isClosed = issue.status !== "OPEN";
    const borderColor = isHistorical || isClosed
      ? "#E2E8F0"
      : issue.severity === "HIGH"
      ? "#FCA5A5"
      : "#FDE68A";
    const severityLabel = issue.severity === "HIGH" ? tr.common.high : issue.severity === "MEDIUM" ? tr.common.medium : tr.common.low;
    return (
      <div
        key={issue.id}
        id={`validation-issue-${issue.id}`}
        tabIndex={-1}
        data-validation-issue={issue.id}
        className="rounded-lg p-3.5 focus:outline focus:outline-2 focus:outline-blue-500"
        style={{
          background: isHistorical || isClosed ? "#F8FAFC" : "#FFF",
          border: `1px solid ${borderColor}`,
          opacity: isHistorical || isClosed ? 0.8 : 1,
        }}
      >
        <div className="flex items-center gap-2 mb-2 flex-wrap">
          {!readOnly && !isHistorical && !isClosed && !req.validationOutdated && issue.source_analysis_run_id === req.latestValidationRunId && (
            <input
              type="checkbox"
              aria-label={issueTypeLabel(issue.issue_type, tr)}
              checked={selectedIssueIds.has(issue.id)}
              onChange={(event) => setSelectedIssueIds((current) => {
                const next = new Set(current);
                if (event.target.checked) next.add(issue.id); else next.delete(issue.id);
                return next;
              })}
            />
          )}
          <span
            className="px-1.5 py-0.5 rounded"
            style={{
              background: ss.bg,
              color: ss.color,
              fontSize: "10px",
              fontWeight: 700,
            }}
          >
            {severityLabel}
          </span>
          <span
            style={{
              fontSize: "10.5px",
              fontWeight: 600,
              color: "#64748B",
              fontFamily: "var(--font-mono)",
              letterSpacing: "0.03em",
            }}
          >
            {issueTypeLabel(issue.issue_type, tr)}
          </span>
          {isClosed && (
            <span
              className="ml-auto flex-shrink-0 px-2 py-0.5 rounded-full"
              style={{
                background: "#DCFCE7",
                color: "#059669",
                fontSize: "10px",
                fontWeight: 600,
              }}
            >
              {issue.status === "RESOLVED" ? tr.requirements.resolvedBadge : tr.requirements.dismissedBadge}
            </span>
          )}
        </div>

        <div className="mb-3 space-y-1 break-all text-xs text-slate-600">
          <p className="font-semibold">{isHistorical ? "Issue lịch sử — không phải kết quả CURRENT" : req.validationOutdated ? "Lần Validation mới nhất — OUTDATED" : "Issue của Validation hiện tại — CURRENT"}</p>
          {validValidationId(issue.source_analysis_run_id) ? <Link className="text-blue-800 underline" to={validationRequirementPath(projectId, req.id, null, issue.source_analysis_run_id) + "#validation-history"}>AnalysisRun: {issue.source_analysis_run_id}</Link> : <p>AnalysisRun: chưa có thông tin nguồn; không xác minh là Issue hiện tại.</p>}
          {isHistorical && <p>Trạng thái hiện ghi nhận: {issue.status}. Gợi ý cũ chỉ để truy vết; xem snapshot AnalysisRun để biết kết quả nguyên bản.</p>}
        </div>
        <ValidationIssueGuidance historical={isHistorical} issue={{ problematicText: issue.evidence, reason: issue.description, severity: issue.severity, suggestion: issue.suggestion, suggestedChange: issue.suggested_change, suggestedRequirement: issue.suggested_requirement }} />

        {hasMore && (
          <button
            onClick={() => toggleIssue(issue.id)}
            className="flex items-center gap-1 mt-1.5 hover:opacity-70 transition-opacity"
            style={{ fontSize: "11px", color: "#64748B" }}
          >
            <ChevronDown
              size={12}
              style={{
                transform: expanded ? "rotate(180deg)" : "none",
                transition: "transform 0.15s",
              }}
            />
            {expanded ? tr.requirements.showLess : tr.requirements.showMore}
          </button>
        )}

        {expanded && (
          <div className="mt-2 space-y-2">
            {issue.suggested_requirement && <button onClick={() => void navigator.clipboard?.writeText(issue.suggested_requirement ?? "")} className="text-[10px] font-semibold text-emerald-800 hover:underline">{tr.requirements.copySuggestion}</button>}
            {(() => {
              const issueConfidence = getConfidenceDisplay(issue.confidence);
              return (
                <p style={{ fontSize: "11.5px", color: "#64748B" }}>
                  {tr.requirements.confidence}: {issueConfidence.percentage === null
                    ? "N/A"
                    : `${confidenceLabel(issueConfidence.level, tr)} (${issueConfidence.percentage}%)`}
                </p>
              );
            })()}
            {!readOnly && !isHistorical && !isClosed && (
              <div className="flex gap-2 pt-1 flex-wrap">
                {issue.suggested_requirement && !req.validationOutdated && issue.source_analysis_run_id === req.latestValidationRunId && (
                  <button
                    disabled={actionBusy}
                    onClick={() => applySingleSuggestion(issue)}
                    className="rounded-md px-2 py-1 text-white disabled:opacity-60"
                    style={{ background: "#1E3A8A", fontSize: "11px" }}
                  >
                    {tr.requirements.applySuggestion}
                  </button>
                )}
                <button
                  disabled={actionBusy}
                  onClick={() => void onTransitionIssue(issue.id, "resolve")}
                  className="rounded-md px-2 py-1 text-white disabled:opacity-60"
                  style={{ background: "#059669", fontSize: "11px" }}
                >
                  {tr.requirements.resolve}
                </button>
                <button
                  disabled={actionBusy}
                  onClick={() => void onTransitionIssue(issue.id, "dismiss")}
                  className="rounded-md border px-2 py-1 disabled:opacity-60"
                  style={{ borderColor: "var(--border)", color: "#64748B", fontSize: "11px" }}
                >
                  {tr.requirements.dismiss}
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="px-6 py-5 max-w-7xl mx-auto">
        {/* Top bar: breadcrumb left, approve/reject right */}
        <div className="flex items-center justify-between mb-5">
          <div className="flex items-center gap-1.5">
            <Link
              to={projectPath(projectId, "requirements")}
              className="transition-colors hover:opacity-70"
              style={{ fontSize: "13px", color: "#94A3B8" }}
            >
              {tr.nav.requirements}
            </Link>
            <ChevronRight size={12} style={{ color: "#CBD5E1" }} />
            <span style={{ fontSize: "13px", color: "#64748B", fontWeight: 500 }}>
              {tr.requirements.detailBreadcrumb}
            </span>
          </div>
          {!editing && !readOnly && (
            <div className="flex items-center gap-2">
              {req.status === "Needs Review" && !req.validationOutdated && (
                <button
                  onClick={() => void handleApprove()}
                  disabled={actionBusy}
                  className="flex items-center gap-2 px-4 py-2 rounded-xl text-white hover:opacity-90 disabled:opacity-60 transition-all"
                  style={{ background: "#059669", fontSize: "13px", fontWeight: 500 }}
                >
                  <CheckCircle size={13} /> {tr.requirements.approve}
                </button>
              )}
              {req.status === "Approved" && (
                <button onClick={() => void handleReopen()} disabled={actionBusy} className="flex items-center gap-2 px-3 py-2 rounded-xl border hover:bg-gray-50 disabled:opacity-60" style={{ borderColor: "#BFDBFE", color: "#1D4ED8", fontSize: "13px", fontWeight: 500 }}>
                  <Edit2 size={12} /> {tr.requirements.reopen}
                </button>
              )}
              {req.status !== "Archived" && (
                <button
                  onClick={() => setArchiveConfirmOpen(true)}
                  disabled={actionBusy}
                  className="flex items-center gap-2 px-3 py-2 rounded-xl border hover:bg-gray-50 disabled:opacity-60"
                  style={{ borderColor: "var(--border)", fontSize: "13px", color: "#64748B" }}
                >
                  {tr.common.archive}
                </button>
              )}
              {req.status === "Needs Review" && (
                <button
                  onClick={() => setRejectModalOpen(true)}
                  disabled={actionBusy}
                  className="flex items-center gap-2 px-4 py-2 rounded-xl border hover:bg-red-50 disabled:opacity-60 transition-colors"
                  style={{ borderColor: "#FCA5A5", fontSize: "13px", color: "#DC2626" }}
                >
                  {tr.requirements.reject}
                </button>
              )}
            </div>
          )}
        </div>

        <section data-validation-next-steps className="mb-5 space-y-3 rounded-lg border border-blue-200 bg-blue-50 p-4" aria-label="Quy trình chỉnh sửa sau Validation">
          <h3 className="text-sm font-semibold text-blue-950">Xem Issue → BA chỉnh sửa → Lưu → Validation lại → Kiểm tra kết quả</h3>
          <p role="status" className="text-sm text-blue-950">{!req.latestValidationRunId ? "Chưa có Validation: cần chạy Validation trước khi Approve." : req.validationOutdated ? "Validation OUTDATED: nội dung hiện tại chưa được xác minh. Chạy Validation lại trước khi Approve." : "Kết quả Validation hiện tại: CURRENT. Kiểm tra các Issue còn tồn tại và chính sách phê duyệt."}</p>
          {contextRunId && contextRunId !== req.latestValidationRunId && <p className="text-xs text-amber-900">Bạn mở từ một lần chạy lịch sử. Xem snapshot bên dưới; không áp dụng gợi ý cũ như kết quả CURRENT.</p>}
          <p className="text-xs text-slate-700">Gợi ý AI chỉ để BA xem xét. Lưu không tự Validate, đóng Issue hay Approve. Với HIGH Issue OPEN trong kết quả CURRENT, vẫn cần xác nhận rủi ro và nhập lý do theo Approval Gate.</p>
          {readOnly ? <p className="text-xs">Bạn chỉ có quyền đọc. Cần EDITOR/OWNER để chỉnh sửa và chạy Validation.</p> : <div className="flex flex-wrap items-center gap-3">
            {(req.status === "Draft" || req.status === "Needs Review") && <button className="rounded border border-blue-300 bg-white px-3 py-2 text-xs font-semibold" disabled={editing || actionBusy} onClick={beginEdit}>Chỉnh sửa Requirement</button>}
            <button className="rounded bg-blue-900 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50" disabled={editing || actionBusy || validationStatus === "running"} onClick={() => void handleRunValidation()}>Chạy Validation lại</button>
            {editing && <span className="text-xs">Lưu hoặc hủy bản nháp trước khi chạy Validation.</span>}
            {req.status === "Approved" && <p className="text-xs">Requirement đã Approve: cần dùng Reopen theo nghiệp vụ trước khi chỉnh sửa.</p>}
          </div>}
        </section>
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          {/* ─── LEFT COLUMN ──────────────────────────────────────────────── */}
          <div className="rounded-lg border p-5" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
            {/* Badges row */}
            <div className="flex items-center gap-2 mb-4 flex-wrap">
              <span style={{ fontSize: "12px", fontFamily: "var(--font-mono)", fontWeight: 600, color: "#64748B" }}>
                {req.id}
              </span>
              <span
                className="px-2 py-0.5 rounded-md"
                style={{ background: sc.bg, color: sc.text, fontSize: "11px", fontWeight: 600 }}
              >
                {(tr.status as Record<string, string>)[req.status] ?? req.status}
              </span>
              {editing ? (
                <select
                  value={editType}
                  onChange={(e) => setEditType(e.target.value as RequirementType)}
                  className="rounded border px-2 py-0.5 outline-none"
                  style={{ fontSize: "12px", borderColor: "var(--border)", background: "#F8FAFC" }}
                >
                  {REQ_TYPES.map((t) => (
                    <option key={t} value={t}>{requirementTypeLabel(t, tr)}</option>
                  ))}
                </select>
              ) : (
                <span
                  className="px-2 py-0.5 rounded-md"
                  style={{ background: tc.bg, color: tc.text, fontSize: "11px", fontWeight: 500 }}
                >
                  {requirementTypeLabel(req.type, tr)}
                </span>
              )}
            </div>

            {/* Title / Description */}
            {editing ? (
              <div className="space-y-3 mb-4">
                {saveConflict && <RequirementSaveConflict status={saveConflict} projectId={projectId} requirementId={req.id} />}
                <input
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  className="w-full rounded-md border px-3 py-2 outline-none"
                  style={{ borderColor: "#1E3A8A", fontSize: "15px", fontWeight: 600, color: "var(--foreground)" }}
                />
                <textarea
                  value={editDesc}
                  onChange={(e) => setEditDesc(e.target.value)}
                  rows={4}
                  className="w-full rounded-md border px-3 py-2 outline-none resize-none"
                  style={{ borderColor: "#1E3A8A", fontSize: "13px" }}
                />
              </div>
            ) : (
              <>
                <h2
                  style={{
                    fontSize: "17px",
                    fontWeight: 600,
                    color: "var(--foreground)",
                    letterSpacing: "-0.02em",
                    marginBottom: "10px",
                  }}
                >
                  {req.title}
                </h2>
                <div
                  className="rounded-lg p-4 mb-4"
                  style={{ background: "#F8FAFC", border: "1px solid var(--border)" }}
                >
                  <p style={{ fontSize: "13px", color: "#1E293B", lineHeight: 1.65 }}>{req.description}</p>
                </div>
              </>
            )}

            {/* Metadata */}
            <div className="space-y-2.5 mb-5">
              {[
                { label: tr.requirements.type, value: requirementTypeLabel(req.type, tr) },
                { label: tr.versions.title, value: req.currentVersionNumber === null ? tr.versions.unknown : tr.versions.version(req.currentVersionNumber) },
                { label: tr.requirements.status, value: (tr.status as Record<string, string>)[req.status] ?? req.status },
                { label: tr.requirements.confidence, value: confidence.percentage === null ? "N/A" : `${confidenceLabel(confidence.level, tr)} (${confidence.percentage}%)` },
                { label: tr.requirements.sourceLabel, value: sourceCfg[req.sourceType ?? 'AI_FROM_USER_NEED']?.label ?? req.sourceType },
                ...(req.sourceType === "AI_FROM_USER_NEED" || !req.sourceType ? [{
                  label: tr.requirements.sourceNeedLabel,
                  value: sourceNeed ? `${sourceNeed.id} — ${sourceNeed.title}` : req.sourceNeedId ?? "—",
                }] : []),
                ...(req.sourceReference ? [{ label: tr.common.reference, value: req.sourceReference }] : []),
                { label: tr.requirements.createdAt, value: formatRequirementDate(req.createdAt) },
                { label: tr.requirements.updatedAtLabel, value: formatRequirementDate(req.updatedAt) },
              ].map((f) => (
                <div key={f.label} className="flex items-start gap-3">
                  <span style={{ fontSize: "12px", color: "#94A3B8", width: "90px", flexShrink: 0 }}>{f.label}</span>
                  <span style={{ fontSize: "12.5px", color: "var(--foreground)" }}>{f.value}</span>
                </div>
              ))}
            </div>

            {/* Action buttons */}
            {!readOnly && <div
              className="flex items-center gap-2 pt-4 border-t flex-wrap"
              style={{ borderColor: "var(--border)" }}
            >
              {editing ? (
                <>
                  <button
                    onClick={() => void handleSave()}
                    disabled={actionBusy || !editTitle.trim() || !editDesc.trim()}
                    className="flex items-center gap-2 px-4 py-2 rounded-md text-white hover:opacity-90 disabled:opacity-60 transition-all"
                    style={{ background: "#059669", fontSize: "13px", fontWeight: 500 }}
                  >
                    {tr.requirements.save}
                  </button>
                  <button
                    onClick={() => {
                      setEditing(false);
                      setSaveConflict(null);
                      setEditTitle(req.title);
                      setEditDesc(req.description);
                      setEditType(req.type);
                    }}
                    className="px-4 py-2 rounded-md border hover:bg-gray-50"
                    style={{ borderColor: "var(--border)", fontSize: "13px" }}
                  >
                    {tr.requirements.cancel}
                  </button>
                </>
              ) : (
                <>
                  {(req.status === "Draft" || req.status === "Needs Review") && (
                    <button
                      onClick={beginEdit}
                      disabled={actionBusy}
                      className="flex items-center gap-2 px-3.5 py-2 rounded-xl border hover:bg-gray-50 disabled:opacity-60 transition-colors"
                      style={{ borderColor: "var(--border)", fontSize: "13px" }}
                    >
                      <Edit2 size={12} /> {tr.requirements.edit}
                    </button>
                  )}
                  <button
                    onClick={handleRunValidation}
                    disabled={validationStatus === "running"}
                    className="flex items-center gap-2 px-3.5 py-2 rounded-xl text-white hover:opacity-90 disabled:opacity-60 transition-all"
                    style={{ background: "var(--primary)", border: "1.5px solid #60A5FA", fontSize: "13px", fontWeight: 500 }}
                  >
                    {validationStatus === "running" ? (
                      <Loader size={12} className="animate-spin" />
                    ) : (
                      <Sparkles size={12} />
                    )}
                    {validationStatus === "running" ? tr.requirements.validatingStatus : req.validationOutdated && req.latestValidationRunId ? tr.requirements.rerunValidation : tr.requirements.runValidation}
                  </button>
                </>
              )}
            </div>}
          </div>

          {/* ─── RIGHT COLUMN — AI Review ──────────────────────────────────── */}
          <div className="rounded-lg border" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
            {/* Header */}
            <div
              className="flex items-center gap-2 px-5 py-4 border-b"
              style={{ borderColor: "var(--border)" }}
            >
              <Sparkles size={13} style={{ color: "#1E3A8A" }} />
              <h3 style={{ fontSize: "14px", fontWeight: 600, color: "var(--foreground)" }}>ReqForge AI Review</h3>
            </div>

            <div className="p-5 space-y-4">
              {validationStatus === "running" ? (
                /* ── Running state ── */
                <div className="flex flex-col items-center justify-center py-12 space-y-3">
                  <Loader size={24} className="animate-spin" style={{ color: "#1E3A8A" }} />
                  <p style={{ fontSize: "13px", color: "#64748B", textAlign: "center" }}>
                    {tr.requirements.validatingMsg}
                  </p>
                </div>
              ) : (
                <>
                  {/* ── Outdated warning banner (shown at top) ── */}
                  {validationStatus === "outdated" && req.status === "Approved" && (
                    <p role="status" className="mb-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">{tr.requirements.historicalValidationUnverified}</p>
                  )}
                  {validationStatus === "outdated" && req.status !== "Approved" && (
                    <div
                      className="rounded-lg p-4"
                      style={{ background: "#FFFBEB", border: "1px solid #FDE68A" }}
                    >
                      <div className="flex items-start gap-3">
                        <AlertTriangle
                          size={14}
                          style={{ color: "#D97706", flexShrink: 0, marginTop: "2px" }}
                        />
                        <div className="flex-1">
                          <p
                            style={{
                              fontSize: "10px",
                              fontWeight: 700,
                              color: "#D97706",
                              textTransform: "uppercase",
                              letterSpacing: "0.08em",
                              marginBottom: "3px",
                            }}
                          >
                            {tr.requirements.validationOutdated}
                          </p>
                          <p
                            style={{
                              fontSize: "12.5px",
                              color: "#92400E",
                              lineHeight: 1.5,
                              marginBottom: "8px",
                            }}
                          >
                            {tr.requirements.validationOutdatedMsg}
                          </p>
                          {!readOnly && <button
                            onClick={handleRunValidation}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-md text-white hover:opacity-90 transition-all"
                            style={{ background: "#D97706", fontSize: "12px", fontWeight: 500 }}
                          >
                            <Sparkles size={11} /> {tr.requirements.rerunValidation}
                          </button>}
                        </div>
                      </div>
                    </div>
                  )}

                  {validationStatus === "complete" || validationStatus === "outdated" || validationStatus === "error" || historicalIssues.length > 0 ? (
                    <>
                      {/* Section A — Validation Summary */}
                      <div
                        data-validation-summary
                        className="rounded-lg p-4"
                        style={{ background: "#EFF6FF", border: "1px solid #BFDBFE" }}
                      >
                        <p
                          style={{
                            fontSize: "10px",
                            fontWeight: 700,
                            color: "#93C5FD",
                            textTransform: "uppercase",
                            letterSpacing: "0.08em",
                            marginBottom: "5px",
                          }}
                        >
                          {tr.requirements.summaryLabel}
                        </p>
                        <div className="flex items-center justify-between">
                          <p style={{ fontSize: "13px", fontWeight: 600, color: "#1E3A8A" }}>
                            {validationStatus === "error" ? tr.requirements.validationFailed : !req.latestValidationRunId ? "Chưa có lần Validation mới nhất được xác minh" : validationStatus === "outdated" ? tr.requirements.validationOutdated : tr.requirements.validationComplete}
                          </p>
                        </div>
                        <p style={{ fontSize: "12px", color: "#1E3A8A", marginTop: "4px" }}>
                          {validationStatus === "error"
                            ? validationError
                            : !req.latestValidationRunId ? "Các Issue chưa gắn được với kết quả mới nhất được giữ trong nhóm lịch sử/chưa xác minh nguồn." : issueCount === 0 ? tr.requirements.noIssuesSummary : `${tr.requirements.issuesSummary(issueCount)} — ${
                                  currentIssues.filter((issue) => issue.severity === "HIGH").length
                                } ${tr.common.high}, ${
                                  currentIssues.filter((issue) => issue.severity === "MEDIUM").length
                                } ${tr.common.medium}`}
                        </p>
                      </div>

                      {/* Section B — Source Evidence OR Source Information */}
                      {req.sourceType === "AI_FROM_USER_NEED" || !req.sourceType ? (
                        <div className="rounded-lg p-4" style={{ background: "#F8FAFC", border: "1px solid var(--border)" }}>
                          <p style={{ fontSize: "11px", fontWeight: 600, color: "#94A3B8", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: "8px" }}>
                            {tr.requirements.sourceEvidenceLabel}
                          </p>
                          {sourceNeed ? (
                            <div>
                              <div className="px-3 py-2 rounded-md mb-2" style={{ background: "#EFF6FF" }}>
                                <span style={{ fontSize: "11.5px", fontFamily: "var(--font-mono)", fontWeight: 600, color: "#1E3A8A" }}>{sourceNeed.id}</span>
                                <Link to={needPath(projectId, sourceNeed.id)} style={{ fontSize: "12px", color: "#1E3A8A" }}> — {sourceNeed.title}</Link>
                              </div>
                            </div>
                          ) : (
                            <p style={{ fontSize: "12.5px", color: "#94A3B8" }}>{tr.requirements.noLinkedNeed}</p>
                          )}
                          <p className="mt-2 text-xs text-slate-500">{tr.requirements.supportingFeedback} · {tr.requirements.validationEvidenceSnapshot}</p>
                          <div className="mt-2 space-y-2">
                            {groupingValidationEvidence.map((item, index) => <div key={`${item.feedback_id}-${index}`} className="rounded-md border bg-white p-2 text-xs text-slate-700">
                              <p>{item.feedback_content ?? tr.requirements.validationEvidenceUnavailable}</p>
                              <SourceEvidence projectId={projectId} subject={{ requirement_id: req.id, validation_run_id: req.latestValidationRunId ?? "", validation_feedback_id: item.feedback_id }} />
                              <p className="mt-1 text-[10.5px] text-slate-500">{tr.requirements.validationEvidenceStatus}: {feedbackStatusLabel(item.feedback_status, tr)}</p>
                            </div>)}
                          </div>
                        </div>
                      ) : (
                        <div className="rounded-lg p-4" style={{ background: "#F8FAFC", border: "1px solid var(--border)" }}>
                          <p style={{ fontSize: "11px", fontWeight: 600, color: "#94A3B8", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: "8px" }}>
                            {tr.requirements.sourceLabel}
                          </p>
                          <div className="space-y-2">
                            <div className="flex items-center gap-2">
                              <span className="px-2 py-0.5 rounded-md" style={{ background: sourceCfg[req.sourceType].bg, color: sourceCfg[req.sourceType].text, fontSize: "11px", fontWeight: 600 }}>
                                {sourceCfg[req.sourceType].label}
                              </span>
                            </div>
                            {req.sourceReference && (
                              <div className="flex items-center gap-2 px-3 py-2 rounded-md" style={{ background: "#EFF6FF", border: "1px solid #BFDBFE" }}>
                                <FileText size={12} style={{ color: "#1E3A8A", flexShrink: 0 }} />
                                <span style={{ fontSize: "12px", fontFamily: "var(--font-mono)", fontWeight: 600, color: "#1E3A8A" }}>{req.sourceReference}</span>
                              </div>
                            )}
                            {req.additionalContext && (
                              <p style={{ fontSize: "12px", color: "#64748B", lineHeight: 1.5 }}>{req.additionalContext}</p>
                            )}
                          </div>
                        </div>
                      )}

                      {/* Section D — Independently retrieved validation evidence */}
                      <div className="rounded-lg p-4" style={{ background: "#F8FAFC", border: "1px solid var(--border)" }}>
                        <div className="flex items-start justify-between gap-3 mb-3">
                          <div>
                            <p style={{ fontSize: "11px", fontWeight: 600, color: "#94A3B8", textTransform: "uppercase", letterSpacing: "0.06em" }}>
                              {tr.requirements.validationEvidenceTitle}
                            </p>
                            <p style={{ fontSize: "11px", color: "#64748B", marginTop: "3px" }}>
                              {tr.requirements.validationEvidenceHint}
                            </p>
                          </div>
                          {independentValidationEvidence.length > 0 && (
                            <span className="rounded-full px-2 py-0.5" style={{ background: "#E0F2FE", color: "#0369A1", fontSize: "10px", fontWeight: 700 }}>
                              {independentValidationEvidence.length}
                            </span>
                          )}
                        </div>
                        {independentValidationEvidence.length === 0 ? (
                          <p style={{ fontSize: "12px", color: "#94A3B8" }}>{tr.requirements.noValidationEvidence}</p>
                        ) : (
                          <div className="space-y-2">
                            {independentValidationEvidence.map((item) => {
                              const supports = item.validation_relation === "SUPPORTS";
                              return (
                                <div key={`${item.feedback_id}-${item.evidence_origin}`} className="rounded-md border p-3" style={{ background: "#FFF", borderColor: supports ? "#BAE6FD" : "#FED7AA" }}>
                                  <div className="flex items-center justify-between gap-2 mb-1.5 flex-wrap">
                                    <span className="rounded-full px-2 py-0.5" style={{ background: supports ? "#ECFEFF" : "#FFF7ED", color: supports ? "#0E7490" : "#C2410C", fontSize: "10px", fontWeight: 700 }}>
                                      {supports ? tr.requirements.validationEvidenceSupports : tr.requirements.validationEvidenceContradicts}
                                    </span>
                                    <span style={{ fontSize: "10.5px", color: "#64748B" }}>
                                      {tr.requirements.retrievalRank}: {item.retrieval_rank ?? "—"} · {tr.requirements.retrievalScore}: {formatRetrievalScore(item.retrieval_score)}
                                    </span>
                                  </div>
                                  <p className="mb-1 text-[10.5px] text-slate-500">{tr.requirements.validationEvidenceSnapshot}</p>
                                  <p style={{ fontSize: "12.5px", color: "#1E293B", lineHeight: 1.55 }}>{item.feedback_content ?? tr.requirements.validationEvidenceUnavailable}</p>
                              <SourceEvidence projectId={projectId} subject={{ requirement_id: req.id, validation_run_id: req.latestValidationRunId ?? "", validation_feedback_id: item.feedback_id }} />
                                  <div className="mt-2 flex items-center gap-2 flex-wrap" style={{ fontSize: "10.5px", color: "#64748B" }}>
                                    <span>{tr.requirements.validationEvidenceStatus}: {feedbackStatusLabel(item.feedback_status, tr)}</span>
                                    <span style={{ color: "#CBD5E1" }}>•</span>
                                    <span>{tr.requirements.validationEvidenceHint}</span>
                                  </div>
                                  {item.validation_rationale && (
                                    <p className="mt-2 rounded-md px-2.5 py-2" style={{ background: "#F8FAFC", color: "#475569", fontSize: "11.5px", lineHeight: 1.5 }}>
                                      <strong>{tr.requirements.validationRationale}:</strong> {item.validation_rationale}
                                    </p>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </div>

                      {/* Section E — Validation Findings */}
                      <div>
                        <div className="flex items-center gap-2 mb-2.5">
                          <AlertTriangle
                            size={12}
                            style={{ color: openIssueCount > 0 ? "#D97706" : "#94A3B8" }}
                          />
                          <p
                            style={{
                              fontSize: "11px",
                              fontWeight: 600,
                              color: "#94A3B8",
                              textTransform: "uppercase",
                              letterSpacing: "0.06em",
                            }}
                          >
                            {tr.requirements.findingsLabel}
                          </p>
                          {openIssueCount > 0 && (
                            <span
                              className="px-1.5 py-0.5 rounded-full"
                              style={{
                                background: "#FEF2F2",
                                color: "#DC2626",
                                fontSize: "10px",
                                fontWeight: 700,
                              }}
                            >
                              {openIssueCount}
                            </span>
                          )}
                        </div>

                        {issuesLoading ? (
                          <div className="flex items-center gap-2 rounded-lg border p-4" style={{ borderColor: "var(--border)" }}>
                            <Loader size={13} className="animate-spin" style={{ color: "#1E3A8A" }} />
                            <span style={{ fontSize: "12.5px", color: "#64748B" }}>Loading validation issues...</span>
                          </div>
                        ) : issuesError ? (
                          <div className="rounded-lg border p-4" style={{ background: "#FEF2F2", borderColor: "#FCA5A5" }}>
                            <p style={{ fontSize: "12.5px", color: "#B91C1C" }}>{issuesError}</p>
                            <button onClick={() => void onRetryIssues()} style={{ fontSize: "12px", color: "#1E3A8A", marginTop: "5px" }}>Retry</button>
                          </div>
                        ) : (
                          <>
                          <section data-current-validation-issues className="space-y-2">
                            <h4 className="text-sm font-semibold text-slate-800">{!req.latestValidationRunId ? "Chưa xác minh Issue hiện tại" : req.validationOutdated ? "Issue của lần Validation mới nhất — OUTDATED" : "Issue của Validation hiện tại — CURRENT"}</h4>
                            <p className="text-xs text-slate-600">{req.validationOutdated ? "Nội dung đã thay đổi hoặc chưa xác minh được. Chạy Validation lại trước khi áp dụng gợi ý hay phê duyệt." : "Chỉ hiển thị Issue gắn với AnalysisRun Validation mới nhất; Issue đang mở được ưu tiên trước."}</p>
                          {issueCount === 0 ? (
                          <div
                            className="rounded-lg p-4"
                            style={{ background: req.latestValidationRunId && !req.validationOutdated ? "#F0FDF4" : "#F8FAFC", border: "1px solid #CBD5E1" }}
                          >
                            <div className="flex items-center gap-2">
                              {req.latestValidationRunId && !req.validationOutdated ? <CheckCircle size={14} style={{ color: "#059669" }} /> : <Info size={14} style={{ color: "#64748B" }} />}
                              <p style={{ fontSize: "13px", fontWeight: 500, color: "#475569" }}>
                                {req.latestValidationRunId ? "Không có Issue gắn với lần Validation mới nhất." : "Không đủ provenance để coi Issue nào là CURRENT."}
                              </p>
                            </div>
                          </div>
                        ) : (
                          <div className="space-y-2">
                            {currentIssues.map(renderValidationIssue)}
                          </div>
                          )}
                          </section>
                          {historicalIssues.length > 0 && <section data-historical-validation-issues className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3">
                            <button type="button" className="flex w-full items-center justify-between gap-2 text-left text-sm font-semibold text-slate-700" aria-expanded={historicalIssuesOpen} aria-controls={`historical-validation-issues-${req.id}`} onClick={() => setHistoricalIssuesOpen(value => !value)}>
                              <span>Issue lịch sử / đã giải quyết / chưa xác minh nguồn ({historicalIssues.length})</span><ChevronDown size={14} className={historicalIssuesOpen ? "rotate-180" : ""} />
                            </button>
                            <p className="mt-2 text-xs text-slate-600">Các Issue này không thuộc lần Validation mới nhất. Gợi ý cũ chỉ để truy vết, không coi là đề xuất đang có hiệu lực. Trạng thái dưới đây là trạng thái Issue hiện lưu; kết quả nguyên bản nằm trong snapshot AnalysisRun.</p>
                            {historicalIssuesOpen && <div id={`historical-validation-issues-${req.id}`} className="mt-3 space-y-2">{historicalIssues.map(renderValidationIssue)}</div>}
                          </section>}
                          </>
                        )}
                        {selectedIssueIds.size > 0 && (
                          <div className="sticky bottom-2 z-10 mt-3 flex items-center justify-between gap-2 rounded-lg border bg-white p-3 shadow-md" style={{ borderColor: "#BFDBFE" }}>
                            <span style={{ fontSize: "12px", fontWeight: 600, color: "#1E3A8A" }}>{tr.requirements.selectedIssues(selectedIssueIds.size)}</span>
                            <div className="flex items-center gap-2">
                              <button onClick={() => setSelectedIssueIds(new Set())} className="rounded-md border px-2 py-1" style={{ borderColor: "var(--border)", fontSize: "11px" }}>{tr.requirements.clearSelected}</button>
                              <button onClick={() => void createBulkRevision()} disabled={revisionLoading} className="rounded-md px-2 py-1 text-white disabled:opacity-60" style={{ background: "#1E3A8A", fontSize: "11px" }}>
                                {revisionLoading ? tr.requirements.generating : tr.requirements.createRevisionFromIssues(selectedIssueIds.size)}
                              </button>
                            </div>
                          </div>
                        )}
                      </div>

                    </>
                  ) : (
                    /* ── Idle placeholder ── */
                    <div className="flex flex-col items-center justify-center py-12 space-y-2">
                      <Sparkles size={28} style={{ color: "#CBD5E1" }} />
                      <p style={{ fontSize: "13px", fontWeight: 500, color: "#94A3B8" }}>
                        {tr.requirements.noValidationYet}
                      </p>
                      <p
                        style={{
                          fontSize: "12px",
                          color: "#CBD5E1",
                          textAlign: "center",
                          maxWidth: "220px",
                        }}
                      >
                        {tr.requirements.noValidationHint}
                      </p>
                    </div>
                  )}
                </>
              )}
            </div>
            <ReviewHistory
              projectId={projectId}
              subjectId={req.id}
              subjectType="REQUIREMENT"
              refreshToken={reviewHistoryRefreshToken}
            />
          </div>
        </div>
        <SourceEvidence projectId={projectId} subject={{ requirement_id: req.id }} />
        <RequirementValidationHistory projectId={projectId} requirementId={req.id} latestRunId={req.latestValidationRunId} outdated={req.validationOutdated} refreshToken={`${req.contentETag}/${req.latestValidationRunId}/${reviewHistoryRefreshToken}`} />
        <RequirementVersionHistory projectId={projectId} requirementId={req.id} refreshToken={`${req.contentETag}/${reviewHistoryRefreshToken}`} />
      </div>

      {revisionPreview && (
        <Modal title={tr.requirements.revisionPreviewTitle} onClose={() => setRevisionPreview(null)} width="620px">
          <div className="space-y-4 px-5 py-4">
            {saveConflict && <RequirementSaveConflict status={saveConflict} projectId={projectId} requirementId={req.id} />}
            <div>
              <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{tr.requirements.currentRequirement}</p>
              <p className="rounded-md border bg-slate-50 p-3 text-sm leading-6 text-slate-700">{revisionPreview.current_requirement}</p>
            </div>
            {revisionPreview.conflict && <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">{tr.requirements.conflictDetected} {revisionPreview.conflict}</div>}
            <div>
              <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-emerald-700">{tr.requirements.suggestedRequirement}</p>
              <textarea value={revisionDraft} onChange={(event) => setRevisionDraft(event.target.value)} rows={5} className="w-full rounded-md border p-3 text-sm leading-6 outline-none" style={{ borderColor: "#A7F3D0" }} />
              <p className="mt-1 text-[11px] text-slate-500">{tr.requirements.editMore}</p>
              <p className="mt-1 text-xs text-slate-600">Đây là bản nháp để BA xem và chỉnh sửa trước khi lưu. Lưu không tự giải quyết Issue, chạy Validation hoặc Approve; cần đối chiếu nguồn và thay các placeholder còn thiếu.</p>
            </div>
            <div>
              <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-blue-700">{tr.requirements.addressedIssues}</p>
              <p className="text-xs text-slate-600">{revisionPreview.addressed_issues.length} {tr.requirements.issues.toLowerCase()}</p>
            </div>
          </div>
          <div className="flex justify-end gap-2 px-5 pb-5">
            <button onClick={() => setRevisionPreview(null)} className="rounded-md border px-3 py-2 text-xs" style={{ borderColor: "var(--border)" }}>{tr.requirements.cancel}</button>
            <button onClick={() => void saveRevision()} disabled={!revisionDraft.trim() || actionBusy} className="rounded-md px-3 py-2 text-xs font-medium text-white disabled:opacity-60" style={{ background: "#1E3A8A" }}>{tr.requirements.saveRevision}</button>
          </div>
        </Modal>
      )}

      {/* ── Approve Warning Modal ──────────────────────────────────────────── */}
      {approveWarningOpen && (
        <Modal
          title={tr.requirements.approveWithIssuesTitle}
          onClose={() => setApproveWarningOpen(false)}
          width="460px"
        >
          <div className="px-5 py-4 space-y-3">
                    {req.validationOutdated && req.status !== "Approved" && (
              <div className="rounded-lg p-3" style={{ background: "#FFFBEB", border: "1px solid #FDE68A", color: "#92400E", fontSize: "12.5px" }}>
                {tr.requirements.validationOutdatedMsg}
              </div>
            )}
            <div className="rounded-lg p-4" style={{ background: "#FEF2F2", border: "1px solid #FCA5A5" }}>
              <p
                style={{ fontSize: "12.5px", fontWeight: 600, color: "#DC2626", marginBottom: "8px" }}
              >
                {openHighIssues.length} high-severity validation issue{openHighIssues.length !== 1 ? "s are" : " is"} still unresolved.
              </p>
              <ul className="space-y-2">
                {openHighIssues.map((issue) => (
                  <li key={issue.id} className="flex items-start gap-2">
                    <span style={{ color: "#DC2626", marginTop: "1px", flexShrink: 0 }}>·</span>
                    <p style={{ fontSize: "12px", color: "#7F1D1D", lineHeight: 1.5 }}>
                      <strong>{issue.issue_type.replace(/_/g, " ")}:</strong> {issue.description}
                    </p>
                  </li>
                ))}
              </ul>
            </div>
            <textarea
              value={approvalNote}
              onChange={(event) => setApprovalNote(event.target.value)}
              maxLength={2000}
              rows={3}
              aria-label="Lý do phê duyệt khi còn vấn đề High (bắt buộc)"
              placeholder="Lý do phê duyệt khi còn vấn đề High (bắt buộc)"
              required
              className="w-full rounded-md border px-3 py-2 outline-none"
              style={{ borderColor: "var(--border)", fontSize: "12.5px" }}
            />
          </div>
          <div className="flex justify-end gap-2 px-5 pb-5">
            <button
              onClick={() => setApproveWarningOpen(false)}
              className="px-4 py-2 rounded-md border hover:bg-gray-50"
              style={{ borderColor: "var(--border)", fontSize: "13px", color: "#374151" }}
            >
              {tr.requirements.cancel}
            </button>
            <button
              onClick={() => void handleApproveAnyway()}
              disabled={actionBusy || !approvalNote.trim() || req.validationOutdated}
              className="px-4 py-2 rounded-md text-white hover:opacity-90 disabled:opacity-60"
              style={{ background: "#DC2626", fontSize: "13px", fontWeight: 500 }}
            >
              {tr.requirements.approveAnyway}
            </button>
          </div>
        </Modal>
      )}

      {archiveConfirmOpen && (
        <ConfirmDialog
          title="Archive requirement?"
          message={`"${req.title}" will become read-only.`}
          confirmLabel={tr.common.archive}
          confirmDanger
          onConfirm={() => { void onArchive().then((ok) => { if (ok) setArchiveConfirmOpen(false); }); }}
          onCancel={() => setArchiveConfirmOpen(false)}
        />
      )}

      {/* ── Reject Reason Modal ────────────────────────────────────────────── */}
      {rejectModalOpen && (
        <Modal
          title={tr.requirements.rejectReasonTitle}
          onClose={() => setRejectModalOpen(false)}
          width="480px"
        >
          <div className="px-5 py-4 space-y-3">
            <div className="space-y-2">
              {rejectReasons.map((reason) => (
                <label
                  key={reason}
                  onClick={() => setRejectReason(reason)}
                  className="flex items-center gap-3 p-3 rounded-lg border cursor-pointer transition-colors"
                  style={{
                    borderColor: rejectReason === reason ? "#DC2626" : "var(--border)",
                    background: rejectReason === reason ? "#FEF2F2" : "#F8FAFC",
                  }}
                >
                  <div
                    className="w-4 h-4 rounded-full border-2 flex items-center justify-center flex-shrink-0"
                    style={{ borderColor: rejectReason === reason ? "#DC2626" : "#CBD5E1" }}
                  >
                    {rejectReason === reason && (
                      <div className="w-2 h-2 rounded-full" style={{ background: "#DC2626" }} />
                    )}
                  </div>
                  <span
                    style={{
                      fontSize: "13px",
                      color: rejectReason === reason ? "#DC2626" : "var(--foreground)",
                      fontWeight: rejectReason === reason ? 500 : 400,
                    }}
                  >
                    {reason}
                  </span>
                </label>
              ))}
            </div>
            <div>
              <p style={{ fontSize: "12px", color: "#64748B", marginBottom: "6px" }}>
                {tr.requirements.rejectNoteLabel}
              </p>
              <textarea
                value={rejectNote}
                onChange={(e) => setRejectNote(e.target.value)}
                placeholder="Add a note (optional)..."
                rows={3}
                className="w-full rounded-md border px-3 py-2 outline-none resize-none"
                style={{ borderColor: "var(--border)", fontSize: "13px", background: "#F8FAFC" }}
              />
            </div>
          </div>
          <div className="flex justify-end gap-2 px-5 pb-5">
            <button
              onClick={() => setRejectModalOpen(false)}
              className="px-4 py-2 rounded-md border hover:bg-gray-50"
              style={{ borderColor: "var(--border)", fontSize: "13px", color: "#374151" }}
            >
              {tr.requirements.cancel}
            </button>
            <button
              onClick={() => void handleRejectConfirm()}
              disabled={!rejectReason || actionBusy}
              className="px-4 py-2 rounded-md text-white hover:opacity-90 disabled:opacity-50"
              style={{ background: "#DC2626", fontSize: "13px", fontWeight: 500 }}
            >
              {tr.requirements.confirmRejectBtn}
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}

interface RequirementsProps {
  projectId: string;
  routeRequirementId: string | null;
  onSelectRequirement: (id: string | null) => void;
  requirements: RequirementViewModel[];
  needs: UserNeedViewModel[];
  feedback: FeedbackItem[];
  loading: boolean;
  loadError: string | null;
  onRetry: () => Promise<void>;
  onGenerateRequirements: (needIds: string[], signal?: AbortSignal) => Promise<AnalysisRunDto>;
  onLoadRequirementDetail: (requirementId: string) => Promise<RequirementViewModel>;
  onCreateRequirement: (payload: RequirementCreateRequest) => Promise<RequirementViewModel>;
  onSaveRequirement: (requirementId: string, payload: RequirementUpdateRequest, ifMatch: string) => Promise<RequirementViewModel>;
  onApproveRequirement: (
    requirementId: string,
    payload: RequirementApprovalRequest,
  ) => Promise<RequirementViewModel>;
  onRejectRequirement: (requirementId: string) => Promise<RequirementViewModel>;
  onArchiveRequirement: (requirementId: string) => Promise<RequirementViewModel>;
  onReopenRequirement: (requirementId: string) => Promise<RequirementViewModel>;
  onLoadRequirementIssues: (requirementId: string) => Promise<RequirementIssueDto[]>;
  onCreateRevisionSuggestion: (requirementId: string, issueIds: string[]) => Promise<RequirementRevisionSuggestionDto>;
  onLoadRequirementEvidence: (requirementId: string) => Promise<RequirementEvidenceDto>;
  onTransitionRequirementIssue: (
    requirementId: string,
    issueId: string,
    action: "resolve" | "dismiss",
  ) => Promise<RequirementIssueDto>;
  onValidateRequirement: (
    requirementId: string,
    signal?: AbortSignal,
  ) => Promise<{
    run: AnalysisRunDto;
    requirement: RequirementViewModel;
    issues: RequirementIssueDto[];
  }>;
  showGenerateModal?: boolean;
  onCloseGenerateModal?: () => void;
  readOnly?: boolean;
}

export function Requirements({
  projectId,
  routeRequirementId,
  onSelectRequirement,
  requirements,
  needs,
  feedback,
  loading,
  loadError,
  onRetry,
  onGenerateRequirements,
  onLoadRequirementDetail,
  onCreateRequirement,
  onSaveRequirement,
  onApproveRequirement,
  onRejectRequirement,
  onArchiveRequirement,
  onReopenRequirement,
  onLoadRequirementIssues,
  onCreateRevisionSuggestion,
  onLoadRequirementEvidence,
  onTransitionRequirementIssue,
  onValidateRequirement,
  showGenerateModal = false,
  onCloseGenerateModal,
  readOnly = false,
}: RequirementsProps) {
  const { tr } = useLanguage();
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>(tr.requirements.allStatuses);
  const [typeFilter, setTypeFilter] = useState<string>(tr.requirements.allTypes);
  const [sourceFilter, setSourceFilter] = useState("All Sources");
  const [confFilter, setConfFilter] = useState<string>(tr.requirements.allConfidence);
  const [selected, setSelected] = useState<RequirementViewModel | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const detailRequestId = useRef(0);
  const routeIdRef = useRef(routeRequirementId);
  routeIdRef.current = routeRequirementId;

  useEffect(() => {
    detailRequestId.current += 1;
    setSelected(null);
    setDetailError(null);
    setValidationIssues([]);
    setRequirementEvidence(null);
    setIssuesError(null);
    if (routeRequirementId) void loadDetail(routeRequirementId);
    return () => { detailRequestId.current += 1; };
  }, [routeRequirementId]);
  const [localShowGen, setLocalShowGen] = useState(false);
  const [showCreate, setShowCreate] = useState(false);
  const [genSelected, setGenSelected] = useState<Set<string>>(new Set());
  const [generating, setGenerating] = useState(false);
  const [detailLoadingId, setDetailLoadingId] = useState<string | null>(null);
  const [busyRequirementId, setBusyRequirementId] = useState<string | null>(null);
  const [reviewHistoryRefreshToken, setReviewHistoryRefreshToken] = useState(0);
  const [validationIssues, setValidationIssues] = useState<RequirementIssueDto[]>([]);
  const [requirementEvidence, setRequirementEvidence] = useState<RequirementEvidenceDto | null>(null);
  const [issuesLoading, setIssuesLoading] = useState(false);
  const [issuesError, setIssuesError] = useState<string | null>(null);
  const generationControllerRef = useRef<AbortController | null>(null);
  const quickValidationControllerRef = useRef<AbortController | null>(null);
  const [page, setPage] = useState(1);
  const PAGE_SIZE = 5;

  // Create Requirement form state
  const emptyCreateForm = () => ({ title: "", description: "", type: "Functional" as RequirementType, sourceOption: "" as RequirementSourceType | "", sourceRef: "", relatedNeedId: "", context: "" });
  const [createForm, setCreateForm] = useState(emptyCreateForm());
  const [createErrors, setCreateErrors] = useState<Partial<Record<string, string>>>({});
  const [creating, setCreating] = useState(false);
  const [sourceUploadState, setSourceUploadState] = useState<SourceUploadState>("idle");

  const showGen = showGenerateModal || localShowGen;
  const closeGen = () => { setLocalShowGen(false); onCloseGenerateModal?.(); setGenSelected(new Set()); };

  const confirmedNeeds = needs.filter((n) => n.status === "Confirmed" && n.requirementCount === 0);

  const filtered = useMemo(() => {
    let list = requirements;
    if (search.trim()) { const q = search.toLowerCase(); list = list.filter((r) => r.title.toLowerCase().includes(q) || r.id.toLowerCase().includes(q) || r.description.toLowerCase().includes(q)); }
    if (statusFilter !== tr.requirements.allStatuses) {
      if (statusFilter === tr.status.Draft) list = list.filter((r) => r.status === "Draft");
      else if (statusFilter === tr.requirements.needsReview) list = list.filter((r) => r.status === "Needs Review");
      else if (statusFilter === tr.status.Approved) list = list.filter((r) => r.status === "Approved");
      else if (statusFilter === tr.status.Rejected) list = list.filter((r) => r.status === "Rejected");
      else if (statusFilter === tr.status.Archived) list = list.filter((r) => r.status === "Archived");
    }
    if (typeFilter !== tr.requirements.allTypes) list = list.filter((r) => r.type === typeFilter);
    if (confFilter !== tr.requirements.allConfidence) list = list.filter((r) => r.confidence === confFilter);
    if (sourceFilter === "AI from User Need") list = list.filter((r) => r.sourceType === "AI_FROM_USER_NEED" || !r.sourceType);
    else if (sourceFilter === "Stakeholder") list = list.filter((r) => r.sourceType === "STAKEHOLDER");
    else if (sourceFilter === "Existing Specification") list = list.filter((r) => r.sourceType === "EXISTING_SPECIFICATION");
    else if (sourceFilter === "Security Policy") list = list.filter((r) => r.sourceType === "POLICY");
    else if (sourceFilter === "Compliance") list = list.filter((r) => r.sourceType === "COMPLIANCE");
    else if (sourceFilter === "SLA / Technical") list = list.filter((r) => r.sourceType === "TECHNICAL_CONSTRAINT");
    else if (sourceFilter === "Manual") list = list.filter((r) => r.sourceType === "MANUAL");
    return list;
  }, [requirements, search, statusFilter, typeFilter, confFilter, sourceFilter, tr]);

  useEffect(() => { setPage(1); }, [search, statusFilter, typeFilter, confFilter, sourceFilter]);
  useEffect(() => {
    const eligible = new Set(confirmedNeeds.map((need) => need.id));
    setGenSelected((current) => {
      const next = new Set([...current].filter((id) => eligible.has(id)));
      return next.size === current.size ? current : next;
    });
  }, [confirmedNeeds]);
  useEffect(() => () => {
    generationControllerRef.current?.abort();
    quickValidationControllerRef.current?.abort();
  }, []);
  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const paginated = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);

  const handleGenerate = async () => {
    if (genSelected.size === 0) { toast.error(tr.requirements.selectNeed); return; }
    const selectedCount = genSelected.size;
    setGenerating(true);
    const controller = new AbortController();
    generationControllerRef.current = controller;
    try {
      await onGenerateRequirements(Array.from(genSelected), controller.signal);
      setGenerating(false);
      closeGen();
      toast.success(tr.requirements.generationCompleted(selectedCount));
    } catch (error) {
      if (!(error instanceof DOMException && error.name === "AbortError")) {
        toast.error(getErrorMessage(error, tr.requirements.generationError));
      }
    } finally {
      generationControllerRef.current = null;
      setGenerating(false);
    }
  };

  const handleCreate = async () => {
    if (creating || sourceUploadState !== "idle") return;
    const errs: Partial<Record<string, string>> = {};
    if (!createForm.title.trim()) errs.title = `${tr.common.title} ${tr.common.required}`;
    if (!createForm.description.trim()) errs.description = `${tr.common.description} ${tr.common.required}`;
    if (!createForm.sourceOption) errs.sourceOption = `${tr.common.source} ${tr.common.required}`;
    if (Object.keys(errs).length > 0) { setCreateErrors(errs); return; }
    setCreating(true);
    try {
      await onCreateRequirement({
        title: createForm.title.trim(),
        description: createForm.description.trim(),
        type: toRequirementTypeDto(createForm.type),
        need_ids: createForm.relatedNeedId ? [createForm.relatedNeedId] : [],
        source_type: createForm.sourceOption || "MANUAL",
        ...(createForm.sourceRef ? { source_document_id: createForm.sourceRef } : {}),
        additional_context: createForm.context.trim() || null,
      });
      setShowCreate(false);
      setCreateForm(emptyCreateForm());
      setCreateErrors({});
      toast.success(tr.requirements.created);
    } catch (error) {
      toast.error(getErrorMessage(error, tr.requirements.createError));
    } finally {
      setCreating(false);
    }
  };

  const openRequirement = (requirementId: string) => onSelectRequirement(requirementId);

  const loadDetail = async (requirementId: string) => {
    const requestId = ++detailRequestId.current;
    setDetailLoadingId(requirementId);
    setDetailError(null);
    try {
      const [detail, evidence] = await Promise.all([
        onLoadRequirementDetail(requirementId),
        onLoadRequirementEvidence(requirementId),
      ]);
      if (detailRequestId.current !== requestId) return;
      setSelected(detail);
      setRequirementEvidence(evidence);
      setValidationIssues([]);
      setIssuesError(null);
      void refreshIssues(requirementId);
    } catch (error) {
      if (detailRequestId.current === requestId) setDetailError(error instanceof ApiError && [403, 404, 422].includes(error.status ?? 0) ? tr.routing.unavailable : tr.routing.detailError);
    } finally {
      if (detailRequestId.current === requestId) setDetailLoadingId(null);
    }
  };

  const refreshIssues = async (requirementId: string): Promise<void> => {
    setIssuesLoading(true);
    setIssuesError(null);
    try {
      const issues = await onLoadRequirementIssues(requirementId);
      if (routeIdRef.current === requirementId) setValidationIssues(issues);
    } catch (error) {
      if (routeIdRef.current === requirementId) setIssuesError(getErrorMessage(error, tr.requirements.validationIssuesError));
    } finally {
      if (routeIdRef.current === requirementId) setIssuesLoading(false);
    }
  };

  const validateSelected = async (signal: AbortSignal): Promise<AnalysisRunDto> => {
    if (!selected) throw new Error(tr.requirements.noRequirementSelected);
    const result = await onValidateRequirement(selected.id, signal);
    setSelected(result.requirement);
    setValidationIssues(result.issues);
    setIssuesError(null);
    return result.run;
  };

  const quickValidate = async (requirementId: string): Promise<void> => {
    if (busyRequirementId || readOnly) return;
    const controller = new AbortController();
    quickValidationControllerRef.current = controller;
    const startingRouteId = routeIdRef.current;
    setBusyRequirementId(requirementId);
    try {
      const result = await onValidateRequirement(requirementId, controller.signal);
      const evidence = await onLoadRequirementEvidence(requirementId);
      if (controller.signal.aborted || routeIdRef.current !== startingRouteId) return;
      setSelected(result.requirement);
      setValidationIssues(result.issues);
      setRequirementEvidence(evidence);
      onSelectRequirement(requirementId);
      toast.success(tr.requirements.validationComplete);
    } catch (error) {
      if (!controller.signal.aborted) toast.error(getErrorMessage(error, tr.requirements.validationIssuesError));
    } finally {
      quickValidationControllerRef.current = null;
      setBusyRequirementId(null);
    }
  };

  const updateSelected = async (payload: RequirementUpdateRequest, ifMatch: string): Promise<boolean> => {
    if (!selected || busyRequirementId) return false;
    setBusyRequirementId(selected.id);
    try {
      setSelected(await onSaveRequirement(selected.id, payload, ifMatch));
      return true;
    } catch (error) {
      if (error instanceof ApiError && [412, 428].includes(error.status ?? 0)) throw error;
      toast.error(getErrorMessage(error, tr.requirements.updateError));
      return false;
    } finally {
      setBusyRequirementId(null);
    }
  };

  const reopen = async (requirementId: string): Promise<RequirementViewModel> => {
    if (busyRequirementId) throw new Error("Another requirement action is in progress");
    setBusyRequirementId(requirementId);
    try {
      const updated = await onReopenRequirement(requirementId);
      setReviewHistoryRefreshToken((current) => current + 1);
      return updated;
    } finally {
      setBusyRequirementId(null);
    }
  };

  const approve = async (
    requirementId: string,
    payload: RequirementApprovalRequest,
  ): Promise<boolean> => {
    if (busyRequirementId) return false;
    setBusyRequirementId(requirementId);
    try {
      const updated = await onApproveRequirement(requirementId, payload);
      if (selected?.id === requirementId) setSelected(updated);
      setReviewHistoryRefreshToken((current) => current + 1);
      return true;
    } catch (error) {
      toast.error(getErrorMessage(error, tr.requirements.approveError));
      return false;
    } finally {
      setBusyRequirementId(null);
    }
  };

  const archive = async (requirementId: string): Promise<boolean> => {
    if (busyRequirementId) return false;
    setBusyRequirementId(requirementId);
    try {
      const updated = await onArchiveRequirement(requirementId);
      setSelected(updated);
      onSelectRequirement(requirementId);
      return true;
    } catch (error) {
      toast.error(getErrorMessage(error, "Unable to archive requirement."));
      return false;
    } finally {
      setBusyRequirementId(null);
    }
  };

  const transitionIssue = async (
    requirementId: string,
    issueId: string,
    action: "resolve" | "dismiss",
  ): Promise<void> => {
    if (busyRequirementId) return;
    setBusyRequirementId(requirementId);
    try {
      const updated = await onTransitionRequirementIssue(requirementId, issueId, action);
      setValidationIssues((current) => current.map((item) => item.id === updated.id ? updated : item));
      setSelected((current) => current?.id === requirementId
        ? { ...current, issueCount: Math.max(0, current.issueCount - 1) }
        : current);
      toast.success(action === "resolve" ? "Issue resolved" : "Issue dismissed");
    } catch (error) {
      toast.error(getErrorMessage(error, `Unable to ${action} issue.`));
    } finally {
      setBusyRequirementId(null);
    }
  };

  const reject = async (requirementId: string): Promise<boolean> => {
    if (busyRequirementId) return false;
    setBusyRequirementId(requirementId);
    try {
      const updated = await onRejectRequirement(requirementId);
      if (selected?.id === requirementId) setSelected(updated);
      setReviewHistoryRefreshToken((current) => current + 1);
      return true;
    } catch (error) {
      toast.error(getErrorMessage(error, tr.requirements.rejectError));
      return false;
    } finally {
      setBusyRequirementId(null);
    }
  };

  if (routeRequirementId && detailError) return <RouteState message={detailError} onRetry={() => void loadDetail(routeRequirementId)} backTo={projectPath(projectId, "requirements")} />;
  if (routeRequirementId && selected?.id !== routeRequirementId) return <RouteState loading />;

  if (selected && selected.id === routeRequirementId) {
    return (
            <ReqDetail
        key={selected.id}
        projectId={projectId}
        req={selected}
        needs={needs}
        feedback={feedback}
        validationIssues={validationIssues}
        evidence={requirementEvidence}
        issuesLoading={issuesLoading}
        issuesError={issuesError}
        actionBusy={busyRequirementId === selected.id}
        onBack={() => onSelectRequirement(null)}
        onUpdate={updateSelected}
        onApprove={(payload) => approve(selected.id, payload)}
        onReject={() => reject(selected.id)}
        onArchive={() => archive(selected.id)}
        onReopen={async () => {
          try {
            setSelected(await reopen(selected.id));
            return true;
          } catch (error) {
            toast.error(getErrorMessage(error, tr.requirements.reopenError));
            return false;
          }
        }}
        onTransitionIssue={(issueId, action) => transitionIssue(selected.id, issueId, action)}
              onRetryIssues={() => refreshIssues(selected.id)}
              onCreateRevisionSuggestion={(issueIds) => onCreateRevisionSuggestion(selected.id, issueIds)}
        onValidate={validateSelected}
        reviewHistoryRefreshToken={reviewHistoryRefreshToken}
        readOnly={readOnly}
      />
    );
  }

  const approved = requirements.filter((r) => r.status === "Approved").length;

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="px-6 py-5 max-w-7xl mx-auto">
        <div className="flex items-start justify-between mb-5">
          <div>
            <h1 style={{ fontSize: "19px", fontWeight: 600, color: "var(--foreground)", letterSpacing: "-0.02em" }}>{tr.requirements.title}</h1>
            <p style={{ fontSize: "13px", color: "var(--muted-foreground)", marginTop: "2px" }}>{tr.requirements.subtitle}</p>
          </div>
          {!readOnly && <div className="flex items-center gap-2">
            <div className="relative group">
              <button onClick={() => setShowCreate(true)} className="flex items-center gap-2 px-3.5 py-2 rounded-xl border hover:bg-gray-50 transition-colors" style={{ borderColor: "var(--border)", fontSize: "13px", fontWeight: 500, color: "var(--foreground)" }}>
                <Plus size={13} /> {tr.requirements.create}
              </button>
              <div className="absolute right-0 top-full mt-1 z-20 rounded-lg border shadow-md px-3 py-2 pointer-events-none opacity-0 group-hover:opacity-100 transition-opacity" style={{ background: "#fff", borderColor: "var(--border)", fontSize: "11.5px", color: "#64748B", width: "260px", lineHeight: 1.5 }}>
                {tr.requirements.createHint}
              </div>
            </div>
            <div className="relative group">
              <button onClick={() => setLocalShowGen(true)} className="flex items-center gap-2 px-4 py-2 rounded-2xl text-white hover:opacity-90 transition-all" style={{ background: "var(--primary)", fontSize: "13px", fontWeight: 500, border: "1.5px solid #60A5FA" }}>
                <Sparkles size={13} /> {tr.requirements.generateFromNeeds}
              </button>
              <div className="absolute right-0 top-full mt-1 z-20 rounded-lg border shadow-md px-3 py-2 pointer-events-none opacity-0 group-hover:opacity-100 transition-opacity" style={{ background: "#fff", borderColor: "var(--border)", fontSize: "11.5px", color: "#64748B", width: "260px", lineHeight: 1.5 }}>
                {tr.requirements.generateHint}
              </div>
            </div>
          </div>}
        </div>

        {/* Filters */}
        <div className="flex items-center gap-2 mb-4">
          <div className="flex items-center gap-2 px-3 py-2 rounded-md border flex-1" style={{ borderColor: "var(--border)", background: "#fff" }}>
            <Search size={13} style={{ color: "#94A3B8" }} />
            <input type="text" placeholder={tr.requirements.search} value={search} onChange={(e) => setSearch(e.target.value)} className="bg-transparent outline-none flex-1" style={{ fontSize: "13px" }} />
          </div>
          <SimpleSelect value={statusFilter} options={[tr.requirements.allStatuses, tr.status.Draft, tr.requirements.needsReview, tr.status.Approved, tr.status.Rejected, tr.status.Archived]} onChange={setStatusFilter} />
          <SimpleSelect value={typeFilter} options={[tr.requirements.allTypes, ...REQ_TYPES]} onChange={setTypeFilter} />
          <SimpleSelect value={sourceFilter} options={["All Sources", "AI from User Need", "Stakeholder", "Existing Specification", "Security Policy", "Compliance", "SLA / Technical", "Manual"]} onChange={setSourceFilter} />
            <SimpleSelect value={confFilter} options={[tr.requirements.allConfidence, "High", "Medium", "Low", "N/A"]} onChange={setConfFilter} />
          <span style={{ fontSize: "11.5px", color: "#94A3B8" }}>{filtered.length} reqs</span>
        </div>

        {/* Table */}
        {loadError && (
          <div className="mb-3 flex items-center justify-between rounded-lg border px-4 py-3" style={{ background: "#FEF2F2", borderColor: "#FCA5A5" }}>
            <span style={{ fontSize: "12.5px", color: "#B91C1C" }}>{loadError}</span>
            <button onClick={() => void onRetry()} style={{ fontSize: "12px", color: "#1E3A8A", fontWeight: 500 }}>{tr.common.retry}</button>
          </div>
        )}
        <div className="rounded-lg border overflow-hidden" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
          <table className="w-full">
            <thead>
              <tr style={{ background: "#F8FAFC", borderBottom: "1px solid var(--border)" }}>
                {["ID", "Requirement", "Type", "Source", "Status", "Issues", ""].map((col) => (
                  <th key={col} className="px-4 py-3 text-left" style={{ fontSize: "11.5px", fontWeight: 600, color: "#64748B", letterSpacing: "0.02em" }}>{col}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {loading && requirements.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-12 text-center">
                    <Loader size={15} className="animate-spin inline" style={{ color: "#1E3A8A" }} />
                  </td>
                </tr>
              )}
              {!loading && requirements.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-12 text-center" style={{ fontSize: "13px", color: "#64748B" }}>{tr.requirements.noRequirements}</td>
                </tr>
              )}
              {paginated.map((req, i) => {
                const sc = statusCfg[req.status];
                const tc = typeCfg[req.type];
                return (
                  <tr key={req.id} onClick={() => void openRequirement(req.id)} className="cursor-pointer border-b transition-colors" style={{ borderColor: "var(--border)", background: i % 2 === 0 ? "#fff" : "#FAFBFC", opacity: detailLoadingId === req.id ? 0.65 : 1 }}
                    onMouseEnter={(e) => { (e.currentTarget as HTMLTableRowElement).style.background = "#F8FAFC"; }}
                    onMouseLeave={(e) => { (e.currentTarget as HTMLTableRowElement).style.background = i % 2 === 0 ? "#fff" : "#FAFBFC"; }}
                  >
                    <td className="px-4 py-3.5"><span style={{ fontSize: "11.5px", fontFamily: "var(--font-mono)", fontWeight: 600, color: "#64748B" }}>{req.id}</span></td>
                    <td className="px-4 py-3.5 max-w-xs">
                      <p style={{ fontSize: "13px", fontWeight: 500, color: "var(--foreground)", marginBottom: "2px" }}><Link to={requirementPath(projectId, req.id)} onClick={(event) => event.stopPropagation()}>{req.title}</Link></p>
                      <p style={{ fontSize: "11.5px", color: "#94A3B8" }} className="line-clamp-1">{req.description}</p>
                    </td>
                    <td className="px-4 py-3.5"><span className="px-2 py-0.5 rounded-md" style={{ background: tc.bg, color: tc.text, fontSize: "11px", fontWeight: 500 }}>{requirementTypeLabel(req.type, tr)}</span></td>
                    <td className="px-4 py-3.5">
                      {(() => {
                        const src = sourceCfg[req.sourceType ?? "AI_FROM_USER_NEED"];
                        return (
                          <div>
                            <span className="px-1.5 py-0.5 rounded text-nowrap" style={{ background: src.bg, color: src.text, fontSize: "10px", fontWeight: 600 }}>{src.label}</span>
                            {req.sourceNeedId && <p style={{ fontSize: "10.5px", fontFamily: "var(--font-mono)", color: "#94A3B8", marginTop: "2px" }}>{req.sourceNeedId}</p>}
                            {req.sourceReference && <p style={{ fontSize: "10.5px", fontFamily: "var(--font-mono)", color: "#94A3B8", marginTop: "2px" }}>{req.sourceReference}</p>}
                          </div>
                        );
                      })()}
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="flex items-center gap-1.5">
                        <div className="w-1.5 h-1.5 rounded-full" style={{ background: sc.dot }} />
                        <span style={{ fontSize: "12px", color: sc.text, fontWeight: 500 }}>{(tr.status as Record<string, string>)[req.status] ?? req.status}</span>
                      </div>
                    </td>
                    <td className="px-4 py-3.5">
                      {req.issueCount > 0 ? (
                        <div className="flex items-center gap-1.5"><AlertTriangle size={12} style={{ color: "#D97706" }} /><span style={{ fontSize: "12px", color: "#D97706", fontWeight: 600 }}>{req.issueCount} {tr.requirements.open}</span></div>
                      ) : (
                        <div className="flex items-center gap-1.5"><CheckCircle size={12} style={{ color: "#059669" }} /><span style={{ fontSize: "12px", color: "#059669" }}>{tr.requirements.clean}</span></div>
                      )}
                    </td>
                    <td className="px-4 py-3.5">
                      {!readOnly && req.status === "Needs Review" && (req.validationOutdated || !req.latestValidationRunId) && (
                        <button disabled={busyRequirementId !== null} onClick={(e) => { e.stopPropagation(); void quickValidate(req.id); }} className="flex items-center gap-1 px-2 py-1 rounded hover:bg-blue-50 disabled:opacity-60 transition-colors" style={{ fontSize: "11px", color: "#1D4ED8" }}>
                          <Sparkles size={10} /> {req.validationOutdated ? tr.requirements.rerunValidation : tr.requirements.runValidation}
                        </button>
                      )}
                      {!readOnly && req.status === "Needs Review" && !req.validationOutdated && req.latestValidationRunId && (
                        <button disabled={busyRequirementId !== null} onClick={(e) => { e.stopPropagation(); void approve(req.id, { acknowledge_outdated_validation: false, acknowledge_open_high_issues: false }).then((succeeded) => { if (succeeded) toast.success("Requirement approved"); }); }} className="flex items-center gap-1 px-2 py-1 rounded hover:bg-green-50 disabled:opacity-60 transition-colors" style={{ fontSize: "11px", color: "#059669" }}>
                          <CheckCircle size={10} /> {tr.requirements.approve}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {/* Pagination + Stats footer */}
        <div className="flex items-center justify-between mt-4">
          {/* Stats pills */}
          <div className="flex items-center gap-2">
            {[
              { label: tr.common.total, value: requirements.length, color: "#64748B", bg: "#F1F5F9" },
              { label: tr.status.Approved, value: approved, color: "#059669", bg: "#ECFDF5" },
              { label: tr.dashboard.needsReview, value: requirements.filter((r) => r.status === "Needs Review").length, color: "#D97706", bg: "#FFFBEB" },
              { label: tr.status.Draft, value: requirements.filter((r) => r.status === "Draft").length, color: "#1E3A8A", bg: "#EFF6FF" },
            ].map((s) => (
              <div key={s.label} className="flex items-center gap-1.5 px-2.5 py-1 rounded-full" style={{ background: s.bg }}>
                <span style={{ fontSize: "12.5px", fontWeight: 600, color: s.color }}>{s.value}</span>
                <span style={{ fontSize: "11px", color: s.color, opacity: 0.6 }}>·</span>
                <span style={{ fontSize: "11.5px", color: s.color, fontWeight: 500 }}>{s.label}</span>
              </div>
            ))}
          </div>

          {/* Page controls */}
          {totalPages > 1 && (
            <div className="flex items-center gap-1">
              <button
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page === 1}
                className="px-3 py-1.5 rounded-md border transition-colors hover:bg-gray-50 disabled:opacity-40 disabled:cursor-not-allowed"
                style={{ borderColor: "var(--border)", fontSize: "12px", color: "#374151" }}
              >← Prev</button>
              {Array.from({ length: totalPages }, (_, i) => i + 1).map((p) => (
                <button
                  key={p}
                  onClick={() => setPage(p)}
                  className="w-8 h-8 rounded-md border transition-colors"
                  style={{
                    borderColor: p === page ? "#1E3A8A" : "var(--border)",
                    background: p === page ? "#EFF6FF" : "transparent",
                    fontSize: "12px",
                    fontWeight: p === page ? 600 : 400,
                    color: p === page ? "#1E3A8A" : "#374151",
                  }}
                >{p}</button>
              ))}
              <button
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={page === totalPages}
                className="px-3 py-1.5 rounded-md border transition-colors hover:bg-gray-50 disabled:opacity-40 disabled:cursor-not-allowed"
                style={{ borderColor: "var(--border)", fontSize: "12px", color: "#374151" }}
              >Next →</button>
            </div>
          )}
        </div>
      </div>

      {/* Generate from User Needs Modal */}
      {showGen && (
        <Modal title={tr.requirements.generateModalTitle} subtitle={tr.requirements.generateModalSubtitle} onClose={closeGen} width="560px">
          <div className="px-5 py-4">
            {confirmedNeeds.length === 0 ? (
              <p style={{ fontSize: "13.5px", color: "#64748B", textAlign: "center", padding: "20px 0" }}>{tr.requirements.noConfirmedNeeds}</p>
            ) : (
              <>
                <div className="flex items-center justify-between mb-3">
                  <p style={{ fontSize: "12.5px", color: "#64748B" }}>{tr.requirements.eligibleNeeds(confirmedNeeds.length)}</p>
                  <button onClick={() => setGenSelected(new Set(confirmedNeeds.map((n) => n.id)))} style={{ fontSize: "12.5px", color: "#1E3A8A", fontWeight: 500 }}>{tr.requirements.selectAll}</button>
                </div>
                <div className="space-y-2">
                  {confirmedNeeds.map((need) => {
                    const checked = genSelected.has(need.id);
                    const fbCount = need.evidenceCount;
                    const alreadyCovered = need.requirementCount > 0;
                    return (
                      <label key={need.id} className="flex items-start gap-3 p-3 rounded-lg border cursor-pointer transition-colors" style={{ borderColor: checked ? "#1E3A8A" : "var(--border)", background: checked ? "#EFF6FF" : "#F8FAFC" }}>
                        <input type="checkbox" checked={checked} onChange={() => { const n = new Set(genSelected); checked ? n.delete(need.id) : n.add(need.id); setGenSelected(n); }} className="mt-0.5" />
                        <div className="flex-1">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span style={{ fontSize: "11px", fontFamily: "var(--font-mono)", color: "#64748B" }}>{need.id}</span>
                            <span style={{ fontSize: "11px", color: "#059669", fontWeight: 500 }}>{tr.status.Confirmed}</span>
                            {alreadyCovered && <span className="px-1.5 py-0 rounded-full" style={{ background: "#ECFDF5", color: "#059669", fontSize: "10px", fontWeight: 600 }}>{tr.requirements.hasRequirement}</span>}
                          </div>
                          <p style={{ fontSize: "13px", fontWeight: 500, color: "var(--foreground)", marginTop: "2px" }}>{need.title}</p>
                          <p style={{ fontSize: "11.5px", color: "#94A3B8", marginTop: "1px" }}>{tr.requirements.sourceFeedbackCount(fbCount)}</p>
                        </div>
                      </label>
                    );
                  })}
                </div>
              </>
            )}
          </div>
          <div className="flex justify-end gap-2 px-5 py-4 border-t" style={{ borderColor: "var(--border)" }}>
            <button onClick={closeGen} disabled={generating} className="px-4 py-2 rounded-md border hover:bg-gray-50 disabled:opacity-60" style={{ borderColor: "var(--border)", fontSize: "13px", color: "#374151" }}>{tr.common.cancel}</button>
            <button onClick={() => void handleGenerate()} disabled={generating || genSelected.size === 0} className="flex items-center gap-2 px-4 py-2 rounded-2xl text-white hover:opacity-90 disabled:opacity-60" style={{ background: "var(--primary)", fontSize: "13px", fontWeight: 500, border: "1.5px solid #60A5FA" }}>
              {generating ? <><Loader size={12} className="animate-spin" /> {tr.requirements.generating}</> : <><Sparkles size={12} /> {genSelected.size > 0 ? tr.requirements.generateSelected(genSelected.size) : tr.requirements.generate}</>}
            </button>
          </div>
        </Modal>
      )}

      {/* Create Requirement Modal */}
      {showCreate && (
        <Modal title="Tạo yêu cầu" subtitle="Ghi nhận yêu cầu do BA, bên liên quan hoặc chính sách xác định." onClose={() => { setShowCreate(false); setCreateForm(emptyCreateForm()); setCreateErrors({}); setSourceUploadState("idle"); }} width="560px">
          <div className="px-5 py-5 space-y-4">
            <div>
              <label style={{ fontSize: "12.5px", fontWeight: 500, color: "#374151", display: "block", marginBottom: "5px" }}>Tiêu đề <span style={{ color: "#DC2626" }}>*</span></label>
              <input type="text" value={createForm.title} onChange={(e) => { setCreateForm(f => ({ ...f, title: e.target.value })); setCreateErrors(e2 => ({ ...e2, title: undefined })); }}
                placeholder="Ví dụ: Gửi thông báo theo sự kiện"
                className="w-full rounded-md border px-3 py-2 outline-none"
                style={{ borderColor: createErrors.title ? "#DC2626" : "var(--border)", fontSize: "13px", background: "#F8FAFC" }} />
              {createErrors.title && <p style={{ fontSize: "11.5px", color: "#DC2626", marginTop: "3px" }}>{createErrors.title}</p>}
            </div>

            <div>
              <label style={{ fontSize: "12.5px", fontWeight: 500, color: "#374151", display: "block", marginBottom: "5px" }}>Nội dung yêu cầu <span style={{ color: "#DC2626" }}>*</span></label>
              <textarea value={createForm.description} onChange={(e) => { setCreateForm(f => ({ ...f, description: e.target.value })); setCreateErrors(e2 => ({ ...e2, description: undefined })); }}
                rows={3} placeholder="Mô tả chức năng, hành vi hoặc ràng buộc của hệ thống…"
                className="w-full rounded-md border px-3 py-2 outline-none resize-none"
                style={{ borderColor: createErrors.description ? "#DC2626" : "var(--border)", fontSize: "13px", background: "#F8FAFC" }} />
              {createErrors.description && <p style={{ fontSize: "11.5px", color: "#DC2626", marginTop: "3px" }}>{createErrors.description}</p>}
            </div>

            <div className="grid grid-cols-2 gap-4">
              <div>
                <label style={{ fontSize: "12.5px", fontWeight: 500, color: "#374151", display: "block", marginBottom: "5px" }}>Loại yêu cầu <span style={{ color: "#DC2626" }}>*</span></label>
                <select value={createForm.type} onChange={(e) => setCreateForm(f => ({ ...f, type: e.target.value as RequirementType }))}
                  className="w-full rounded-md border px-3 py-2 outline-none"
                  style={{ borderColor: "var(--border)", fontSize: "13px", background: "#F8FAFC" }}>
                  {REQ_TYPES.map((t) => <option key={t} value={t}>{requirementTypeLabel(t, tr)}</option>)}
                </select>
              </div>
              <div>
                <label style={{ fontSize: "12.5px", fontWeight: 500, color: "#374151", display: "block", marginBottom: "5px" }}>Nguồn xác định yêu cầu <span style={{ color: "#DC2626" }}>*</span></label>
                <select value={createForm.sourceOption} onChange={(e) => { setCreateForm(f => ({ ...f, sourceOption: e.target.value as RequirementSourceType })); setCreateErrors(e2 => ({ ...e2, sourceOption: undefined })); }}
                  className="w-full rounded-md border px-3 py-2 outline-none"
                  style={{ borderColor: createErrors.sourceOption ? "#DC2626" : "var(--border)", fontSize: "13px", background: "#F8FAFC" }}>
                  <option value="">Chọn nguồn…</option>
                  {REQ_SOURCE_OPTIONS.map((s) => <option key={s.value} value={s.value}>{sourceCfg[s.value].label}</option>)}
                </select>
                {createErrors.sourceOption && <p style={{ fontSize: "11.5px", color: "#DC2626", marginTop: "3px" }}>{createErrors.sourceOption}</p>}
              </div>
            </div>

            <div className="space-y-4">
              <div>
                <SourceDocumentPicker projectId={projectId} value={createForm.sourceRef} onChange={id => setCreateForm(f => ({ ...f, sourceRef: id }))} onUploadStateChange={setSourceUploadState} />
              </div>
              <div>
                <label style={{ fontSize: "12.5px", fontWeight: 500, color: "#374151", display: "block", marginBottom: "5px" }}>Nhu cầu người dùng liên quan <span style={{ fontSize: "11px", color: "#94A3B8" }}>(không bắt buộc)</span></label>
                <select value={createForm.relatedNeedId} onChange={(e) => setCreateForm(f => ({ ...f, relatedNeedId: e.target.value }))}
                  className="w-full rounded-md border px-3 py-2 outline-none"
                  style={{ borderColor: "var(--border)", fontSize: "13px", background: "#F8FAFC" }}>
                  <option value="">Không liên kết</option>
                  {confirmedNeeds.map((n) => <option key={n.id} value={n.id}>{n.id} — {n.title}</option>)}
                </select>
              </div>
            </div>

            <div>
              <label style={{ fontSize: "12.5px", fontWeight: 500, color: "#374151", display: "block", marginBottom: "5px" }}>Ngữ cảnh bổ sung <span style={{ fontSize: "11px", color: "#94A3B8" }}>(không bắt buộc)</span></label>
              <input type="text" value={createForm.context} onChange={(e) => setCreateForm(f => ({ ...f, context: e.target.value }))}
                placeholder="Bối cảnh, ràng buộc hoặc lý do…"
                className="w-full rounded-md border px-3 py-2 outline-none"
                style={{ borderColor: "var(--border)", fontSize: "13px", background: "#F8FAFC" }} />
            </div>
          </div>
          <div className="flex justify-end gap-2 px-5 py-4 border-t" style={{ borderColor: "var(--border)" }}>
            <button onClick={() => { setShowCreate(false); setCreateForm(emptyCreateForm()); setCreateErrors({}); setSourceUploadState("idle"); }} className="px-4 py-2 rounded-md border hover:bg-gray-50" style={{ borderColor: "var(--border)", fontSize: "13px", color: "#374151" }}>Hủy</button>
            <button onClick={() => void handleCreate()} disabled={creating || sourceUploadState !== "idle"} className="flex items-center gap-2 px-4 py-2 rounded-xl text-white hover:opacity-90 disabled:opacity-60" style={{ background: "var(--primary)", fontSize: "13px", fontWeight: 500 }}>
              {creating ? <><Loader size={12} className="animate-spin" /> Đang tạo…</> : <><Plus size={12} /> Tạo yêu cầu</>}
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}
