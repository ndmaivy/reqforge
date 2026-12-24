import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../services/api";
import { getSourceDocument, listSourceDocuments, uploadSourceDocument, type SourceDocument } from "../../services/sourceDocuments";
import { SourcePageViewer } from "./SourceEvidence";

export type SourceUploadState = "idle" | "uploading" | "error";

function failure(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 403) return "Bạn không có quyền tải lên hoặc xem tài liệu này.";
    if (error.status === 404) return "Tài liệu không tồn tại, đã hết hạn hoặc không thuộc Project này.";
    if (error.status === 429) return "Trình kiểm tra tài liệu đang bận hoặc quá số file tạm. Hãy thử lại sau.";
    const reason = (error.details as { reason?: string } | null)?.reason;
    const messages: Record<string, string> = {
      INVALID_FILE: "File PDF bị lỗi hoặc sai định dạng. Chưa lưu tài liệu.",
      FILE_SIZE: "File rỗng hoặc vượt giới hạn dung lượng cho phép.",
      PDF_ENCRYPTED: "PDF có mật khẩu chưa được hỗ trợ. Hãy dùng bản PDF không có mật khẩu.",
      PAGE_LIMIT: "PDF không có trang hoặc vượt số trang cho phép.",
      ACTIVE_CONTENT: "PDF chứa nội dung hoạt động hoặc file nhúng chưa được hỗ trợ.",
      ATTACHMENT_LIMIT: "Kiểm tra an toàn PDF vượt giới hạn xử lý; không đồng nghĩa file quá lớn. Chưa lưu tài liệu.",
      ATTACHMENT_UNAVAILABLE: "Bộ kiểm tra PDF chưa sẵn sàng. Chưa lưu tài liệu; hãy thử lại hoặc báo quản trị.",
    };
    if (reason && messages[reason]) return messages[reason];
  }
  return "Không tải được tài liệu. Hãy thử lại; nội dung biểu mẫu vẫn được giữ.";
}

