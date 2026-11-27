import { useState } from "react";
import { Modal } from "./Modal";
import { getErrorMessage } from "../../services/api";

export function FindingDismissDialog({ description, onConfirm, onClose }: {
  description: string; onConfirm: (reason: string) => Promise<void>; onClose: () => void;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const submit = async () => {
    if (busy) return;
    if (!reason.trim()) { setError("Cần nhập lý do bỏ qua cảnh báo."); return; }
    setBusy(true); setError("");
    try { await onConfirm(reason.trim()); onClose(); }
    catch (err) { setError(getErrorMessage(err, "Không thể bỏ qua cảnh báo. Bản nháp được giữ lại.")); }
    finally { setBusy(false); }
  };
  return <Modal title="Bỏ qua Consistency Finding" onClose={() => { if (!busy) onClose(); }}>
    <div className="space-y-3 p-5">
      <p className="text-sm">{description}</p>
      <p className="text-xs text-slate-600">Quyết định này chỉ áp dụng cho cảnh báo hiện tại. Lần kiểm tra mới vẫn cần được xem xét.</p>
      <label className="block text-sm">Lý do (bắt buộc)
        <textarea autoFocus required aria-label="Lý do dismiss" maxLength={2000} rows={4} value={reason} onChange={event => setReason(event.target.value)} disabled={busy} className="mt-1 w-full rounded border p-2" />
      </label>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      <div className="flex justify-end gap-2">
        <button disabled={busy} onClick={onClose} className="rounded border px-4 py-2">Hủy</button>
        <button disabled={busy || !reason.trim()} onClick={() => void submit()} className="rounded bg-blue-900 px-4 py-2 text-white disabled:opacity-50">{busy ? "Đang lưu…" : "Xác nhận bỏ qua"}</button>
      </div>
    </div>
  </Modal>;
}
