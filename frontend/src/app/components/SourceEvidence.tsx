import { useEffect, useRef, useState } from "react";
import { getErrorMessage } from "../../services/api";
import { sourceCitations, sourceOriginal, sourcePage, type SourceCitation } from "../../services/sourceDocuments";
import { Modal } from "./Modal";

export function SourcePageViewer({ projectId, citation, onClose }: {
  projectId: string; citation: SourceCitation; onClose: () => void;
}) {
  const [image, setImage] = useState<string>(), [error, setError] = useState<string>();
  const [zoom, setZoom] = useState(100), [rotation, setRotation] = useState(0);
  const [downloading, setDownloading] = useState(false);
  const [aspect, setAspect] = useState<number>();
  const pdf = citation.mime_type === "application/pdf";
  useEffect(() => {
    if (!pdf) return;
    const controller = new AbortController(); let url: string | undefined;
    setImage(undefined); setError(undefined);
    void sourcePage(projectId, citation, controller.signal).then(blob => {
      if (controller.signal.aborted) return;
      url = URL.createObjectURL(blob); setImage(url);
    }).catch(err => { if (!controller.signal.aborted) setError(getErrorMessage(err, "Không thể mở trang nguồn.")); });
    return () => { controller.abort(); if (url) URL.revokeObjectURL(url); };
  }, [projectId, citation.document_id, citation.page, pdf]);
  const download = async () => {
    if (downloading) return; setDownloading(true);
    try {
      const blob = await sourceOriginal(projectId, citation.document_id);
      const url = URL.createObjectURL(blob), link = document.createElement("a");
      link.href = url; link.download = citation.filename; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) { setError(getErrorMessage(err, "Không tải được file gốc.")); }
    finally { setDownloading(false); }
  };
  const w = citation.geometry.width ?? 612, h = citation.geometry.height ?? 792;
  const width = 650 * zoom / 100, height = width * (aspect ?? h / w);
  const turned = rotation % 180 !== 0;
  return <Modal title="Bằng chứng nguồn" subtitle={citation.filename} onClose={onClose} width="1100px" bodyClassName="min-h-0 overflow-auto">
    <div className="space-y-3 p-4">
      <div className="flex flex-wrap items-center gap-3">
        {pdf && <><span>Trang {citation.page ?? 1}</span><label>Thu phóng <select aria-label="Thu phóng tài liệu" value={zoom} onChange={e => setZoom(Number(e.target.value))}>{[50, 75, 100, 125, 150, 200].map(n => <option key={n} value={n}>{n}%</option>)}</select></label>
        <button className="rounded border px-3 py-2" onClick={() => setRotation(r => (r + 90) % 360)}>Xoay 90°</button></>}
        <button className="rounded border px-3 py-2" disabled={downloading} onClick={() => void download()}>Tải file gốc</button>
      </div>
      <p className="text-xs text-slate-600">{citation.quote ? "Đây là tài liệu gốc. Feedback được BA chỉnh sửa có thể khác đoạn trích này." : "Đây là file gốc được đính kèm để BA đối chiếu; chưa xác minh đoạn văn bản cụ thể liên quan."}</p>
      {!citation.geometry.trusted && <p role="status" className="rounded bg-amber-50 p-2 text-sm">Chưa thể highlight chính xác. {pdf ? citation.page ? "Đang mở trang nguồn để đối chiếu." : "Chưa xác định trang trích dẫn; đang mở trang 1 để xem tài liệu." : "Tải file gốc để đối chiếu."}</p>}
      {citation.quote && <details open><summary>Đoạn trích nguyên bản</summary><blockquote className="whitespace-pre-wrap border-l-4 pl-3 text-sm">{citation.quote}</blockquote></details>}
      {error && <p role="alert" className="text-red-700">{error}</p>}
      {pdf && !image && !error && <p role="status">Đang tải trang tài liệu…</p>}
      {image && <div className="overflow-auto rounded border bg-slate-100 p-3">
        <div style={{ width: turned ? height : width, height: turned ? width : height, position: "relative" }}>
          <div data-source-page style={{ width, height, position: "absolute", left: "50%", top: "50%", transform: `translate(-50%, -50%) rotate(${rotation}deg)`, transformOrigin: "center" }}>
            <img src={image} alt={`Tài liệu gốc, trang ${citation.page ?? 1}`} className="block h-full w-full" onLoad={event => {
              const image = event.currentTarget;
              if (!citation.geometry.trusted && image.naturalWidth) setAspect(image.naturalHeight / image.naturalWidth);
            }} />
            {citation.geometry.trusted && citation.geometry.rects.map(([x0,y0,x1,y1], i) => <span key={i} data-source-highlight aria-label="Vùng bằng chứng" style={{ position: "absolute", pointerEvents: "none", left: `${x0*100}%`, top: `${y0*100}%`, width: `${(x1-x0)*100}%`, height: `${(y1-y0)*100}%`, background: "rgba(250,204,21,.35)", outline: "1px solid #ca8a04" }} />)}
          </div>
        </div>
      </div>}
      <p className="break-all text-[10px] text-slate-500">SHA-256: {citation.sha256}</p>
    </div>
  </Modal>;
}

export function SourceEvidence({ projectId, subject }: { projectId: string; subject: Record<string, string> }) {
  const [open, setOpen] = useState(false), [rows, setRows] = useState<SourceCitation[]>();
  const [error, setError] = useState<string>(), [selected, setSelected] = useState<SourceCitation>();
  const serial = JSON.stringify(subject), generation = useRef(0);
  useEffect(() => { generation.current++; setOpen(false); setRows(undefined); setSelected(undefined); return () => { generation.current++; }; }, [projectId, serial]);
  const load = async () => {
    setOpen(true); setRows(undefined); setError(undefined); const current = ++generation.current;
    try { const result = await sourceCitations(projectId, subject); if (current === generation.current) setRows(result); }
    catch (err) { if (current === generation.current) setError(getErrorMessage(err, "Không thể tải nguồn.")); }
  };
  return <div className="my-2 text-sm" data-source-evidence>
    <button type="button" className="rounded border border-blue-200 px-3 py-2 font-medium text-blue-800" onClick={() => void load()}>Xem bằng chứng nguồn</button>
    {open && <div className="mt-2 space-y-2 rounded border p-3">
      {error ? <p role="alert">{error} <button onClick={() => void load()}>Thử lại</button></p> : !rows ? <p role="status">Đang tải nguồn…</p> : !rows.length ? <p>Chưa có tài liệu kiểm chứng. Dữ liệu legacy hoặc mã tham chiếu nhập tay không chứng minh file gốc đã được lưu.</p> : rows.map((row, i) => <div key={`${row.document_id}-${row.anchor_id ?? i}`}><button className="text-blue-800 underline" onClick={() => setSelected(row)}>{row.filename}{row.page ? ` · Trang ${row.page}` : ""}</button><p className="text-xs text-slate-500">{row.geometry.trusted ? "Có vị trí đoạn trích đã xác minh" : "Có file nguồn; chưa xác minh được vùng highlight"}</p></div>)}
    </div>}
    {selected && <SourcePageViewer projectId={projectId} citation={selected} onClose={() => setSelected(undefined)} />}
  </div>;
}
