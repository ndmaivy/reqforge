import { useEffect, useRef, useState } from "react";
import { apiRequest, ApiError } from "../../services/api";
import { useLanguage } from "../i18n/LanguageContext";
import { feedbackPrimary } from "./feedbackActions";

export function HybridContradictionControls({ projectId, external, onCompleted }: {
  projectId: string; external: boolean; onCompleted: () => void;
}) {
  const { lang } = useLanguage();
  const vi = lang === "VI";
  const [consent, setConsent] = useState(false), [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [summary, setSummary] = useState<{ uncertain: number; errors: number }>();
  const key = useRef<string>();
  const scope = useRef(projectId);
  scope.current = projectId;
  const storageKey = `reqforge.contradiction.pending.${projectId}`;
  useEffect(() => {
    scope.current = projectId;
    try { key.current = sessionStorage.getItem(storageKey) ?? undefined; } catch { key.current = undefined; }
    setConsent(false); setMessage(""); setSummary(undefined); setBusy(false);
    return () => { scope.current = ""; };
  }, [projectId, storageKey]);
  const detect = async () => {
    if (busy) return;
    const requestedProject = projectId;
    key.current ??= crypto.randomUUID();
    try { sessionStorage.setItem(storageKey, key.current); } catch { /* In-memory retries still reuse the key. */ }
    setBusy(true); setMessage(""); setSummary(undefined);
    try {
      const result = await apiRequest<{ data: { status: string; results: { judgment?: { relation: string }; error_code?: string }[] } }>(
        `/api/v1/projects/${projectId}/feedback/contradiction-detections`, {
          method: "POST", body: JSON.stringify({ idempotency_key: key.current, allow_external_processing: consent }),
        },
      );
      if (scope.current !== requestedProject) return;
      if (result.data.status === "RUNNING") {
        setMessage(vi ? "Lượt phát hiện đang chạy. Thử lại để đọc cùng lượt, không tạo lượt mới." : "Detection is running. Retry to read the same run.");
      } else {
        key.current = undefined;
        try { sessionStorage.removeItem(storageKey); } catch { /* Storage can be unavailable. */ }
        setSummary({ uncertain: result.data.results.filter(r => r.judgment?.relation === "UNCERTAIN").length,
          errors: result.data.results.filter(r => r.error_code).length });
        setMessage(result.data.status === "FAILED" ? (vi ? "Lượt phát hiện bị gián đoạn; có thể chạy lượt mới." : "Detection was interrupted; a new run is available.")
          : (vi ? "Đã đọc kết quả phát hiện. Đây là đề xuất cần BA xem xét." : "Detection results loaded. Suggestions require BA review."));
        onCompleted();
      }
    } catch (error) {
      if (scope.current === requestedProject) setMessage(error instanceof ApiError && error.status === 409 ? error.message
        : (vi ? "Chưa xác nhận được kết quả. Thử lại cùng lượt; hệ thống không tự gửi lại." : "Result unavailable. Retry the same run; no automatic resubmission."));
    } finally { if (scope.current === requestedProject) setBusy(false); }
  };
  return <section className="space-y-2 rounded border border-blue-200 bg-blue-50 p-3" aria-label={vi ? "Phát hiện bằng AI" : "AI detection"}>
    <p className="text-sm">{vi ? "AI chỉ chạy khi bạn yêu cầu. Kết quả không tự loại Feedback hoặc quyết định thay BA." : "AI runs only on request. Results never exclude feedback or decide for BA."}</p>
    {external && <label className="flex gap-2 text-sm"><input type="checkbox" checked={consent} disabled={busy} onChange={e => setConsent(e.target.checked)} />
      {vi ? "Tôi đồng ý gửi nội dung, ngữ cảnh và nhóm người dùng của các Feedback ứng viên đến nhà cung cấp AI đã cấu hình; có thể phát sinh phí." : "I consent to sending candidate feedback content, context and user segments to the configured AI provider; charges may apply."}</label>}
    <button className={feedbackPrimary} disabled={busy || (external && !consent)} onClick={() => void detect()}>{busy ? (vi ? "Đang phát hiện…" : "Detecting…") : (vi ? "Phát hiện thêm bằng AI" : "Detect more with AI")}</button>
    {message && <p role="status" className="text-sm">{message}</p>}
    {summary && <p className="text-sm">UNCERTAIN: {summary.uncertain} · {vi ? "Lỗi/chưa đánh giá" : "Errors/not evaluated"}: {summary.errors}</p>}
  </section>;
}
