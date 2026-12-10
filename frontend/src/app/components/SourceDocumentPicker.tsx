import { useEffect, useRef, useState } from "react";
import { getErrorMessage } from "../../services/api";
import { listSourceDocuments, uploadSourceDocument, type SourceDocument } from "../../services/sourceDocuments";

export function SourceDocumentPicker({ projectId, value, onChange }: {
  projectId: string; value: string; onChange: (id: string) => void;
}) {
  const [rows, setRows] = useState<SourceDocument[]>([]), [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>(), [page, setPage] = useState(1), [total, setTotal] = useState(0);
  const serial = useRef(0);
  useEffect(() => {
    const current = ++serial.current; setBusy(true); setError(undefined);
    void listSourceDocuments(projectId, page).then(result => {
      if (current === serial.current) { setRows(result.data); setTotal(result.meta.total); }
    }).catch(err => { if (current === serial.current) setError(getErrorMessage(err, "Không tải được tài liệu.")); })
      .finally(() => { if (current === serial.current) setBusy(false); });
    return () => { serial.current++; };
  }, [projectId, page]);
  const upload = async (file?: File) => {
    if (!file || busy) return; setBusy(true); setError(undefined);
    const current = serial.current;
    try {
      const doc = await uploadSourceDocument(projectId, file);
      if (current === serial.current) { setRows(old => [doc, ...old.filter(x => x.id !== doc.id)]); onChange(doc.id); }
    } catch (err) { if (current === serial.current) setError(getErrorMessage(err, "Không upload được tài liệu.")); }
    finally { if (current === serial.current) setBusy(false); }
  };
  return <fieldset disabled={busy} className="space-y-2 text-sm" data-source-document-picker>
    <legend className="font-medium">Tài liệu bằng chứng đã upload</legend>
    <label className="block">Chọn tài liệu thuộc Project<select aria-label="Tài liệu bằng chứng" value={value} onChange={e => onChange(e.target.value)} className="mt-1 block w-full rounded border p-2"><option value="">Chưa gắn tài liệu</option>{value && !rows.some(r => r.id === value) && <option value={value}>Tài liệu đã chọn · {value}</option>}{rows.map(row => <option key={row.id} value={row.id}>{row.filename} · {row.status === "STAGED" ? "Chờ lưu Requirement" : "Đã lưu"}</option>)}</select></label>
    <label className="block">Hoặc upload PDF<input aria-label="Upload PDF bằng chứng" type="file" accept=".pdf,application/pdf" onChange={e => void upload(e.target.files?.[0])} /></label>
    <p className="text-xs text-slate-500">Mã nhập tay không thay thế file kiểm chứng. File chờ chưa được sử dụng sẽ hết hạn; hãy lưu Requirement trước thời hạn Preview.</p>
    {rows.find(row => row.id === value)?.expires_at && <p className="text-xs text-amber-800">File tạm hết hạn lúc {new Date(rows.find(row => row.id === value)!.expires_at!).toLocaleString("vi-VN")}. Bỏ form không lưu Requirement sẽ để file hết hạn, không tạo bằng chứng.</p>}
    {busy && <p role="status">Đang tải tài liệu…</p>}{error && <p role="alert" className="text-red-700">{error}</p>}
    {total > 20 && <div className="flex gap-3"><button type="button" disabled={page === 1} onClick={() => setPage(p => p-1)}>Trước</button><span>Trang {page}</span><button type="button" disabled={page*20 >= total} onClick={() => setPage(p => p+1)}>Sau</button></div>}
  </fieldset>;
}
