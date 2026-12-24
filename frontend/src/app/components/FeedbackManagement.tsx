import { SourceEvidence } from "./SourceEvidence";
import { cancelSourcePreview } from "../../services/sourceDocuments";
import { FeedbackSourceMetadataEditor, FeedbackSourceMetadataView, sourceMetadataPayload } from "./FeedbackSourceMetadata";
import { SourceDocumentPicker, type SourceUploadState } from "./SourceDocumentPicker";
import { feedbackAction, feedbackPrimary } from "./feedbackActions";
import { useContradictionWarning } from "../hooks/useContradictionWarning";
import { feedbackViewParams, feedbackViews, readFeedbackView, type FeedbackView } from "../../utils/feedbackWorkspace";
import { FeedbackImportPreview } from "./FeedbackImportPreview";
import type { ImportPreviewDto, ImportConfirmationRequest } from "../../types/importPreview";
import { ExcludedFeedback } from "./ExcludedFeedback";
import { Link, useSearchParams } from "react-router";
import { ImportBatchFilter } from "./ImportBatchFilter";
import { ingestionWindow } from "../../utils/feedbackFilters";
import type { FeedbackListFilters } from "../../types/feedback";
import type { ListResponse } from "../../services/api";
import { useEffect, useMemo, useRef, useState } from "react";
import { Plus, Upload, Sparkles, Search, X, ExternalLink, CheckCircle, Loader, Link2, Copy, Globe, MoreHorizontal } from "lucide-react";
import { toast } from "sonner";
import type { FeedbackItem, FeedbackCategory, FeedbackSource, FeedbackStatus, Project } from "../data/mockData";
import { FeedbackOrigin } from "./FeedbackOrigin";
import { FeedbackContradictions } from "./FeedbackContradictions";
import { FeedbackImportHistory } from "./FeedbackImportHistory";
import { Modal, ConfirmDialog } from "./Modal";
import { SimpleSelect } from "./SimpleSelect";
import { ApiError, getErrorMessage } from "../../services/api";
import type { FeedbackCreateRequest, FeedbackImportResult, SimilarFeedbackDto } from "../../types/feedback";
import type { MatchingTarget } from "../../types/matching";
import { readMatchingSummary } from "../../utils/matching";
import type { AnalysisRunDto, FeedbackAnalysisRequest } from "../../types/analysis";
import {
  createPublicForm,
  getPublicForm,
  rotatePublicFormToken,
  updatePublicForm,
} from "../../services/publicFeedback";
import type { PublicFormDto, PublicFormTokenDto } from "../../types/publicFeedback";
import { useLanguage } from "../i18n/LanguageContext";

const FEEDBACK_SOURCES: FeedbackSource[] = [
  "Interview", "Survey", "Usability Test", "App Review",
  "Support", "Email", "Public Feedback Form", "Manual Record", "Other",
];

const CATEGORIES = ["Unclassified", "Usability", "Feature Request", "Bug", "Complaint", "Suggestion", "Non-functional"];

const categoryColors: Record<string, { bg: string; text: string }> = {
  "Unclassified": { bg: "#F1F5F9", text: "#64748B" },
  "Usability": { bg: "#F5F3FF", text: "#6D28D9" },
  "Feature Request": { bg: "#EFF6FF", text: "#1E3A8A" },
  "Bug": { bg: "#FEF2F2", text: "#DC2626" },
  "Complaint": { bg: "#FFF7ED", text: "#C2410C" },
  "Suggestion": { bg: "#F0FDF4", text: "#15803D" },
  "Non-functional": { bg: "#ECFEFF", text: "#0E7490" },
};

const statusDot: Record<FeedbackStatus, string> = {
  New: "#D97706", Analyzed: "#059669", Archived: "#94A3B8",
};

const sourceIcon: Partial<Record<FeedbackSource, string>> = {
  Interview: "🎤", Survey: "📋", "Usability Test": "🖥️", "App Review": "⭐",
  Support: "💬", Email: "✉️", "Public Feedback Form": "🌐", "Manual Record": "📝", Other: "📌",
};

// ─── Detail Drawer ────────────────────────────────────────────────────────────

interface FeedbackDetailProps {
  item: FeedbackItem;
  onClose: () => void;
  onArchive: () => void;
  onSave: (text: string, category: FeedbackCategory, isNoise: boolean, metadata?: import("../../types/feedback").FeedbackSourceMetadata | null, sourceDocumentId?: string) => Promise<void>;
  onAnalyze: () => void;
  similar: SimilarFeedbackDto[];
  similarLoading: boolean;
  readOnly: boolean;
  onOpenNeed?: (needId: string) => void;
  onOpenImportBatch: (batchId: string) => void;
  onOpenMatchingReview?: (target: MatchingTarget) => void;
}

