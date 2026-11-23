import { useEffect, useRef, useState } from "react";
import { getFeedbackImportBatch, listFeedbackImportBatches } from "../../services/feedback";
import type { FeedbackImportBatchDto } from "../../types/feedback";
import { useLanguage } from "../i18n/LanguageContext";

export function ImportBatchFilter({ projectId, value, onChange, refreshKey = 0 }: {
  projectId: string; value: string; onChange: (value: string) => void; refreshKey?: number;
}) {
  const { tr, lang } = useLanguage();
  const [rows, setRows] = useState<FeedbackImportBatchDto[]>([]);
  const [chosen, setChosen] = useState<FeedbackImportBatchDto | null>(null);
  const [page, setPage] = useState(0);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  const ticket = useRef(0);
  const load = async (next: number) => {
    const generation = ++ticket.current;
    setLoading(true); setError(false);
    try {
      const result = await listFeedbackImportBatches(projectId, next);
      if (generation !== ticket.current) return;
      setRows((current) => next === 1 ? result.data : [...new Map([...current, ...result.data].map((row) => [row.id, row])).values()]);
      setPage(next); setTotal(result.meta.total);
    } catch { if (generation === ticket.current) setError(true); }
    finally { if (generation === ticket.current) setLoading(false); }
  };
  useEffect(() => { setRows([]); void load(1); return () => { ticket.current++; }; }, [projectId, refreshKey]);
  useEffect(() => {
    let current = true;
    setChosen(null);
    if (value && !rows.some((row) => row.id === value)) void getFeedbackImportBatch(projectId, value).then((row) => { if (current) setChosen(row); }).catch(() => {});
    return () => { current = false; };
  }, [projectId, value, rows]);
  const options = chosen && chosen.project_id === projectId && chosen.id === value && !rows.some((row) => row.id === value) ? [chosen, ...rows] : rows;
  return <div className="space-y-1 min-w-0">
    <label className="block text-xs text-slate-600">{tr.feedbackFilters.batch}
      <select aria-label={tr.feedbackFilters.batch} title={options.find((row) => row.id === value)?.filename} className="mt-1 block min-w-0 w-full max-w-full truncate rounded-lg border bg-white p-2 text-sm" value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">{tr.feedbackFilters.allBatches}</option>
        {value && !options.some((row) => row.id === value) && <option value={value}>{value}</option>}
        {options.map((row) => <option key={row.id} value={row.id}>{row.filename} · {new Date(row.created_at).toLocaleString(lang === "VI" ? "vi-VN" : "en-US")} · {row.id.slice(-8)}{row.status === "UNDONE" ? ` · ${tr.imports.undone}` : ""}</option>)}
      </select>
    </label>
    {loading && <span className="text-xs text-slate-500">{tr.common.loading}</span>}
    {error && <button className="text-xs text-red-700 underline" onClick={() => void load(page || 1)}>{tr.feedbackFilters.batchError}</button>}
    {!loading && !error && !rows.length && <p className="text-xs text-slate-500">{tr.feedbackFilters.batchEmpty}</p>}
    {page * 20 < total && <button className="text-xs text-blue-800 underline disabled:opacity-40" disabled={loading} onClick={() => void load(page + 1)}>{tr.feedbackFilters.moreBatches}</button>}
  </div>;
}
