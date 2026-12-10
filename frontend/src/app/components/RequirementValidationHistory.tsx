import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { getAnalysisRun, listAnalysisRuns } from "../../services/analysis";
import { ApiError } from "../../services/api";
import type { AnalysisRunDto } from "../../types/analysis";
import { belongsToRequirement, text, validValidationId, validationSnapshot } from "../../utils/validationHistory";
import { ValidationIssueGuidance } from "./ValidationIssueGuidance";

function failureMessage(error: unknown) {
  return error instanceof ApiError && error.status === 403 ? "Bạn không có quyền xem lịch sử Validation của Project này."
    : error instanceof ApiError && error.status === 404 ? "Không tìm thấy lần Validation hoặc Requirement trong Project này."
    : "Không tải được lịch sử Validation. Hãy thử lại.";
}
function Snapshot({ run }: { run: AnalysisRunDto }) {
  const snapshot = validationSnapshot(run);
  return <article className="min-w-0 space-y-3 rounded border p-3" data-validation-run-snapshot={run.id}>
    <p className="break-all text-xs text-slate-500">AnalysisRun: {run.id}</p>
    <p className="text-xs">Ghi nhận: {new Date(run.completed_at ?? run.created_at).toLocaleString("vi-VN")} · {run.status} · {run.model || "Model chưa được lưu"}</p>
    <p className="text-sm font-semibold">{snapshot.versionNumber !== null ? `Requirement V${snapshot.versionNumber} tại thời điểm chạy` : "Chưa có liên kết phiên bản trong snapshot lịch sử"}</p>
    {snapshot.requirement ? <details open><summary>Nội dung Requirement đã được kiểm tra</summary><p className="mt-2 font-medium">{text(snapshot.requirement.title) || "Chưa lưu tiêu đề"}</p><p className="mt-1 whitespace-pre-wrap break-words text-sm">{text(snapshot.requirement.description) || "Chưa lưu nội dung"}</p></details> : <p className="text-sm text-amber-800">Không có snapshot nội dung Requirement; không thay bằng nội dung hiện tại.</p>}
    {run.status !== "COMPLETED" ? <p className="text-sm text-amber-800">{run.status === "FAILED" ? `Lần Validation thất bại: ${run.error_code || "chưa có kết quả hoàn tất"}.` : "Lần Validation này chưa hoàn tất."}</p> : <>
      {(snapshot.intent || snapshot.evidence || snapshot.priority) && <dl className="space-y-1 text-xs"><div><dt>Bảo toàn ý định</dt><dd>{snapshot.intent ?? "Chưa ghi nhận"}</dd></div><div><dt>Mức hỗ trợ của bằng chứng</dt><dd>{snapshot.evidence ?? "Chưa ghi nhận"}</dd></div><div><dt>Ưu tiên xem xét do AI đề xuất</dt><dd>{snapshot.priority ?? "Chưa ghi nhận"}</dd></div></dl>}
      {snapshot.issues === null ? <p className="text-sm text-amber-800">Không có snapshot Issue cho lần chạy này. Không sử dụng danh sách Issue hiện tại để thay thế.</p> : !snapshot.issues.length ? <p className="text-sm text-emerald-800">Kết quả đã lưu của lần chạy này không ghi nhận Issue.</p> : snapshot.issues.map((issue, i) => <section key={i} className="space-y-2 rounded border p-3"><p className="text-xs font-semibold">Vấn đề #{i+1} · Mức độ: {issue.severity ?? "Chưa ghi nhận"}</p><ValidationIssueGuidance issue={issue} historical /></section>)}
    </>}
    <p className="text-xs text-slate-500">Đây là kết quả AI tại thời điểm chạy, không phải trạng thái xử lý BA hiện tại. Lịch sử Validation khác lịch sử chỉnh sửa, Review History và Project Baseline.</p>
  </article>;
}
export function RequirementValidationHistory({ projectId, requirementId, latestRunId, outdated, refreshToken }: {
  projectId: string; requirementId: string; latestRunId: string | null; outdated: boolean; refreshToken: string;
}) {
  const [params, setParams] = useSearchParams();
  const rawId = params.get("validation_run"), selectedId = validValidationId(rawId) ? rawId : rawId ? null : latestRunId;
  const [page, setPage] = useState(1), [total, setTotal] = useState(0), [attempt, setAttempt] = useState(0);
  const [rows, setRows] = useState<AnalysisRunDto[]>(), [listError, setListError] = useState<string>();
  const [selected, setSelected] = useState<AnalysisRunDto>(), [detailError, setDetailError] = useState<string>();
  const [pinned, setPinned] = useState<AnalysisRunDto>();
  useEffect(() => { setPage(1); setPinned(undefined); }, [projectId, requirementId]);
  useEffect(() => {
    let active = true; setRows(undefined); setListError(undefined);
    void listAnalysisRuns(projectId, { analysisType: "REQUIREMENT_VALIDATION", requirementId }, page, 10)
      .then(result => { if (active) { setRows(result.data); setTotal(result.meta.total); } })
      .catch(err => { if (active) setListError(failureMessage(err)); });
    return () => { active = false; };
  }, [projectId, requirementId, refreshToken, page, attempt]);
  useEffect(() => {
    let active = true; setSelected(undefined); setDetailError(undefined);
    if (rawId && !validValidationId(rawId)) { setDetailError("Mã AnalysisRun trong URL không hợp lệ."); return; }
    if (!selectedId) return;
    void getAnalysisRun(projectId, selectedId).then(run => {
      if (!active) return;
      if (!belongsToRequirement(run, projectId, requirementId)) { setDetailError("AnalysisRun không thuộc Requirement và Project đang xem; không hiển thị snapshot khác đối tượng."); return; }
      setSelected(run);
    }).catch(err => { if (active) setDetailError(failureMessage(err)); });
    return () => { active = false; };
  }, [projectId, requirementId, selectedId, rawId, refreshToken, attempt]);
  const select = (id: string) => { const next = new URLSearchParams(params); next.set("validation_run", id); next.delete("validation_issue"); setParams(next); };
  return <section id="validation-history" className="mt-5 space-y-3 rounded-lg border bg-white p-4" data-validation-history>
    <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">Lịch sử Validation</h3><button className="rounded border px-3 py-2 text-xs" onClick={() => setAttempt(a => a+1)}>Làm mới lịch sử Validation</button></div>
    <p className="text-xs text-slate-600">Đọc snapshot từng AnalysisRun. Kết quả lịch sử không được coi là CURRENT chỉ vì đang mở trên màn hình.</p>
    {listError ? <p role="alert">{listError}</p> : !rows ? <p role="status">Đang tải lịch sử Validation…</p> : !rows.length ? <p>Chưa có lần Validation nào trong trang lịch sử này.</p> : <ol className="space-y-2">{rows.map(run => <li key={run.id} className="rounded border p-2 text-xs"><button className="text-left text-blue-800 underline" onClick={() => select(run.id)}>Xem Validation · {new Date(run.created_at).toLocaleString("vi-VN")} · {run.id}</button><p>{run.status} · {run.id === latestRunId && run.status === "COMPLETED" ? outdated ? "Kết quả mới nhất — OUTDATED / chưa xác minh cho nội dung hiện tại" : "Kết quả hiện tại — CURRENT" : "Lịch sử"}</p></li>)}</ol>}
    <div className="flex items-center gap-3 text-xs"><button disabled={page===1 || !rows} onClick={() => setPage(p => p-1)}>Trang trước</button><span>Trang {page} · {total} lần chạy</span><button disabled={page*10>=total || !rows} onClick={() => setPage(p => p+1)}>Trang sau</button></div>
    {detailError && <p role="alert" className="text-red-800">{detailError}</p>}
    {selectedId && !selected && !detailError && !listError && <p role="status">Đang tải snapshot Validation…</p>}
    {selected && !listError && <>
      <div className="flex flex-wrap gap-2"><button className="rounded border px-3 py-2 text-xs" onClick={() => setPinned(selected)}>Giữ lần này để đối chiếu</button>{pinned && <button className="rounded border px-3 py-2 text-xs" onClick={() => setPinned(undefined)}>Bỏ đối chiếu</button>}</div>
      <div className={pinned ? "grid gap-4 lg:grid-cols-2" : ""}>{pinned && <div><h4 className="mb-2 text-sm font-semibold">Lần đối chiếu</h4><Snapshot run={pinned} /></div>}<div><h4 className="mb-2 text-sm font-semibold">Đang xem {selected.id === latestRunId && selected.status === "COMPLETED" && !outdated ? "· CURRENT" : "· snapshot lịch sử"}</h4><Snapshot run={selected} /></div></div>
    </>}
  </section>;
}