export function SourceDocumentPicker({ projectId, value, onChange, readOnly = false, onUploadStateChange }: {
  projectId: string; value: string; onChange: (id: string) => void; readOnly?: boolean;
  onUploadStateChange?: (state: SourceUploadState) => void;
}) {
  const [rows, setRows] = useState<SourceDocument[]>([]), [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>(), [page, setPage] = useState(1), [total, setTotal] = useState(0);
  const [selected, setSelected] = useState<SourceDocument>(), [view, setView] = useState(false);
  const serial = useRef(0), activeProject = useRef(projectId);
  useEffect(() => {
    if (activeProject.current !== projectId) { activeProject.current = projectId; setPage(1); }
    const current = ++serial.current; setRows([]); setError(undefined); setView(false);
    if (readOnly) { setBusy(false); return () => { serial.current++; }; }
    setBusy(true);
    void listSourceDocuments(projectId, page).then(result => {
      if (current === serial.current) { setRows(result.data); setTotal(result.meta.total); }
    }).catch(err => { if (current === serial.current) setError(failure(err)); })
      .finally(() => { if (current === serial.current) setBusy(false); });
    return () => { serial.current++; };
  }, [projectId, page, readOnly]);
  useEffect(() => {
    let active = true; setSelected(undefined); setView(false);
    if (!value) return;
    const existing = rows.find(row => row.id === value);
    if (existing) { setSelected(existing); return; }
    void getSourceDocument(projectId, value).then(doc => { if (active) setSelected(doc); })
      .catch(err => { if (active) setError(failure(err)); });
    return () => { active = false; };
  }, [projectId, value, rows]);
  const upload = async (file?: File) => {
    if (!file || busy || readOnly) return;
    setBusy(true); setError(undefined); onUploadStateChange?.("uploading");
    const current = serial.current;
    try {
      const doc = await uploadSourceDocument(projectId, file);
      if (current === serial.current) {
        setRows(old => [doc, ...old.filter(x => x.id !== doc.id)]); onChange(doc.id);
        onUploadStateChange?.("idle");
      }
    } catch (err) {
      if (current === serial.current) { setError(failure(err)); onUploadStateChange?.("error"); }
    } finally { if (current === serial.current) setBusy(false); }
  };
  const clear = () => { setError(undefined); onChange(""); onUploadStateChange?.("idle"); };
  const kind = selected?.mime_type?.includes("wordprocessingml") ? "DOCX" : selected?.mime_type?.includes("spreadsheetml") ? "XLSX" : selected?.mime_type === "text/csv" ? "CSV" : "PDF";
  return <fieldset disabled={busy} className="min-w-0 space-y-2 rounded-lg border border-slate-200 p-3 text-sm" data-source-document-picker>
    <legend className="px-1 font-medium">Tài liệu nguồn <span className="font-normal text-slate-500">(không bắt buộc)</span></legend>
    {!readOnly && <>
      <select aria-label="Chọn tài liệu nguồn" value={value} onChange={e => { setError(undefined); onChange(e.target.value); onUploadStateChange?.("idle"); }} className="block w-full rounded border p-2">
        <option value="">Không đính kèm tài liệu</option>
        {value && !rows.some(r => r.id === value) && <option value={value}>{selected?.filename ?? "Đang đọc tài liệu đã chọn…"}</option>}
        {rows.map(row => <option key={row.id} value={row.id}>{row.filename}</option>)}
      </select>
      <label className="block text-xs font-medium">Hoặc tải lên PDF mới<input aria-label="Tải lên PDF nguồn" type="file" accept=".pdf,application/pdf" className="mt-1 block w-full min-w-0 text-xs" onChange={e => { const file = e.target.files?.[0]; e.target.value = ""; void upload(file); }} /></label>
    </>}
    {selected && <div className="space-y-1 rounded bg-slate-50 p-2" data-selected-source-document>
      <p className="break-all font-medium">{selected.filename}</p>
      <p className="text-xs text-slate-600">{kind} · {selected.byte_size ? `${selected.byte_size.toLocaleString("vi-VN")} byte · ` : ""}{selected.status === "STAGED" ? "Đã tải lên — chờ lưu biểu mẫu" : "Đã lưu trong Project"}</p>
      {selected.expires_at && <p className="text-xs text-amber-800">File tạm hết hạn: {new Date(selected.expires_at).toLocaleString("vi-VN")}.</p>}
      <div className="flex flex-wrap gap-2"><button type="button" onClick={() => setView(true)} className="rounded border px-2 py-1 text-xs">Xem tài liệu</button>{!readOnly && <button type="button" onClick={clear} className="rounded border px-2 py-1 text-xs">Bỏ lựa chọn</button>}</div>
    </div>}
    {busy && <p role="status">Đang tải/kiểm tra tài liệu…</p>}
    {error && <div role="alert" className="space-y-1 text-xs text-red-700"><p>{error}</p>{!readOnly && <button type="button" onClick={clear} className="underline">Bỏ lựa chọn và tiếp tục không có file</button>}</div>}
    <p className="text-xs text-slate-500">{readOnly ? "Liên kết nguồn đã lưu được giữ nguyên để truy vết." : "Không bắt buộc đính kèm; thiếu file được ghi là chưa có tài liệu kiểm chứng. Mã nhập tay không thay thế file. Tài liệu tạm chưa được gắn sẽ hết hạn."} Đính kèm không tự tạo đoạn trích hoặc highlight.</p>
    {!readOnly && total > 20 && <div className="flex gap-3 text-xs"><button type="button" disabled={page === 1} onClick={() => setPage(p => p-1)}>Trước</button><span>Trang {page}</span><button type="button" disabled={page*20 >= total} onClick={() => setPage(p => p+1)}>Sau</button></div>}
    {view && selected && <SourcePageViewer projectId={projectId} citation={{ document_id: selected.id, filename: selected.filename, sha256: selected.sha256, mime_type: selected.mime_type || "application/pdf", page: null, quote: null, binding: "DOCUMENT_LEVEL_REFERENCE", geometry: { trusted: false, rects: [], reason: "DOCUMENT_LEVEL_REFERENCE" } }} onClose={() => setView(false)} />}
  </fieldset>;
}