function FeedbackDetail({ item, onClose, onArchive, onSave, onAnalyze, similar, similarLoading, readOnly, onOpenNeed, onOpenImportBatch, onOpenMatchingReview }: FeedbackDetailProps) {
  const { tr } = useLanguage();
  const [editing, setEditing] = useState(false);
  const [editText, setEditText] = useState(item.text);
  const [editCat, setEditCat] = useState<FeedbackCategory>(item.category);
  const [editIsNoise, setEditIsNoise] = useState(item.isNoise);
  const [editMetadata, setEditMetadata] = useState(item.sourceMetadata ?? { schema_version: 1 as const });
  const [editDocumentId, setEditDocumentId] = useState("");
  const [documentUploadState, setDocumentUploadState] = useState<SourceUploadState>("idle");
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [analyzing, setAnalyzing] = useState(false);

  const cc = categoryColors[item.category] || categoryColors["Suggestion"];

  return (
    <div data-feedback-detail={item.id} className="w-80 shrink-0 border-l flex flex-col" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
      <div className="flex items-center justify-between px-4 py-3.5 border-b" style={{ borderColor: "var(--border)" }}>
        <div className="flex items-center gap-2">
          <span style={{ fontSize: "11px", fontWeight: 700, color: "#64748B", fontFamily: "var(--font-mono)" }}>{item.id}</span>
          <div className="flex items-center gap-1">
            <div className="w-1.5 h-1.5 rounded-full" style={{ background: statusDot[item.status] }} />
            <span style={{ fontSize: "11px", fontWeight: 500, color: statusDot[item.status] }}>{item.status}</span>
          </div>
        </div>
        <button onClick={onClose}><X size={14} style={{ color: "#94A3B8" }} /></button>
      </div>

      <div className="flex-1 overflow-y-auto px-4 py-4 space-y-4">
        {/* Content */}
        <div>
          <p style={{ fontSize: "10.5px", fontWeight: 600, color: "#94A3B8", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: "6px" }}>{tr.feedback.contentLabel}</p>
          {editing ? (
            <textarea value={editText} onChange={(e) => setEditText(e.target.value)} rows={4}
              className="w-full rounded-md border px-3 py-2 outline-none resize-none"
              style={{ borderColor: "#1E3A8A", fontSize: "13px", background: "#F8FAFC" }} />
          ) : (
            <p className="rounded-lg p-3" style={{ fontSize: "13px", color: "var(--foreground)", lineHeight: 1.6, background: "#F8FAFC", border: "1px solid var(--border)" }}>
              "{item.text}"
            </p>
          )}
        </div>

        <>{item.excluded && <p className="text-sm text-red-700">{tr.conflictReview.excluded}</p>}</>
        <FeedbackOrigin origin={item.origin} onOpenBatch={onOpenImportBatch} />
        <SourceEvidence projectId={item.projectId} subject={{ feedback_id: item.id }} />
        <FeedbackSourceMetadataView value={item.sourceMetadata} />
        {editing && item.sourceMetadataEditable === true && <FeedbackSourceMetadataEditor showReference={false} value={editMetadata} onChange={setEditMetadata} />}
        {editing && (item.sourceDocument || item.sourceDocumentAttachable === true) && <SourceDocumentPicker projectId={item.projectId} value={item.sourceDocument?.id ?? editDocumentId} readOnly={Boolean(item.sourceDocument)} onChange={setEditDocumentId} onUploadStateChange={setDocumentUploadState} />}
        {editing && !item.sourceDocument && item.sourceDocumentAttachable !== true && <p className="text-xs text-amber-800">Không thể gắn lại tài liệu nguồn: Feedback đã được sử dụng, có provenance Import/public form hoặc backend chưa xác minh điều kiện. Nguồn lịch sử được giữ nguyên.</p>}
        {editing && item.sourceMetadataEditable !== true && <p className="text-sm text-amber-800">Metadata nguồn chỉ đọc: Feedback đã được sử dụng hoặc backend chưa xác minh quyền sửa. Nội dung lịch sử được giữ nguyên.</p>}

        {/* Meta */}
        <div className="space-y-2.5">
          {[
            { label: tr.feedbackWorkspace.collectionChannel, value: `${sourceIcon[item.source] ?? ""} ${item.source === "Other" ? tr.common.other : item.source}` },
            ...(item.sourceReference ? [{ label: tr.common.reference, value: item.sourceReference }] : []),
            ...(item.userSegment ? [{ label: tr.common.segment, value: item.userSegment }] : []),
            ...(item.context ? [{ label: tr.common.context, value: item.context }] : []),
            ...(item.notes ? [{ label: "Notes", value: item.notes }] : []),
            { label: tr.common.date, value: item.date },
          ].map(({ label, value }) => (
            <div key={label} className="flex items-start justify-between gap-2">
              <span style={{ fontSize: "11.5px", color: "#94A3B8", flexShrink: 0 }}>{label}</span>
              <span style={{ fontSize: "12px", color: "var(--foreground)", textAlign: "right" }}>{value}</span>
            </div>
          ))}

          <div className="flex items-center justify-between">
            <span style={{ fontSize: "11.5px", color: "#94A3B8" }}>{tr.common.category}</span>
            {editing ? (
              <select value={editCat} onChange={(e) => setEditCat(e.target.value as FeedbackCategory)}
                className="rounded border px-2 py-0.5 outline-none"
                style={{ fontSize: "11.5px", borderColor: "var(--border)", background: "#F8FAFC" }}>
                {CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            ) : (
              <span className="px-2 py-0.5 rounded-md" style={{ background: cc.bg, color: cc.text, fontSize: "11px", fontWeight: 500 }}>{item.category}</span>
            )}
          </div>

          <div className="flex items-center justify-between">
            <span style={{ fontSize: "11.5px", color: "#94A3B8" }}>{tr.feedback.signalNoise}</span>
            {editing ? <label className="flex items-center gap-1.5 text-xs"><input type="checkbox" checked={editIsNoise} onChange={(event) => setEditIsNoise(event.target.checked)} /> Mark as noise</label> : <span style={{ fontSize: "12px", fontWeight: 500, color: item.isNoise ? "#DC2626" : "#059669" }}>{item.isNoise ? tr.feedback.likelyNoise : tr.feedback.usefulSignal}</span>}
          </div>

          {item.groupedNeeds?.length ? (
            <div className="flex items-center justify-between">
              <span style={{ fontSize: "11.5px", color: "#94A3B8" }}>{tr.feedback.groupedNeed}</span>
              <button onClick={() => onOpenNeed?.(item.groupedNeeds![0].needId)} className="flex items-center gap-1 text-right" style={{ fontSize: "12px", color: "#1E3A8A", fontWeight: 500 }}>{item.groupedNeeds[0].needTitle} <ExternalLink size={10} /></button>
            </div>
          ) : item.status === "Analyzed" ? <p style={{ fontSize: "11.5px", color: "#64748B" }}>{tr.matching.noLinkNote}</p> : null}
          {item.status === "Analyzed" && <button onClick={() => onOpenMatchingReview?.({ feedbackId: item.id })} className="text-left text-xs font-medium text-blue-800 underline">{tr.matching.feedbackQueue}</button>}
          {item.groupedNeeds?.length ? <p className="text-right" style={{ fontSize: "10.5px", color: "#64748B" }}>{tr.feedback.groupedAt}: {new Date(item.groupedNeeds[0].linkedAt).toLocaleString()}</p> : null}
        </div>

        <div>
          <p style={{ fontSize: "10.5px", fontWeight: 600, color: "#94A3B8", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: "7px" }}>Similar feedback</p>
          {similarLoading ? (
            <div className="flex items-center gap-2 text-xs text-slate-500"><Loader size={12} className="animate-spin" /> Loading matches...</div>
          ) : similar.length ? (
            <div className="space-y-2">
              {similar.slice(0, 5).map((match) => (
                <div key={match.feedback.id} className="rounded-lg border p-2.5" style={{ borderColor: "var(--border)", background: "#F8FAFC" }}>
                  <p className="line-clamp-2" style={{ fontSize: "11.5px", lineHeight: 1.45 }}>{match.feedback.content}</p>
                  <p className="mt-1" style={{ fontSize: "10.5px", color: "#64748B" }}>{Math.round(Number(match.score) * 100)}% match</p>
                </div>
              ))}
            </div>
          ) : <p style={{ fontSize: "11.5px", color: "#94A3B8" }}>No persisted similarity matches yet.</p>}
        </div>

        {/* AI info */}
        {item.status === "Analyzed" ? (
          <div className="rounded-lg p-3" style={{ background: "#F0F9FF", border: "1px solid #BAE6FD" }}>
            <div className="flex items-center gap-1.5 mb-2">
              <Sparkles size={11} style={{ color: "#1E3A8A" }} />
              <p style={{ fontSize: "10.5px", fontWeight: 600, color: "#1E3A8A", textTransform: "uppercase", letterSpacing: "0.06em" }}>{tr.feedback.aiAnalyzed}</p>
            </div>
            <p style={{ fontSize: "11.5px", color: "#1E3A8A", lineHeight: 1.5 }}>
              {item.isNoise
                ? "This feedback was classified as noise — low value for requirement extraction."
                : "Feedback was classified and grouped with similar records."}
            </p>
            {item.groupedNeeds?.length && (
              <button className="mt-2 flex items-center gap-1 hover:opacity-70 transition-opacity"
                onClick={() => onOpenNeed?.(item.groupedNeeds![0].needId)} style={{ fontSize: "11.5px", color: "#1E3A8A", fontWeight: 500 }}>
                <ExternalLink size={11} /> {item.groupedNeeds[0].needTitle}
              </button>
            )}
          </div>
        ) : readOnly ? null : (
          <div className="rounded-lg p-3" style={{ background: "#FFFBEB", border: "1px solid #FDE68A" }}>
            <p style={{ fontSize: "11.5px", color: "#92400E", marginBottom: "8px" }}>{tr.feedback.notAnalyzed}</p>
            <button onClick={onAnalyze} className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-white hover:opacity-90 transition-all"
              style={{ background: "#1E3A8A", fontSize: "12px", fontWeight: 500 }}>
              <Sparkles size={11} />
              {tr.feedback.analyzeThis}
            </button>
          </div>
        )}
      </div>

      {!readOnly && item.status === "New" && !item.excluded && <div className="px-4 py-3 border-t space-y-2" style={{ borderColor: "var(--border)" }}>
        {editing ? (
          <div className="flex gap-2">
            <button onClick={async () => {
              if (!editText.trim() || saving || documentUploadState !== "idle") return;
              setSaving(true);
              setSaveError(null);
              try {
                const metadata = sourceMetadataPayload(editMetadata);
                const changedMetadata = JSON.stringify(metadata) !== JSON.stringify(sourceMetadataPayload(item.sourceMetadata));
                await onSave(editText.trim(), editCat, editIsNoise, item.sourceMetadataEditable === true && changedMetadata ? metadata : undefined, item.sourceDocumentAttachable === true && editDocumentId ? editDocumentId : undefined);
                setEditing(false);
                toast.success(tr.feedback.changesSaved);
              } catch (error) {
                setSaveError(getErrorMessage(error, tr.feedback.saveError));
              } finally {
                setSaving(false);
              }
            }}
              disabled={saving || !editText.trim() || documentUploadState !== "idle"}
              className="flex-1 py-2 rounded-md text-white text-center hover:opacity-90"
              style={{ background: "#059669", fontSize: "12.5px", fontWeight: 500 }}>
              {saving ? tr.common.saving : tr.common.save}
            </button>
            <button disabled={saving} onClick={() => { setEditing(false); setEditText(item.text); setEditCat(item.category); setEditIsNoise(item.isNoise); setEditMetadata(item.sourceMetadata ?? { schema_version: 1 }); setEditDocumentId(""); setDocumentUploadState("idle"); setSaveError(null); }}
              className="px-3 py-2 rounded-md border hover:bg-gray-50"
              style={{ borderColor: "var(--border)", fontSize: "12.5px" }}>{tr.common.cancel}</button>
          </div>
        ) : (
          <div className="flex gap-2">
            <button onClick={() => { setEditing(true); setEditText(item.text); setEditCat(item.category); setEditIsNoise(item.isNoise); setEditMetadata(item.sourceMetadata ?? { schema_version: 1 }); setEditDocumentId(""); setDocumentUploadState("idle"); setSaveError(null); }} className="flex-1 py-2 rounded-md border hover:bg-gray-50 text-center"
              style={{ borderColor: "var(--border)", fontSize: "12.5px", color: "#374151" }}>{tr.common.edit}</button>
            <button onClick={onArchive} className="flex-1 py-2 rounded-md border hover:bg-red-50 text-center"
              style={{ borderColor: "#FCA5A5", fontSize: "12.5px", color: "#DC2626" }}>{tr.common.archive}</button>
          </div>
        )}
        {saveError && <p style={{ fontSize: "11.5px", color: "#DC2626" }}>{saveError}</p>}
      </div>}
    </div>
  );
}

// ─── Public Link Panel ────────────────────────────────────────────────────────

interface PublicLinkPanelProps {
  project: Project;
  onClose: () => void;
  canManage: boolean;
}

function PublicLinkPanel({ project, onClose, canManage }: PublicLinkPanelProps) {
  const [form, setForm] = useState<PublicFormDto | null>(null);
  const [tokenForm, setTokenForm] = useState<PublicFormTokenDto | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmDisable, setConfirmDisable] = useState(false);

  useEffect(() => {
    getPublicForm(project.id)
      .then(setForm)
      .catch((reason) => {
        if (!(reason instanceof ApiError && reason.status === 404)) setError(getErrorMessage(reason, "Unable to load public form."));
      })
      .finally(() => setLoading(false));
  }, [project.id]);

  const create = async () => {
    setBusy(true); setError(null);
    try {
      const created = await createPublicForm(project.id, { title: `${project.name} feedback`, description: `Share feedback about ${project.productName || project.name}.` });
      setForm(created); setTokenForm(created); toast.success("Public feedback form created");
    } catch (reason) { setError(getErrorMessage(reason, "Unable to create public form.")); } finally { setBusy(false); }
  };

  const rotate = async () => {
    setBusy(true); setError(null);
    try { const rotated = await rotatePublicFormToken(project.id); setForm(rotated); setTokenForm(rotated); toast.success("A new public link was generated"); }
    catch (reason) { setError(getErrorMessage(reason, "Unable to rotate public link.")); } finally { setBusy(false); }
  };

  const toggle = async () => {
    if (!form) return;
    setBusy(true); setError(null);
    try { const updated = await updatePublicForm(project.id, { is_active: !form.is_active }); setForm(updated); setConfirmDisable(false); toast.success(updated.is_active ? "Public link enabled" : "Public link disabled"); }
    catch (reason) { setError(getErrorMessage(reason, "Unable to update public form.")); } finally { setBusy(false); }
  };

  const url = tokenForm?.public_url ?? "Tạo hoặc xoay vòng mã để hiển thị liên kết chia sẻ";
  const handleCopy = () => { if (!tokenForm) return; navigator.clipboard.writeText(tokenForm.public_url).catch(() => {}); toast.success("Link copied"); };

  return (
    <Modal title="Liên kết phản hồi công khai" subtitle="Thu thập phản hồi trực tiếp từ người dùng" onClose={onClose} width="480px">
      <div className="px-5 py-5 space-y-4">
        {loading ? <div className="flex justify-center py-8"><Loader className="animate-spin" /></div> : !form ? (
          <div className="rounded-xl border p-5 text-center" style={{ borderColor: "var(--border)" }}><p className="mb-3 text-sm text-slate-600">This project does not have a public feedback form yet.</p>{canManage && <button disabled={busy} onClick={() => void create()} className="rounded-lg bg-blue-900 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{busy ? "Creating..." : "Create public form"}</button>}</div>
        ) : <>
        {/* Status + URL */}
        <div className="rounded-xl border p-4" style={{ background: "#F8FAFC", borderColor: "var(--border)" }}>
          <div className="flex items-center justify-between mb-3">
            <span style={{ fontSize: "12.5px", fontWeight: 600, color: "#374151" }}>Status</span>
            <span className="flex items-center gap-1.5 px-2.5 py-0.5 rounded-full" style={{ background: form.is_active ? "#ECFDF5" : "#F1F5F9", fontSize: "11px", fontWeight: 600, color: form.is_active ? "#059669" : "#64748B" }}>
              <span className="w-1.5 h-1.5 rounded-full inline-block" style={{ background: form.is_active ? "#059669" : "#94A3B8" }} />
              {form.is_active ? "Đang bật" : "Đã tắt"}
            </span>
          </div>
          <div className="flex items-center gap-2 p-2.5 rounded-lg border" style={{ borderColor: "#BFDBFE", background: "#EFF6FF" }}>
            <Globe size={13} style={{ color: "#1E3A8A", flexShrink: 0 }} />
            <span style={{ fontSize: "12px", color: "#1E3A8A", fontFamily: "var(--font-mono)", flex: 1 }} className="truncate">{url}</span>
          </div>
        </div>

        {/* Actions */}
        <div className="grid grid-cols-3 gap-2">
          <button disabled={!tokenForm} onClick={handleCopy} className="flex flex-col items-center gap-1.5 py-3 rounded-xl border hover:bg-gray-50 disabled:opacity-40 transition-colors" style={{ borderColor: "var(--border)" }}>
            <Copy size={16} style={{ color: "#1E3A8A" }} />
            <span style={{ fontSize: "11.5px", fontWeight: 500, color: "#374151" }}>Copy Link</span>
          </button>
          <button disabled={!tokenForm} onClick={() => tokenForm && window.open(tokenForm.public_url, "_blank", "noopener,noreferrer")} className="flex flex-col items-center gap-1.5 py-3 rounded-xl border hover:bg-gray-50 disabled:opacity-40 transition-colors" style={{ borderColor: "var(--border)" }}>
            <ExternalLink size={16} style={{ color: "#1E3A8A" }} />
            <span style={{ fontSize: "11.5px", fontWeight: 500, color: "#374151" }}>Open Form</span>
          </button>
          <button disabled={busy || !canManage} onClick={() => setConfirmDisable(true)} className="flex flex-col items-center gap-1.5 py-3 rounded-xl border hover:bg-red-50 disabled:opacity-50 transition-colors" style={{ borderColor: form.is_active ? "#FCA5A5" : "var(--border)" }}>
            <X size={16} style={{ color: form.is_active ? "#DC2626" : "#94A3B8" }} />
            <span style={{ fontSize: "11.5px", fontWeight: 500, color: form.is_active ? "#DC2626" : "#64748B" }}>{form.is_active ? "Tắt" : "Bật"}</span>
          </button>
        </div>

        <p style={{ fontSize: "11.5px", color: "#94A3B8", lineHeight: 1.5 }}>
          Người dùng có thể gửi phản hồi không cần tài khoản ReqForge. Phản hồi sẽ xuất hiện trong hộp thư với nguồn "Biểu mẫu phản hồi công khai".
        </p>
        {canManage && <button disabled={busy} onClick={() => void rotate()} className="w-full rounded-lg border py-2 text-xs font-semibold text-blue-900 disabled:opacity-50" style={{ borderColor: "#BFDBFE" }}>{tokenForm ? "Rotate link token" : "Generate a new shareable link"}</button>}
        </>}
        {error && <p className="rounded-lg bg-red-50 p-3 text-xs text-red-700">{error}</p>}
      </div>

      {confirmDisable && (
        <ConfirmDialog
          title={form?.is_active ? "Tắt liên kết phản hồi công khai?" : "Bật liên kết phản hồi công khai?"}
          message={form?.is_active ? "Biểu mẫu sẽ ngừng nhận phản hồi mới." : "Biểu mẫu sẽ sẵn sàng nhận phản hồi mới."}
          confirmLabel={form?.is_active ? "Tắt" : "Bật"}
          confirmDanger={form?.is_active}
          onConfirm={() => void toggle()}
          onCancel={() => setConfirmDisable(false)}
        />
      )}
    </Modal>
  );
}

// ─── Analyze Modal ────────────────────────────────────────────────────────────

interface AnalyzeModalProps {
  feedback: FeedbackItem[];
  selectedIds: Set<string>;
  onSelectedIdsChange: (ids: Set<string>) => void;
  onClose: () => void;
  onRun: (payload: FeedbackAnalysisRequest, signal: AbortSignal) => Promise<AnalysisRunDto>;
  onViewNeeds?: () => void;
  onOpenNeed?: (needId: string) => void;
  onOpenMatchingReview?: (target: MatchingTarget) => void;
}

function AnalyzeModal({ feedback, selectedIds, onSelectedIdsChange, onClose, onRun, onViewNeeds, onOpenNeed, onOpenMatchingReview }: AnalyzeModalProps) {
  const { tr } = useLanguage();
  const [step, setStep] = useState<"config" | "loading" | "done" | "error">("config");
  const [result, setResult] = useState<{ analyzed: number | null; needs: number | null; linked: number | null; noNeed: number | null; pending: number | null }>({ analyzed: null, needs: null, linked: null, noNeed: null, pending: null });
  const [mappings, setMappings] = useState<Array<{ feedbackId: string; needId?: string; needTitle?: string; outcome: string }>>([]);
  const [completedRunId, setCompletedRunId] = useState<string | null>(null);
  const [pendingProposals, setPendingProposals] = useState<Array<{ id: string; feedbackId: string }>>([]);
  const [hasSummary, setHasSummary] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [sortOrder, setSortOrder] = useState<"newest" | "oldest">("newest");
  const [sourceFilter, setSourceFilter] = useState(tr.feedback.allSources);
  const controllerRef = useRef<AbortController | null>(null);
  const available = feedback.filter((item) => item.status === "New" && !item.excluded);
  const visible = [...available]
    .filter((item) => !search.trim() || item.text.toLowerCase().includes(search.toLowerCase()) || item.source.toLowerCase().includes(search.toLowerCase()))
    .filter((item) => sourceFilter === tr.feedback.allSources || item.source === sourceFilter)
    .sort((a, b) => {
      const delta = new Date(b.createdAt ?? b.date).getTime() - new Date(a.createdAt ?? a.date).getTime();
      return sortOrder === "newest" ? delta : -delta;
    });
  const selected = available.filter((item) => selectedIds.has(item.id));
  const maxSelection = 10;

  useEffect(() => () => controllerRef.current?.abort(), []);

  const toggle = (feedbackId: string) => {
    const next = new Set(selectedIds);
    if (next.has(feedbackId)) next.delete(feedbackId);
    else if (next.size < maxSelection) next.add(feedbackId);
    onSelectedIdsChange(next);
  };

  const quickSelect = (count: number) => {
    const ids = [...available]
      .sort((a, b) => new Date(b.createdAt ?? b.date).getTime() - new Date(a.createdAt ?? a.date).getTime())
      .slice(0, count)
      .map((item) => item.id);
    onSelectedIdsChange(new Set(ids));
  };

  const run = async () => {
    if (!selected.length) return;
    setStep("loading");
    setRunError(null);
    const controller = new AbortController();
    controllerRef.current = controller;
    try {
      const analysisRun = await onRun(
        { mode: "SELECTED", feedback_ids: selected.map((item) => item.id) },
        controller.signal,
      );
      const output = analysisRun.output_json;
      const summary = readMatchingSummary(output);
      setHasSummary(summary !== null);
      setCompletedRunId(analysisRun.id);
      setResult({ analyzed: summary?.processed_feedback_count ?? (Array.isArray(output?.feedback_results) ? output.feedback_results.length : null),
        needs: summary?.created_need_count ?? null, linked: summary?.linked_existing_feedback_count ?? null,
        noNeed: summary?.no_need_feedback_count ?? null, pending: summary?.pending_feedback_count ?? null });
      setPendingProposals(Array.isArray(output?.matching_proposals) ? output.matching_proposals.flatMap((value) => {
        if (!value || typeof value !== "object") return [];
        const item = value as Record<string, unknown>;
        return item.status === "PENDING_REVIEW" && typeof item.id === "string" && typeof item.feedback_id === "string"
          ? [{ id: item.id, feedbackId: item.feedback_id }] : [];
      }) : []);
      setMappings(Array.isArray(output?.feedback_mappings) ? output.feedback_mappings.map((item) => ({ feedbackId: String((item as Record<string, unknown>).feedback_id), needId: typeof (item as Record<string, unknown>).need_id === "string" ? String((item as Record<string, unknown>).need_id) : undefined, needTitle: typeof (item as Record<string, unknown>).need_title === "string" ? String((item as Record<string, unknown>).need_title) : undefined, outcome: String((item as Record<string, unknown>).outcome ?? "NO_NEED") })) : []);
      onSelectedIdsChange(new Set());
      setStep("done");
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") return;
      const message = getErrorMessage(error, tr.feedback.analysisError);
      setRunError(message.toLowerCase().includes("timeout") ? tr.feedback.analysisTimeout : message);
      setStep("error");
    } finally {
      controllerRef.current = null;
    }
  };

  const finish = () => {
    if (result.pending !== null && result.pending > 0 && completedRunId) {
      onClose(); onOpenMatchingReview?.({ analysisRunId: completedRunId });
    } else { onViewNeeds ? onViewNeeds() : onClose(); }
  };

  return (
    <Modal title={tr.feedback.analyzeTitle} onClose={onClose} width="620px">
      {step === "config" && (
        <>
          <div className="px-5 py-5 space-y-4">
            <p style={{ fontSize: "13px", color: "#64748B", lineHeight: 1.6 }}>
              {tr.feedback.analyzeDescription}
            </p>
            <div className="flex items-center justify-between gap-3">
              <span style={{ fontSize: "12px", color: "#475569" }}>{tr.feedback.selectionCounter(selected.length)}</span>
              <div className="flex flex-wrap justify-end gap-2">
                <button onClick={() => quickSelect(5)} style={{ fontSize: "12px", color: "#1E3A8A" }}>{tr.feedback.quickFive}</button>
                <button onClick={() => quickSelect(10)} style={{ fontSize: "12px", color: "#1E3A8A" }}>{tr.feedback.quickTen}</button>
                <button onClick={() => onSelectedIdsChange(new Set())} style={{ fontSize: "12px", color: "#64748B" }}>{tr.feedback.clearSelection}</button>
              </div>
            </div>
            <div className="flex gap-2"><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={tr.feedback.search} className="min-w-0 flex-1 rounded-md border px-3 py-2 text-xs outline-none" /><select value={sortOrder} onChange={(e) => setSortOrder(e.target.value as "newest" | "oldest")} className="rounded-md border px-2 text-xs"><option value="newest">{tr.feedback.newest}</option><option value="oldest">{tr.feedback.oldest}</option></select><select value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)} className="rounded-md border px-2 text-xs"><option>{tr.feedback.allSources}</option>{FEEDBACK_SOURCES.map((source) => <option key={source}>{source}</option>)}</select></div>
            <div className="max-h-72 overflow-y-auto rounded-lg border" style={{ borderColor: "var(--border)" }}>
              {visible.map((item) => <label key={item.id} className="flex cursor-pointer items-start gap-3 border-b px-3 py-3 last:border-b-0" style={{ borderColor: "#F1F5F9", background: selectedIds.has(item.id) ? "#EFF6FF" : "#fff" }}>
                <input type="checkbox" checked={selectedIds.has(item.id)} onChange={() => toggle(item.id)} className="mt-1" />
                <span className="min-w-0 flex-1"><span className="block line-clamp-2" style={{ fontSize: "12.5px", color: "#0F172A" }}>{item.text}</span><span className="mt-1 block" style={{ fontSize: "11px", color: "#64748B" }}>{item.source} · {item.date} · {tr.status[item.status]}</span></span>
              </label>)}
              {!visible.length && <p className="px-3 py-6 text-center text-xs text-slate-500">{tr.feedback.noFeedback}</p>}
            </div>
          </div>
          <div className="flex gap-2 px-5 py-4 border-t" style={{ borderColor: "var(--border)" }}>
            <button onClick={onClose} className="px-4 py-2 rounded-md border hover:bg-gray-50"
              style={{ borderColor: "var(--border)", fontSize: "13px", color: "#374151" }}>{tr.common.cancel}</button>
            <button onClick={() => void run()} disabled={!selected.length}
              className="flex-1 flex items-center justify-center gap-2 py-2 rounded-md text-white hover:opacity-90 disabled:opacity-50"
              style={{ background: "#1E3A8A", fontSize: "13px", fontWeight: 500 }}>
              <Sparkles size={13} /> {tr.feedback.analyzeSelected(selected.length)}
            </button>
          </div>
        </>
      )}

      {step === "loading" && (
        <div className="flex flex-col items-center py-12 px-6">
          <Loader size={32} className="animate-spin mb-4" style={{ color: "#1E3A8A" }} />
          <p style={{ fontSize: "14px", fontWeight: 600, color: "var(--foreground)", marginBottom: "4px" }}>
            {tr.feedback.analyzingSelected(selected.length)}
          </p>
          <p style={{ fontSize: "12px", color: "#64748B" }}>{tr.feedback.batchProcessing}</p>
        </div>
      )}

      {step === "done" && (
        <>
          <div className="px-5 py-6 space-y-4">
            <div className="flex items-center gap-3">
              <CheckCircle size={24} style={{ color: "#059669" }} />
              <p style={{ fontSize: "15px", fontWeight: 600, color: "#059669" }}>{tr.feedback.analysisCompleted}</p>
            </div>
            <div className="grid grid-cols-2 gap-3" data-testid="analysis-matching-summary">
              {[
                { label: tr.matching.processed, value: result.analyzed },
                { label: tr.matching.createdNeeds, value: result.needs },
                { label: tr.matching.linkedFeedback, value: result.linked },
                { label: tr.matching.noNeedFeedback, value: result.noNeed },
              ].map((s) => (
                <div key={s.label} className="rounded-xl border p-3 text-center" style={{ background: "#F8FAFC", borderColor: "var(--border)" }}>
                  <p style={{ fontSize: "22px", fontWeight: 700, color: "#1E3A8A", letterSpacing: "-0.04em" }}>{s.value ?? "—"}</p>
                  <p style={{ fontSize: "10px", color: "#94A3B8", marginTop: "2px", lineHeight: 1.3 }}>{s.label}</p>
                </div>
              ))}
            </div>
            <p style={{ fontSize: "12px", color: "#64748B" }}>
              {tr.matching.analyzedNote}
            </p>
            {!hasSummary && <p className="text-xs text-slate-500">{tr.matching.legacySummary}</p>}
            {result.pending !== null && result.pending > 0 && <p role="status" className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">{tr.matching.pendingNotice(result.pending)}</p>}
            {pendingProposals.map((proposal) => <div key={proposal.id} className="rounded-lg border border-amber-200 p-3 text-xs">
              <p>{feedback.find((item) => item.id === proposal.feedbackId)?.text ?? tr.matching.sourceFeedback}</p>
              <button className="mt-2 font-medium text-blue-800 underline" onClick={() => onOpenMatchingReview?.({ proposalId: proposal.id, analysisRunId: completedRunId ?? undefined })}>{tr.matching.openDetail}</button>
            </div>)}
            {completedRunId && <button className="text-sm font-medium text-blue-800 underline" onClick={() => onOpenMatchingReview?.({ analysisRunId: completedRunId })}>{tr.matching.runProposals}</button>}
            {mappings.length > 0 && <div className="space-y-2"><p className="text-xs font-semibold text-slate-700">{tr.feedback.analysisResult}</p>{mappings.map((mapping) => { const source = feedback.find((item) => item.id === mapping.feedbackId); return <div key={mapping.feedbackId} className="rounded-lg border p-2.5 text-xs" style={{ borderColor: "#E2E8F0" }}><p className="line-clamp-1 text-slate-700">{source?.text ?? mapping.feedbackId}</p>{mapping.needId ? <button onClick={() => onOpenNeed?.(mapping.needId!)} className="mt-1 text-left font-medium text-blue-800 hover:underline">→ {mapping.needTitle} · {mapping.outcome === "MATCH_EXISTING" ? tr.feedback.matchedExisting : tr.feedback.createdNew}</button> : <p className="mt-1 text-slate-500">{tr.feedback.noNeedFormed}</p>}</div>; })}</div>}
          </div>
          <div className="flex gap-2 px-5 py-4 border-t" style={{ borderColor: "var(--border)" }}>
            <button onClick={onClose} className="px-4 py-2 rounded-md border hover:bg-gray-50"
              style={{ borderColor: "var(--border)", fontSize: "13px", color: "#374151" }}>{tr.common.close}</button>
            <button onClick={finish} className="flex-1 py-2 rounded-md text-white hover:opacity-90"
              style={{ background: "#1E3A8A", fontSize: "13px", fontWeight: 500 }}>{result.pending !== null && result.pending > 0 ? tr.matching.openQueue : tr.feedback.viewNeeds}</button>
          </div>
        </>
      )}

      {step === "error" && (
        <>
          <div className="px-5 py-8">
            <div className="flex items-center gap-3 mb-3">
              <X size={22} style={{ color: "#DC2626" }} />
              <p style={{ fontSize: "15px", fontWeight: 600, color: "#DC2626" }}>{tr.feedback.analysisFailed}</p>
            </div>
            <p style={{ fontSize: "12.5px", color: "#64748B", lineHeight: 1.6 }}>{runError}</p>
          </div>
          <div className="flex gap-2 px-5 py-4 border-t" style={{ borderColor: "var(--border)" }}>
            <button onClick={onClose} className="px-4 py-2 rounded-md border hover:bg-gray-50" style={{ borderColor: "var(--border)", fontSize: "13px" }}>{tr.common.close}</button>
            <button onClick={() => void run()} className="flex-1 py-2 rounded-md text-white hover:opacity-90" style={{ background: "#1E3A8A", fontSize: "13px", fontWeight: 500 }}>{tr.common.retry}</button>
          </div>
        </>
      )}
    </Modal>
  );
}

// ─── Main Component ───────────────────────────────────────────────────────────

interface FeedbackManagementProps {
  project: Project;
  feedback: FeedbackItem[];
  loading: boolean;
  loadError: string | null;
  onRetry: () => void | Promise<void>;
  onQueryFeedback: (projectId: string, page: number, filters: FeedbackListFilters) => Promise<ListResponse<FeedbackItem>>;
  onRecordFeedback: (payload: FeedbackCreateRequest) => Promise<void>;
  onPreviewImport: (file: File, pdfOcr?: boolean) => Promise<ImportPreviewDto>;
  onConfirmImport: (request: ImportConfirmationRequest) => Promise<FeedbackImportResult>;
  onLoadFeedbackDetail: (feedbackId: string) => Promise<FeedbackItem>;
  onLoadSimilarFeedback: (feedbackId: string) => Promise<SimilarFeedbackDto[]>;
  onSaveFeedback: (feedbackId: string, content: string, category: FeedbackCategory, isNoise: boolean, metadata?: import("../../types/feedback").FeedbackSourceMetadata | null, sourceDocumentId?: string) => Promise<FeedbackItem>;
  onArchiveFeedback: (feedbackId: string) => Promise<FeedbackItem>;
  onDeleteFeedback: (feedbackId: string) => Promise<void>;
  onOpenNeed?: (needId: string) => void;
  onOpenMatchingReview?: (target: MatchingTarget) => void;
  onAnalyzeFeedback: (payload: FeedbackAnalysisRequest, signal?: AbortSignal) => Promise<AnalysisRunDto>;
  onNavigate?: (screen: string) => void;
  showAddModal?: boolean;
  showImportModal?: boolean;
  showPublicLinkModal?: boolean;
  showAnalyzeModal?: boolean;
  onCloseAddModal?: () => void;
  onCloseImportModal?: () => void;
  onClosePublicLinkModal?: () => void;
  onCloseAnalyzeModal?: () => void;
}

export function FeedbackManagement({
  project, feedback, loading: parentLoading, loadError: parentError, onRetry, onQueryFeedback,
  onRecordFeedback, onPreviewImport, onConfirmImport, onLoadFeedbackDetail, onLoadSimilarFeedback, onSaveFeedback, onArchiveFeedback, onDeleteFeedback, onOpenNeed, onOpenMatchingReview,
  onAnalyzeFeedback, onNavigate,
  showAddModal = false, showImportModal = false, showPublicLinkModal = false, showAnalyzeModal = false,
  onCloseAddModal, onCloseImportModal, onClosePublicLinkModal, onCloseAnalyzeModal,
}: FeedbackManagementProps) {
  const { tr, lang } = useLanguage();
  const canEdit = project.currentUserRole !== "VIEWER" && project.status !== "Archived";
  const [params, setParams] = useSearchParams();
  const activeView = readFeedbackView(params);
  const [visitedViews, setVisitedViews] = useState<Set<FeedbackView>>(() => new Set([activeView]));
  useEffect(() => { setVisitedViews((old) => new Set([...old, activeView])); }, [activeView]);
  const switchView = (view: FeedbackView) => setParams((old) => feedbackViewParams(old, view));
  const focusImportBatch = params.get("fb_import_id") ?? undefined;
  const openBatch = (id?: string) => {
    setSelected(null);
    setParams((old) => { const next = feedbackViewParams(old, "imports");
      if (id) next.set("fb_import_id", id); else next.delete("fb_import_id"); return next; });
  };

  const changeFilters = (values: Record<string, string>) => {
    setParams((previous) => { const next = new URLSearchParams(previous); next.delete("fb_page");
      Object.entries(values).forEach(([key, value]) => { if (value) next.set(key, value); else next.delete(key); });
      return next; }, { replace: true });
    setAnalysisSelection(new Set()); setSelected(null);
  };
  const changeFilter = (key: string, value: string) => changeFilters({ [key]: value });
  const search = params.get("fb_search") ?? "";
  const categoryFilter = params.get("fb_category") ?? "All Categories";
  const sourceFilter = params.get("fb_channel") ?? "All Sources";
  const statusFilter = params.get("fb_status") ?? "All";
  const feedbackTab = params.get("fb_tab") === "archived" ? "archived" : "active";
  const dateFrom = params.get("fb_from") ?? "", dateTo = params.get("fb_to") ?? "";
  const originKind = params.get("fb_origin") ?? "", batchId = params.get("fb_batch") ?? "";
  const pageValue = Number(params.get("fb_page") ?? 1);
  const feedbackPage = Number.isSafeInteger(pageValue) && pageValue > 0 ? pageValue : 1;
  const setSearch = (value: string) => changeFilter("fb_search", value);
  const setCategoryFilter = (value: string) => changeFilter("fb_category", value === "All Categories" ? "" : value);
  const setSourceFilter = (value: string) => changeFilter("fb_channel", value === "All Sources" ? "" : value);
  const setStatusFilter = (value: string) => changeFilter("fb_status", value === "All" ? "" : value);
  const clearFilters = () => { setParams((previous) => { const next = new URLSearchParams(previous); for (const key of [...next.keys()]) if (key.startsWith("fb_") && !["fb_view", "fb_import_id", "fb_exclusion_id"].includes(key)) next.delete(key); return next; }, { replace: true }); setAnalysisSelection(new Set()); setSelected(null); };
  const setFeedbackPage = (page: number) => { setParams((previous) => { const next = new URLSearchParams(previous); next.set("fb_page", String(page)); return next; }, { replace: true }); setAnalysisSelection(new Set()); setSelected(null); };
  let window: Pick<FeedbackListFilters, "recorded_from" | "recorded_before"> = {};
  let invalidWindow = false;
  try { window = ingestionWindow(dateFrom, dateTo); } catch { invalidWindow = true; }
  const query: FeedbackListFilters = { ...window, tab: feedbackTab === "archived" ? "ARCHIVED" : "ACTIVE",
    status: feedbackTab === "active" && statusFilter !== "All" ? statusFilter.toUpperCase() : undefined,
    search: search.trim() || undefined, channel: sourceFilter !== "All Sources" ? sourceFilter.toUpperCase().replace(/ /g, "_") : undefined,
    category: categoryFilter !== "All Categories" ? categoryFilter.toUpperCase().replace(/[ -]/g, "_") : undefined,
    origin_kind: originKind ? originKind as FeedbackListFilters["origin_kind"] : undefined, import_batch_id: batchId || undefined };
  const queryKey = JSON.stringify([project.id, feedbackPage, query, dateFrom, dateTo]);
  const [queryResult, setQueryResult] = useState<{ key: string; rows: FeedbackItem[]; total: number } | null>(null);
  const [queryLoading, setQueryLoading] = useState(true);
  const [queryError, setQueryError] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const contradictionWarning = useContradictionWarning(project.id, feedback, refreshKey);
  const warningCount = contradictionWarning?.pending ?? contradictionWarning?.total ?? 0;
  const queryTicket = useRef(0);
  useEffect(() => {
    const ticket = ++queryTicket.current;
    if (invalidWindow) { setQueryLoading(false); setQueryError(tr.feedbackFilters.invalid); return; }
    setQueryLoading(true); setQueryError(null);
    void onQueryFeedback(project.id, feedbackPage, query).then((response) => {
      if (ticket !== queryTicket.current) return;
      const last = Math.max(1, Math.ceil(response.meta.total / 20));
      if (feedbackPage > last) { setFeedbackPage(last); return; }
      setQueryResult({ key: queryKey, rows: response.data, total: response.meta.total });
    }).catch(() => { if (ticket === queryTicket.current) { setQueryResult(null); setQueryError(tr.feedback.loadError); } })
      .finally(() => { if (ticket === queryTicket.current) setQueryLoading(false); });
    return () => { queryTicket.current++; };
  }, [queryKey, onQueryFeedback, feedback, refreshKey]);
  const filtered = !invalidWindow && queryResult?.key === queryKey ? queryResult.rows : [];
  const resultTotal = !invalidWindow && queryResult?.key === queryKey ? queryResult.total : 0;
  const loading = queryLoading || (!invalidWindow && !queryError && queryResult?.key !== queryKey);
  const loadError = invalidWindow ? tr.feedbackFilters.invalid : queryError;
  const analysisPool = useMemo(() => [...new Map([...feedback, ...filtered].map((row) => [row.id, row])).values()], [feedback, queryResult, queryKey]);
  const refreshResults = () => { setRefreshKey((value) => value + 1); void onRetry(); };
  const [selected, setSelected] = useState<FeedbackItem | null>(null);
  const [detailLoadingId, setDetailLoadingId] = useState<string | null>(null);
  const [archiveTarget, setArchiveTarget] = useState<FeedbackItem | null>(null);
  const [archiving, setArchiving] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<FeedbackItem | null>(null);

  const [localShowRecord, setLocalShowRecord] = useState(false);
  const [localShowImport, setLocalShowImport] = useState(false);
  const [localShowAnalyze, setLocalShowAnalyze] = useState(false);
  const [showPublicLink, setShowPublicLink] = useState(false);
  const [analysisSelection, setAnalysisSelection] = useState<Set<string>>(new Set());
  const [openActionMenu, setOpenActionMenu] = useState<string | null>(null);
  const [similarFeedback, setSimilarFeedback] = useState<SimilarFeedbackDto[]>([]);
  const [similarLoading, setSimilarLoading] = useState(false);

  useEffect(() => {
    setAnalysisSelection((current) => {
      const allowed = new Set(analysisPool.filter((item) => item.status === "New" && !item.excluded).map((item) => item.id));
      const next = new Set([...current].filter((id) => allowed.has(id)));
      return next.size === current.size ? current : next;
    });
  }, [analysisPool]);


  const showRecord = showAddModal || localShowRecord;
  const showImport = showImportModal || localShowImport;
  const showPublicLinkVisible = showPublicLink || showPublicLinkModal;
  const showAnalyze = localShowAnalyze || showAnalyzeModal;
  const closeRecord = () => { setLocalShowRecord(false); onCloseAddModal?.(); setRecordForm(emptyRecord()); setRecordError(""); setRecordSubmitError(null); setRecordUploadState("idle"); };
  const closeImport = () => {
    setLocalShowImport(false);
    onCloseImportModal?.();

  };
  const closePublicLinkVisible = () => { setShowPublicLink(false); onClosePublicLinkModal?.(); };

  // Record Feedback form
  const emptyRecord = () => ({
    text: "", source: "Interview" as FeedbackSource, userSegment: "",
    sourceDocumentId: "", collectedDate: new Date().toLocaleDateString("vi-VN", { day: "numeric", month: "long", year: "numeric" }),
    context: "", notes: "", metadata: { schema_version: 1 } as import("../../types/feedback").FeedbackSourceMetadata,
  });
  const [recordForm, setRecordForm] = useState(emptyRecord());
  const [recordError, setRecordError] = useState("");
  const [recordSubmitError, setRecordSubmitError] = useState<string | null>(null);
  const [recording, setRecording] = useState(false);
  const [recordUploadState, setRecordUploadState] = useState<SourceUploadState>("idle");

  const newCount = filtered.filter((f) => f.status === "New").length;
  const analyzedCount = filtered.filter((f) => f.status === "Analyzed").length;
  const archivedCount = filtered.filter((f) => f.status === "Archived").length;

  const parseFeedbackDate = (value: string): string | null => {
    const trimmed = value.trim();
    if (!trimmed) return null;
    const vietnameseDate = trimmed.match(/^(\d{1,2})\s+tháng\s+(\d{1,2}),?\s+(\d{4})$/i);
    const parsed = vietnameseDate
      ? new Date(Date.UTC(Number(vietnameseDate[3]), Number(vietnameseDate[2]) - 1, Number(vietnameseDate[1])))
      : new Date(trimmed);
    if (Number.isNaN(parsed.getTime())) {
      throw new Error("Collection Date must be a valid date.");
    }
    return parsed.toISOString();
  };

  const handleRecord = async () => {
    if (!recordForm.text.trim()) { setRecordError("Feedback content is required"); return; }
    if (recording || recordUploadState !== "idle") return;
    setRecording(true);
    setRecordSubmitError(null);
    try {
      await onRecordFeedback({
        content: recordForm.text.trim(),
        source: recordForm.source,
        user_segment: recordForm.userSegment.trim() || null,
        context: recordForm.context.trim() || null,
        notes: recordForm.notes.trim() || null,
        ...(sourceMetadataPayload(recordForm.metadata) ? { source_metadata: sourceMetadataPayload(recordForm.metadata) } : {}),
        ...(recordForm.sourceDocumentId ? { source_document_id: recordForm.sourceDocumentId } : {}),
        feedback_date: parseFeedbackDate(recordForm.collectedDate),
      });
      closeRecord();
      toast.success(tr.feedback.recordedSuccess);
    } catch (error) {
      setRecordSubmitError(getErrorMessage(error, tr.feedback.recordError));
    } finally {
      setRecording(false);
    }
  };

  const handleOpenFeedback = async (item: Pick<FeedbackItem, "id">, force = false) => {
    if (!force && selected?.id === item.id) {
      setSelected(null);
      return;
    }
    if (detailLoadingId) return;
    setDetailLoadingId(item.id);
    setSimilarLoading(true);
    setSimilarFeedback([]);
    const toastId = toast.loading(tr.feedback.detailLoading);
    try {
      const [detail, similar] = await Promise.all([
        onLoadFeedbackDetail(item.id),
        onLoadSimilarFeedback(item.id),
      ]);
      setSelected(detail);
      setSimilarFeedback(similar);
      toast.dismiss(toastId);
    } catch (error) {
      toast.error(getErrorMessage(error, tr.feedback.detailError), { id: toastId });
    } finally {
      setDetailLoadingId(null);
      setSimilarLoading(false);
    }
  };

  const requestAnalyzeSingle = (item: FeedbackItem) => {
    if (item.status !== "New" || item.excluded || !canEdit) return;
    setAnalysisSelection(new Set([item.id]));
    setLocalShowAnalyze(true);
  };

  const openAnalyzeModal = () => {
    setLocalShowAnalyze(true);
  };

  const toggleAnalysisSelection = (feedbackId: string) => {
    setAnalysisSelection((current) => {
      const next = new Set(current);
      next.has(feedbackId) ? next.delete(feedbackId) : next.add(feedbackId);
      return next;
    });
  };


  return (
    <div className="flex flex-1 overflow-hidden">
      <div className="flex-1 overflow-y-auto">
        <div className="p-3 sm:px-6 sm:py-5">

          {/* Header and URL-backed workspace tabs */}
          <header className="mb-5 flex flex-col gap-4 xl:flex-row xl:items-start xl:justify-between">
            <div className="min-w-0">
              <h1 className="text-xl font-bold tracking-tight text-slate-900">{tr.feedback.inboxTitle}</h1>
              <p className="mt-1 text-sm text-slate-500">{tr.feedback.inboxSubtitle}</p>
            </div>
            {canEdit && <div className="flex flex-wrap items-center gap-2">
              <button onClick={() => setLocalShowImport(true)} className={feedbackPrimary}><Upload size={15} />Import</button>
              <button onClick={() => setLocalShowRecord(true)} className={feedbackAction}><Plus size={15} />{tr.feedbackWorkspace.add}</button>
              <button onClick={openAnalyzeModal} className={feedbackAction}><Sparkles size={15} />{analysisSelection.size ? tr.feedback.analyzeSelected(analysisSelection.size) : tr.feedback.analyze}</button>
              <button onClick={() => setShowPublicLink(true)} title={tr.feedbackWorkspace.publicLink} aria-label={tr.feedbackWorkspace.publicLink} className="rounded-lg border border-slate-200 p-2.5 text-slate-500"><Link2 size={16} /></button>
            </div>}
          </header>
          <nav data-feedback-workspace role="tablist" aria-label={tr.feedbackWorkspace.navigation} className="mb-5 flex gap-1 overflow-x-auto border-b border-slate-200" onKeyDown={(event) => {
            const links = [...event.currentTarget.querySelectorAll<HTMLAnchorElement>('[role="tab"]')];
            const index = links.indexOf(document.activeElement as HTMLAnchorElement);
            const next = event.key === "ArrowRight" ? (index + 1) % links.length : event.key === "ArrowLeft" ? (index + links.length - 1) % links.length : event.key === "Home" ? 0 : event.key === "End" ? links.length - 1 : -1;
            if (next >= 0) { event.preventDefault(); links[next].focus(); links[next].click(); }
          }}>
            {feedbackViews.map((view) => <Link key={view} id={`feedback-tab-${view}`} role="tab" aria-selected={activeView === view} aria-controls={`feedback-panel-${view}`} tabIndex={activeView === view ? 0 : -1}
              aria-label={tr.feedbackWorkspace.tabs[view]} to={{ search: `?${feedbackViewParams(params, view)}` }}
              className={`whitespace-nowrap border-b-2 px-4 py-3 text-sm font-semibold transition-colors ${activeView === view ? "border-blue-800 bg-blue-50 text-blue-900" : "border-transparent text-slate-500 hover:bg-slate-50 hover:text-slate-900"}`}>
              {tr.feedbackWorkspace.tabs[view]}{view === "contradictions" && warningCount > 0 && <span data-contradiction-badge className="ml-2 inline-flex min-w-5 items-center justify-center rounded-full bg-red-700 px-1.5 text-xs text-white" aria-label={tr.feedbackWorkspace.viewContradictions}>{contradictionWarning?.pending ?? "!"}</span>}
            </Link>)}
          </nav>
          <section id="feedback-panel-inbox" role="tabpanel" aria-labelledby="feedback-tab-inbox" hidden={activeView !== "inbox"} style={activeView !== "inbox" ? { display: "none" } : undefined}>
          {warningCount > 0 && <aside data-contradiction-warning role="status" className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-red-300 bg-red-50 p-4 text-red-900">
            <p className="min-w-0 flex-1 text-sm font-medium">{contradictionWarning?.pending !== undefined ? tr.feedbackWorkspace.pendingWarning(warningCount) : tr.feedbackWorkspace.legacyWarning(warningCount)}</p>
            <button onClick={() => switchView("contradictions")} className={feedbackPrimary}>{tr.feedbackWorkspace.viewContradictions}</button>
          </aside>}
          {contradictionWarning?.error && <p className="mb-3 text-sm text-amber-800">{tr.feedbackWorkspace.warningError} <button className="rounded border px-2 py-1" onClick={refreshResults}>{tr.common.retry}</button></p>}
          {/* Summary Stats */}
          <div className="grid grid-cols-2 gap-3 mb-5 xl:grid-cols-4">
            {[
              { label: tr.feedbackFilters.results, value: resultTotal, color: "#1E3A8A", bg: "#EFF6FF", filter: "All" },
              { label: `${tr.status.New} · ${tr.feedbackFilters.onPage}`, value: newCount, color: "#D97706", bg: "#FFFBEB", filter: "New" },
              { label: `${tr.status.Analyzed} · ${tr.feedbackFilters.onPage}`, value: analyzedCount, color: "#059669", bg: "#ECFDF5", filter: "Analyzed" },
              { label: `${tr.status.Archived} · ${tr.feedbackFilters.onPage}`, value: archivedCount, color: "#64748B", bg: "#F1F5F9", filter: "Archived" },
            ].map((s) => (
              <div key={s.label}
                className="rounded-xl border p-3.5"
                style={{ background: "var(--card)", borderColor: "var(--border)" }}>
                <p style={{ fontSize: "24px", fontWeight: 700, color: s.color, letterSpacing: "-0.04em", lineHeight: 1 }}>{s.value}</p>
                <p style={{ fontSize: "11.5px", color: "#64748B", marginTop: "3px" }}>{s.label}</p>
              </div>
            ))}
          </div>

          <div className="mb-4 flex items-center gap-1 border-b" style={{ borderColor: "var(--border)" }}>
            <button onClick={() => { changeFilters({ fb_tab: "active", fb_status: "" }); }} className="px-3 py-2" style={{ color: feedbackTab === "active" ? "#1E3A8A" : "#64748B", borderBottom: feedbackTab === "active" ? "2px solid #1E3A8A" : "2px solid transparent", fontSize: "12.5px", fontWeight: 600 }}>{tr.feedback.activeTab}</button>
            <button onClick={() => { changeFilters({ fb_tab: "archived", fb_status: "" }); }} className="px-3 py-2" style={{ color: feedbackTab === "archived" ? "#1E3A8A" : "#64748B", borderBottom: feedbackTab === "archived" ? "2px solid #1E3A8A" : "2px solid transparent", fontSize: "12.5px", fontWeight: 600 }}>{tr.feedback.archivedTab}</button>
          </div>

          {/* Filters */}
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-2 px-3 py-2 rounded-md border min-w-[180px] flex-1"
              style={{ borderColor: "var(--border)", background: "#fff" }}>
              <Search size={13} style={{ color: "#94A3B8" }} />
              <input type="text" placeholder={tr.feedback.search} value={search} onChange={(e) => setSearch(e.target.value)}
                className="bg-transparent outline-none flex-1" style={{ fontSize: "13px" }} />
            </div>
            <SimpleSelect value={sourceFilter}
              options={["All Sources", ...FEEDBACK_SOURCES]}
              onChange={setSourceFilter} />
            <SimpleSelect value={categoryFilter}
              options={["All Categories", ...CATEGORIES]}
              onChange={setCategoryFilter} />
            {feedbackTab === "active" && <SimpleSelect value={statusFilter} options={["All", "New", "Analyzed"]} onChange={setStatusFilter} />}
            <span style={{ fontSize: "11.5px", color: "#94A3B8", marginLeft: "auto" }}>{resultTotal} · {tr.feedbackFilters.results}</span>
          </div>

          <div className="mb-4 space-y-2 rounded-lg border border-slate-200 p-3" data-feedback-filters>
            <div className="grid min-w-0 gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <label className="text-xs text-slate-600">{tr.feedbackFilters.from}<input type="date" aria-label={tr.feedbackFilters.from} value={dateFrom} onChange={(event) => changeFilter("fb_from", event.target.value)} className="mt-1 block min-w-0 w-full rounded-lg border p-2 text-sm" /></label>
              <label className="text-xs text-slate-600">{tr.feedbackFilters.to}<input type="date" aria-label={tr.feedbackFilters.to} value={dateTo} onChange={(event) => changeFilter("fb_to", event.target.value)} className="mt-1 block min-w-0 w-full rounded-lg border p-2 text-sm" /></label>
              <label className="text-xs text-slate-600">{tr.feedbackFilters.origin}<select aria-label={tr.feedbackFilters.origin} value={originKind} onChange={(event) => { changeFilters({ fb_origin: event.target.value, fb_batch: "" }); }} className="mt-1 block min-w-0 w-full rounded-lg border p-2 text-sm">
                <option value="">{tr.feedbackFilters.allOrigins}</option><option value="FILE_IMPORT">{tr.feedbackFilters.file}</option><option value="MANUAL">{tr.feedbackFilters.manual}</option><option value="PUBLIC_FORM">{tr.feedbackFilters.public}</option><option value="UNKNOWN">{tr.feedbackFilters.unknown}</option>
              </select></label>
              <ImportBatchFilter key={project.id} projectId={project.id} value={batchId} refreshKey={refreshKey} onChange={(value) => { changeFilters({ fb_batch: value, fb_origin: value ? "FILE_IMPORT" : "" }); }} />
            </div>
            <p className="text-xs text-slate-500"><span title={tr.feedbackFilters.help}>{tr.feedbackWorkspace.filterHelp}</span> {tr.feedbackFilters.timezone}: {Intl.DateTimeFormat().resolvedOptions().timeZone}</p>
            {invalidWindow && <p role="alert" className="text-sm text-red-700">{tr.feedbackFilters.invalid}</p>}
            <div className="flex gap-3"><button onClick={clearFilters} className={feedbackAction}>{tr.feedbackFilters.clear}</button><button onClick={refreshResults} className={feedbackAction}>{tr.feedbackFilters.refresh}</button></div>
          </div>

          {analysisSelection.size > 0 && (
            <div className="mb-4 flex items-center justify-between rounded-lg border px-3 py-2" style={{ background: "#EFF6FF", borderColor: "#BFDBFE" }}>
              <span style={{ color: "#1E3A8A", fontSize: "12.5px", fontWeight: 500 }}>{tr.feedback.selectedForAnalysis(analysisSelection.size)}</span>
              <button onClick={openAnalyzeModal} className="rounded-md px-3 py-1.5 text-white" style={{ background: "#1E3A8A", fontSize: "12px", fontWeight: 600 }}>{tr.feedback.analyzeSelected(analysisSelection.size)}</button>
            </div>
          )}

          {/* Feedback List */}
          {loading ? (
            <div className="flex flex-col items-center justify-center py-16 rounded-xl border"
              style={{ background: "var(--card)", borderColor: "var(--border)" }}>
              <Loader size={22} className="animate-spin" style={{ color: "#1E3A8A", marginBottom: "8px" }} />
              <p style={{ fontSize: "13px", color: "#64748B" }}>{tr.feedback.loading}</p>
            </div>
          ) : loadError ? (
            <div className="flex flex-col items-center justify-center py-16 rounded-xl border"
              style={{ background: "var(--card)", borderColor: "var(--border)" }}>
              <p style={{ fontSize: "14px", fontWeight: 500, color: "#64748B" }}>{tr.feedback.loadError}</p>
              <p style={{ fontSize: "12.5px", color: "#94A3B8", marginTop: "4px", marginBottom: "10px" }}>{loadError}</p>
              <button onClick={refreshResults} style={{ fontSize: "12.5px", color: "#1E3A8A" }}>{tr.feedback.retry}</button>
            </div>
          ) : filtered.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-16 rounded-xl border"
              style={{ background: "var(--card)", borderColor: "var(--border)" }}>
              <Search size={20} style={{ color: "#CBD5E1", marginBottom: "8px" }} />
              <p style={{ fontSize: "14px", fontWeight: 500, color: "#64748B" }}>{tr.feedback.noFeedback}</p>
              <button onClick={clearFilters}
                style={{ fontSize: "12.5px", color: "#1E3A8A", marginTop: "6px" }}>{tr.feedback.clearFilters}</button>
            </div>
          ) : (
            <div className="rounded-xl border overflow-x-auto" style={{ background: "var(--card)", borderColor: "var(--border)" }}>
              <table className="w-full min-w-[700px]">
                <thead>
                  <tr style={{ background: "#F8FAFC", borderBottom: "1px solid var(--border)" }}>
                    {["ID", tr.feedback.feedbackColumn, tr.feedbackWorkspace.collectionChannel, tr.feedbackFilters.recordedAt, tr.common.status, tr.feedback.analyze, ""].map((col) => (
                      <th key={col} className="px-4 py-3 text-left" style={{ fontSize: "11px", fontWeight: 600, color: "#94A3B8", letterSpacing: "0.04em", textTransform: "uppercase" }}>{col}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((fb, i) => {
                    const cc = categoryColors[fb.category] || categoryColors["Suggestion"];
                    const isSelected = selected?.id === fb.id;
                    return (
                      <tr key={fb.id} onClick={() => void handleOpenFeedback(fb)}
                        className="cursor-pointer border-b transition-colors"
                        style={{ borderColor: "var(--border)", opacity: detailLoadingId === fb.id ? 0.65 : 1, background: isSelected ? "#EFF6FF" : i % 2 === 0 ? "#fff" : "#FAFBFC" }}
                        onMouseEnter={(e) => { if (!isSelected) (e.currentTarget as HTMLTableRowElement).style.background = "#F8FAFC"; }}
                        onMouseLeave={(e) => { if (!isSelected) (e.currentTarget as HTMLTableRowElement).style.background = i % 2 === 0 ? "#fff" : "#FAFBFC"; }}
                      >
                        <td className="px-4 py-3 w-24 shrink-0">
                          <span style={{ fontSize: "11px", fontFamily: "var(--font-mono)", color: "#94A3B8", whiteSpace: "nowrap" }}>{fb.id}</span>
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-1.5 mb-1 flex-wrap">
                            <span className="px-1.5 py-0 rounded whitespace-nowrap" style={{ background: cc.bg, color: cc.text, fontSize: "10px", fontWeight: 600 }}>{fb.category}</span>
                            {fb.isNoise && <span className="px-1.5 py-0 rounded" style={{ background: "#FEF2F2", color: "#DC2626", fontSize: "10px", fontWeight: 600 }}>{tr.feedback.noise}</span>}
                          </div>
                          <p style={{ fontSize: "12.5px", color: "var(--foreground)", lineHeight: 1.4 }} className="line-clamp-2">"{fb.text}"</p>
                          {fb.context && <p style={{ fontSize: "11px", color: "#94A3B8", marginTop: "2px" }}>{fb.context}</p>}
                        </td>
                        <td className="px-4 py-3 whitespace-nowrap" title={tr.feedbackWorkspace.channelHelp}>
                          <span style={{ fontSize: "12px", color: "#64748B" }}>
                            {sourceIcon[fb.source] ?? ""} {fb.source === "Other" ? tr.common.other : fb.source}
                          </span>
                          {fb.origin?.kind === "FILE_IMPORT" && <p className="text-xs text-slate-500">{tr.feedbackWorkspace.importChannel}</p>}
                          {fb.sourceReference && <p style={{ fontSize: "10.5px", color: "#94A3B8", marginTop: "1px" }}>{fb.sourceReference}</p>}
                        </td>
                        <td className="px-4 py-3 whitespace-nowrap" title={tr.feedbackWorkspace.channelHelp}>
                          <span style={{ fontSize: "12px", color: "#64748B" }}>{fb.recordedAt ? new Date(fb.recordedAt).toLocaleString(lang === "VI" ? "vi-VN" : "en-US") : tr.feedbackFilters.unknownDate}</span>
                        </td>
                        <td className="px-4 py-3 whitespace-nowrap">
                          <div className="flex items-center gap-1.5">
                            <div className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: statusDot[fb.status] }} />
                            <span style={{ fontSize: "12px", fontWeight: 500, color: statusDot[fb.status] }}>{tr.status[fb.status]}</span>
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          {fb.status === "New" ? <button
                            role="switch"
                            aria-checked={analysisSelection.has(fb.id)}
                            disabled={!canEdit || fb.status !== "New" || fb.excluded}
                            aria-disabled={!canEdit || fb.status !== "New" || fb.excluded}
                            onClick={(event) => { event.stopPropagation(); if (canEdit && fb.status === "New" && !fb.excluded) toggleAnalysisSelection(fb.id); }}
                            className="relative h-5 w-9 rounded-full transition-colors disabled:opacity-40"
                            style={{ background: analysisSelection.has(fb.id) ? "#1E3A8A" : "#CBD5E1" }}
                            title={tr.feedback.selectForAnalysis}
                          >
                            <span className="absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-all" style={{ left: analysisSelection.has(fb.id) ? "18px" : "2px" }} />
                          </button> : fb.status === "Analyzed" ? <span style={{ fontSize: "11px", color: "#059669", fontWeight: 600 }}>{tr.feedback.analyzedLabel}</span> : null}
                        </td>
                        <td className="px-4 py-3">
                          <div className="relative flex justify-end">
                            <button aria-label={tr.feedback.moreActions} onClick={(e) => { e.stopPropagation(); setOpenActionMenu(openActionMenu === fb.id ? null : fb.id); }} className="rounded p-1.5 hover:bg-slate-100">
                              <MoreHorizontal size={15} style={{ color: "#64748B" }} />
                            </button>
                            {openActionMenu === fb.id && <div className="absolute right-0 top-8 z-30 w-40 rounded-lg border bg-white py-1 shadow-lg" style={{ borderColor: "var(--border)" }} onClick={(e) => e.stopPropagation()}>
                              <button onClick={() => { setOpenActionMenu(null); void handleOpenFeedback(fb); }} className="block w-full px-3 py-2 text-left text-xs hover:bg-slate-50">{tr.feedback.viewDetails}</button>
                              {canEdit && fb.status === "New" && !fb.excluded && <button onClick={() => { setOpenActionMenu(null); void handleOpenFeedback(fb); }} className="block w-full px-3 py-2 text-left text-xs hover:bg-slate-50">{tr.common.edit}</button>}
                              {canEdit && fb.status !== "Archived" && <button onClick={() => { setOpenActionMenu(null); setArchiveTarget(fb); }} className="block w-full px-3 py-2 text-left text-xs hover:bg-slate-50">{tr.feedback.archive}</button>}
                              {canEdit && <button onClick={() => { setOpenActionMenu(null); setDeleteTarget(fb); }} className="block w-full px-3 py-2 text-left text-xs text-red-600 hover:bg-red-50">{tr.common.delete}</button>}
                            </div>}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <div className="flex items-center justify-between px-4 py-2.5 border-t" style={{ borderColor: "var(--border)", background: "#F8FAFC" }}>
                <span style={{ fontSize: "12px", color: "#94A3B8" }}>
                  {tr.feedbackFilters.page(feedbackPage, Math.max(1, Math.ceil(resultTotal / 20)), resultTotal)}
                </span>
              </div>
            </div>
          )}
      <nav className="flex justify-end items-center gap-3 border-t p-3" aria-label={tr.feedbackFilters.results}>
        <button disabled={loading || feedbackPage <= 1} onClick={() => setFeedbackPage(feedbackPage - 1)} className="rounded border px-3 py-2 text-sm disabled:opacity-40">{tr.common.previous}</button>
        <span className="text-xs">{tr.feedbackFilters.page(feedbackPage, Math.max(1, Math.ceil(resultTotal / 20)), resultTotal)}</span>
        <button disabled={loading || feedbackPage * 20 >= resultTotal} onClick={() => setFeedbackPage(feedbackPage + 1)} className="rounded border px-3 py-2 text-sm disabled:opacity-40">{tr.common.next}</button>
      </nav>


          </section>
          <section id="feedback-panel-imports" role="tabpanel" aria-labelledby="feedback-tab-imports" hidden={activeView !== "imports"} style={activeView !== "imports" ? { display: "none" } : undefined}>
            {(visitedViews.has("imports") || activeView === "imports") && <FeedbackImportHistory key={project.id} projectId={project.id} canEdit={canEdit} focusBatchId={focusImportBatch}
              onSelectBatch={openBatch} onClose={() => switchView("inbox")} onUndone={async () => { setSelected(null); setOpenActionMenu(null); await onRetry(); setRefreshKey((v) => v + 1); }} />}
          </section>
          <section id="feedback-panel-contradictions" role="tabpanel" aria-labelledby="feedback-tab-contradictions" hidden={activeView !== "contradictions"} style={activeView !== "contradictions" ? { display: "none" } : undefined}>
            {(visitedViews.has("contradictions") || activeView === "contradictions") && <FeedbackContradictions key={project.id} projectId={project.id} active={activeView === "contradictions"} refreshKey={refreshKey} feedbackRevision={feedback} canEdit={canEdit} onUpdated={() => { setSelected(null); setRefreshKey((v) => v + 1); void onRetry(); }} onClose={() => switchView("inbox")} onOpenFeedback={(id) => { void handleOpenFeedback({ id }, true); }} />}
          </section>
          <section id="feedback-panel-excluded" role="tabpanel" aria-labelledby="feedback-tab-excluded" hidden={activeView !== "excluded"} style={activeView !== "excluded" ? { display: "none" } : undefined}>
            {(visitedViews.has("excluded") || activeView === "excluded") && <ExcludedFeedback key={project.id} projectId={project.id} active={activeView === "excluded"} refreshKey={refreshKey} onClose={() => switchView("inbox")} onOpenFeedback={(id) => { void handleOpenFeedback({ id }, true); }} onOpenBatch={openBatch} />}
          </section>
        </div>
      </div>

      {/* Detail Drawer */}
      {selected && selected.projectId === project.id && (
        <FeedbackDetail
          key={selected.id}
          item={selected}
          onClose={() => setSelected(null)}
          onArchive={() => setArchiveTarget(selected)}
          onOpenImportBatch={openBatch}
          onSave={async (text, category, isNoise, metadata, sourceDocumentId) => {
            const updated = await onSaveFeedback(selected.id, text, category, isNoise, metadata, sourceDocumentId);
            setSelected(updated);
          }}
          onAnalyze={() => requestAnalyzeSingle(selected)}
          similar={similarFeedback}
          similarLoading={similarLoading}
          readOnly={!canEdit || Boolean(selected.excluded)}
          onOpenNeed={onOpenNeed}
          onOpenMatchingReview={onOpenMatchingReview}
        />
      )}

      {/* Record Feedback Modal */}
      {showRecord && (
        <Modal title="Ghi nhận phản hồi" subtitle="Ghi lại phản hồi thu thập từ người dùng hoặc nguồn bên ngoài" onClose={closeRecord} width="520px">
          <div className="px-5 py-5 space-y-4">
            <p style={{ fontSize: "12px", color: "#64748B", lineHeight: 1.5, padding: "10px 12px", background: "#F0F9FF", borderRadius: "8px", border: "1px solid #BAE6FD" }}>
              Ghi lại phản hồi từ phỏng vấn, khảo sát, yêu cầu hỗ trợ, kiểm thử khả dụng hoặc nguồn bên ngoài khác.
            </p>

            <div>
              <label style={{ fontSize: "12.5px", fontWeight: 500, color: "#374151", display: "block", marginBottom: "5px" }}>
                Nội dung phản hồi <span style={{ color: "#DC2626" }}>*</span>
              </label>
              <textarea value={recordForm.text}
                onChange={(e) => { setRecordForm(f => ({ ...f, text: e.target.value })); setRecordError(""); }}
                rows={3} placeholder="Nhập nội dung phản hồi đã thu thập…"
                className="w-full rounded-md border px-3 py-2 outline-none resize-none"
                style={{ borderColor: recordError ? "#DC2626" : "var(--border)", fontSize: "13px", background: "#F8FAFC" }} />
              {recordError && <p style={{ fontSize: "11.5px", color: "#DC2626", marginTop: "3px" }}>{recordError}</p>}
            </div>

            <div className="grid grid-cols-2 gap-4">
              <div>
                <label style={{ fontSize: "12.5px", fontWeight: 500, color: "#374151", display: "block", marginBottom: "5px" }}>
                  Kênh thu thập <span style={{ color: "#DC2626" }}>*</span>
                </label>
                <select value={recordForm.source}
                  onChange={(e) => setRecordForm(f => ({ ...f, source: e.target.value as FeedbackSource }))}
                  className="w-full rounded-md border px-3 py-2 outline-none"
                  style={{ borderColor: "var(--border)", fontSize: "13px", background: "#F8FAFC" }}>
                  {FEEDBACK_SOURCES.map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
              </div>
              <div>
                <label style={{ fontSize: "12.5px", fontWeight: 500, color: "#374151", display: "block", marginBottom: "5px" }}>Nhóm người dùng</label>
                <select value={recordForm.userSegment}
                  onChange={(e) => setRecordForm(f => ({ ...f, userSegment: e.target.value }))}
                  className="w-full rounded-md border px-3 py-2 outline-none"
                  style={{ borderColor: "var(--border)", fontSize: "13px", background: "#F8FAFC" }}>
                  <option value="">Select segment...</option>
                  <option>Applicant</option>
                  <option>Student</option>
                  <option>Parent</option>
                  <option>Staff</option>
                  <option>Other</option>
                </select>
              </div>
            </div>

            <SourceDocumentPicker key={project.id} projectId={project.id} value={recordForm.sourceDocumentId} onChange={id => setRecordForm(form => ({ ...form, sourceDocumentId: id }))} onUploadStateChange={setRecordUploadState} />
            <div>
              <div>
                <label style={{ fontSize: "12.5px", fontWeight: 500, color: "#374151", display: "block", marginBottom: "5px" }}>Ngày thu thập</label>
                <input type="text" value={recordForm.collectedDate}
                  onChange={(e) => setRecordForm(f => ({ ...f, collectedDate: e.target.value }))}
                  className="w-full rounded-md border px-3 py-2 outline-none"
                  style={{ borderColor: "var(--border)", fontSize: "13px", background: "#F8FAFC" }} />
              </div>
            </div>

            <FeedbackSourceMetadataEditor showReference={false} value={recordForm.metadata} onChange={metadata => setRecordForm(form => ({ ...form, metadata }))} />

            <div>
              <label style={{ fontSize: "12.5px", fontWeight: 500, color: "#374151", display: "block", marginBottom: "5px" }}>Ngữ cảnh / màn hình</label>
              <input type="text" value={recordForm.context}
                onChange={(e) => setRecordForm(f => ({ ...f, context: e.target.value }))}
                placeholder="e.g. Admissions page"
                className="w-full rounded-md border px-3 py-2 outline-none"
                style={{ borderColor: "var(--border)", fontSize: "13px", background: "#F8FAFC" }} />
            </div>

            <div>
              <label style={{ fontSize: "12.5px", fontWeight: 500, color: "#374151", display: "block", marginBottom: "5px" }}>Additional Notes</label>
              <input type="text" value={recordForm.notes}
                onChange={(e) => setRecordForm(f => ({ ...f, notes: e.target.value }))}
                placeholder="Optional"
                className="w-full rounded-md border px-3 py-2 outline-none"
                style={{ borderColor: "var(--border)", fontSize: "13px", background: "#F8FAFC" }} />
            </div>
          </div>
          {recordSubmitError && (
            <div className="mx-5 mb-4 rounded-md px-3 py-2" style={{ background: "#FEF2F2", color: "#B91C1C", fontSize: "12px" }}>
              {recordSubmitError}
            </div>
          )}
          <div className="flex justify-end gap-2 px-5 py-4 border-t" style={{ borderColor: "var(--border)" }}>
            <button onClick={closeRecord} className={feedbackAction}
              style={{ borderColor: "var(--border)", fontSize: "13px", color: "#374151" }}>Hủy</button>
            <button onClick={handleRecord}
              disabled={recording || recordUploadState !== "idle"}
              className={feedbackPrimary}
              style={{ background: "var(--primary)", fontSize: "13px", fontWeight: 500, border: "1.5px solid #60A5FA" }}>
              {recording ? <Loader size={14} className="animate-spin" /> : <Plus size={14} />}
              {recording ? "Đang ghi nhận…" : "Ghi nhận phản hồi"}
            </button>
          </div>
        </Modal>
      )}

      {showImport && <FeedbackImportPreview onCancel={id => cancelSourcePreview(project.id, id)} key={project.id} onPreview={onPreviewImport} onConfirm={onConfirmImport}
        onClose={closeImport} onImported={(result) => { setRefreshKey((value) => value + 1); toast.success(tr.feedback.importedSuccess(result.imported_count)); }}
        onOpenBatch={(id) => { closeImport(); openBatch(id); }} />}

      {/* Analyze Modal */}
      {showAnalyze && (
        <AnalyzeModal
          feedback={analysisPool}
          selectedIds={analysisSelection}
          onSelectedIdsChange={setAnalysisSelection}
          onClose={() => { setLocalShowAnalyze(false); onCloseAnalyzeModal?.(); }}
          onRun={onAnalyzeFeedback}
          onOpenNeed={onOpenNeed}
          onOpenMatchingReview={onOpenMatchingReview}
          onViewNeeds={() => { setLocalShowAnalyze(false); onCloseAnalyzeModal?.(); onNavigate?.("user-needs"); }}
        />
      )}

      {/* Public Link Modal */}
      {showPublicLinkVisible && (
        <PublicLinkPanel
          project={project}
          onClose={closePublicLinkVisible}
          canManage={project.currentUserRole === "OWNER"}
        />
      )}

      {/* Archive Confirm */}
      {archiveTarget && (
        <ConfirmDialog
          title={tr.feedback.archiveTitle}
          message={`${tr.feedback.archiveMsg} "${archiveTarget.text.slice(0, 80)}..."`}
          confirmLabel={tr.feedback.archive}
          confirmDanger
          onConfirm={async () => {
            if (archiving) return;
            setArchiving(true);
            try {
              await onArchiveFeedback(archiveTarget.id);
              setArchiveTarget(null);
              if (selected?.id === archiveTarget.id) setSelected(null);
              toast.success(tr.feedback.archive);
            } catch (error) {
              toast.error(getErrorMessage(error, tr.feedback.archive));
            } finally {
              setArchiving(false);
            }
          }}
          onCancel={() => setArchiveTarget(null)}
        />
      )}
      {deleteTarget && (
        <ConfirmDialog
          title={tr.feedback.deleteTitle}
          message={tr.feedback.deleteMessage}
          confirmLabel={tr.common.delete}
          confirmDanger
          onConfirm={async () => {
            try {
              await onDeleteFeedback(deleteTarget.id);
              setDeleteTarget(null);
              if (selected?.id === deleteTarget.id) setSelected(null);
              toast.success(tr.feedback.deleted);
            } catch (error) {
              toast.error(getErrorMessage(error, tr.feedback.deleteError));
            }
          }}
          onCancel={() => setDeleteTarget(null)}
        />
      )}
    </div>
  );
}
