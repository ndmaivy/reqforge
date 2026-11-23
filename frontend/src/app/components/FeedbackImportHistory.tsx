import { feedbackAction, feedbackDanger, feedbackDestructive } from "./feedbackActions";
import { FeedbackConfirmation } from "./FeedbackConfirmation";
import { ingestionWindow } from "../../utils/feedbackFilters";
import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../services/api";
import { getFeedbackImportBatch, listFeedbackImportBatches, undoFeedbackImportBatch } from "../../services/feedback";
import type { FeedbackImportBatchDto } from "../../types/feedback";
import { useLanguage } from "../i18n/LanguageContext";
import { FeedbackSection } from "./FeedbackSection";
import { FeedbackImportBatchDetail } from "./FeedbackImportBatchDetail";

interface Props {
  projectId: string;
  canEdit: boolean;
  focusBatchId?: string;
  onClose: () => void;
  onSelectBatch?: (id?: string) => void;
  onUndone: () => void | Promise<void>;
}

export function FeedbackImportHistory({ projectId, canEdit, focusBatchId, onClose, onUndone, onSelectBatch }: Props) {
  const { tr, lang } = useLanguage();
  const t = tr.imports;
  const [items, setItems] = useState<FeedbackImportBatchDto[]>([]);
  const [loadedProject, setLoadedProject] = useState<string | null>(null);
  const [selectedBatchId, setSelectedBatchId] = useState<string | null>(focusBatchId ?? null);
  const selectBatch = (id: string | null) => { setSelectedBatchId(id); onSelectBatch?.(id ?? undefined); };
  useEffect(() => { setSelectedBatchId(focusBatchId ?? null); }, [focusBatchId]);
  const [detailRefresh, setDetailRefresh] = useState(0);
  const [page, setPage] = useState(1);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [filename, setFilename] = useState("");
  const [batchStatus, setBatchStatus] = useState("");
  const scopeKey = JSON.stringify([projectId, page, from, to, filename, batchStatus]);
  const changeFilters = (change: () => void) => { change(); setPage(1); selectBatch(null); };

  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [confirmation, setConfirmation] = useState<FeedbackImportBatchDto | null>(null);
  const [busy, setBusy] = useState(false);
  const [mustReload, setMustReload] = useState(false);
  const submitting = useRef(false);
  const generation = useRef(0);
  const load = async (nextPage: number) => {
    const ticket = ++generation.current;
    setLoading(true);
    try {
      let window;
      try { window = ingestionWindow(from, to); } catch {
        setError(tr.feedbackFilters.invalid); setItems([]); setTotal(0); setLoading(false); return;
      }
      const result = await listFeedbackImportBatches(projectId, nextPage, { ...window,
        filename: filename.trim() || undefined, status: batchStatus ? batchStatus as "ACTIVE" | "UNDONE" : undefined });
      if (ticket !== generation.current) return;
      setItems(result.data); setTotal(result.meta.total); setError(""); setMustReload(false);
      const last = Math.max(1, Math.ceil(result.meta.total / 20));
      if (nextPage > last) { setPage(last); return; }
      setLoadedProject(scopeKey);
    } catch (err) {
      if (ticket !== generation.current) return;
      const unavailable = err instanceof ApiError && [403, 404].includes(err.status ?? 0);
      if (unavailable) {
        setItems([]); setTotal(0); setLoadedProject(null); setSelectedBatchId(null); setConfirmation(null);
      }
      setError(unavailable ? t.unavailable : t.loadError);
    } finally {
      if (ticket === generation.current) setLoading(false);
    }
  };
  useEffect(() => { void load(page); return () => { generation.current++; }; }, [scopeKey]);
  const undo = async () => {
    if (!confirmation || submitting.current || !canEdit || mustReload) return;
    const target = confirmation;
    submitting.current = true; setBusy(true); setError(""); setMessage("");
    try {
      const updated = await undoFeedbackImportBatch(projectId, target.id);
      setItems((current) => current.map((item) => item.id === updated.id ? updated : item));
      setMessage(t.saved); setConfirmation(null);
      setDetailRefresh((value) => value + 1);
      await load(page);
      try { await onUndone(); } catch { setError(t.refreshError); }
    } catch (err) {
      setConfirmation(null);
      const reason = err instanceof ApiError && typeof err.details === "object" && err.details !== null
        ? (err.details as { reason?: string }).reason : undefined;
      const translated = reason && reason in t.reasons ? t.reasons[reason as keyof typeof t.reasons] : undefined;
      setError(translated || (err instanceof ApiError && err.status === 403 ? t.forbidden : t.failure));
      // A lost response may follow a committed undo. Never blindly submit again.
      setMustReload(true);
      try {
        const updated = await getFeedbackImportBatch(projectId, target.id);
        setItems((current) => current.map((item) => item.id === updated.id ? updated : item));
        setMustReload(false);
        setDetailRefresh((value) => value + 1);
        if (updated.status === "UNDONE") { setMessage(t.saved); await onUndone(); }
      } catch { setMessage(t.unknownResult); }
    } finally { submitting.current = false; setBusy(false); }
  };
  const button = feedbackAction;
  return (
    <FeedbackSection title={t.history}>
      <div className="min-w-0 space-y-4" data-import-history>
        <p className="text-sm text-slate-600">{tr.feedbackWorkspace.historyIntro}</p><details className="text-xs text-slate-500"><summary>{tr.feedbackWorkspace.importPolicy}</summary><p className="mt-2">{t.help}</p></details>
        {!selectedBatchId && <div className="grid min-w-0 gap-3 sm:grid-cols-2 xl:grid-cols-4" data-import-history-filters>
          <label className="min-w-0 text-xs">{tr.feedbackFilters.from}<input type="date" aria-label={tr.feedbackFilters.from} value={from} disabled={busy} onChange={(event) => changeFilters(() => setFrom(event.target.value))} className="mt-1 block min-w-0 w-full rounded-lg border p-2 text-sm" /></label>
          <label className="min-w-0 text-xs">{tr.feedbackFilters.to}<input type="date" aria-label={tr.feedbackFilters.to} value={to} disabled={busy} onChange={(event) => changeFilters(() => setTo(event.target.value))} className="mt-1 block min-w-0 w-full rounded-lg border p-2 text-sm" /></label>
          <label className="min-w-0 text-xs">{tr.feedbackFilters.filename}<input aria-label={tr.feedbackFilters.filename} value={filename} maxLength={255} disabled={busy} onChange={(event) => changeFilters(() => setFilename(event.target.value))} className="mt-1 block min-w-0 w-full rounded-lg border p-2 text-sm" /></label>
          <label className="min-w-0 text-xs">{tr.feedback.status}<select aria-label={tr.feedbackFilters.allStatuses} value={batchStatus} disabled={busy} onChange={(event) => changeFilters(() => setBatchStatus(event.target.value))} className="mt-1 block min-w-0 w-full rounded-lg border p-2 text-sm"><option value="">{tr.feedbackFilters.allStatuses}</option><option value="ACTIVE">{t.imported}</option><option value="UNDONE">{t.undone}</option></select></label>
          <p className="text-xs text-slate-500 sm:col-span-2 xl:col-span-4"><span title={tr.feedbackFilters.historyHelp}>{tr.feedbackWorkspace.historyFilterHelp}</span> {tr.feedbackFilters.timezone}: {Intl.DateTimeFormat().resolvedOptions().timeZone}</p>
          <button disabled={busy} onClick={() => changeFilters(() => { setFrom(""); setTo(""); setFilename(""); setBatchStatus(""); })} className={feedbackAction}>{tr.feedbackFilters.clear}</button>
        </div>}
        {!canEdit && <p className="text-sm text-slate-500">{t.readOnly}</p>}
        {message && <p role="status" className="rounded-md bg-emerald-50 p-3 text-sm text-emerald-800">{message}</p>}
        {error && <p role="alert" className="rounded-md bg-red-50 p-3 text-sm text-red-800">{error}</p>}
        {!selectedBatchId && <div className="flex justify-end"><button className={button} disabled={loading || busy} onClick={() => { void load(page); setDetailRefresh((value) => value + 1); }}>{t.retry}</button></div>}
        {selectedBatchId ? <FeedbackImportBatchDetail key={`${projectId}:${selectedBatchId}`} projectId={projectId} batchId={selectedBatchId}
          refreshKey={detailRefresh} canUndo={canEdit && !mustReload && !busy} busy={busy}
          onBack={() => selectBatch(null)} onUndo={setConfirmation} /> : <>
        {loading ? <p role="status">{tr.common.loading}</p> : loadedProject === scopeKey && !items.length && !error ? <p>{t.empty}</p> : null}
        {(loadedProject === scopeKey ? items : []).map((batch) => (
          <article key={batch.id} data-import-batch={batch.id} className={`rounded-lg border p-4 ${focusBatchId === batch.id ? "border-blue-500 bg-blue-50" : "border-slate-200"}`}>
            <div className="flex flex-wrap justify-between gap-2">
              <strong className="break-all">{batch.filename}</strong>
              <span className="text-sm">{batch.status === "UNDONE" ? t.undone : t.imported}</span>
            </div>
            <p className="text-sm mt-1">{t.count(batch.imported_count)} · {new Date(batch.created_at).toLocaleString(lang === "VI" ? "vi-VN" : "en-US")}</p>
            <p className="text-xs text-slate-500 break-all mt-1">{t.importer}: {batch.imported_by_id}</p>
            {batch.undone_at && <p className="text-xs text-slate-500 break-all mt-1">{t.undoer}: {batch.undone_by_id} · {new Date(batch.undone_at).toLocaleString(lang === "VI" ? "vi-VN" : "en-US")}</p>}
            <div className="mt-3 flex flex-wrap gap-2">
              <button className={button} disabled={busy || loading} onClick={() => selectBatch(batch.id)}>{t.viewDetail}</button>
              {canEdit && batch.status === "ACTIVE" && <button className={feedbackDanger} disabled={busy || mustReload || loading} onClick={() => setConfirmation(batch)}>{t.undo}</button>}
            </div>
          </article>
        ))}
        <nav className="flex items-center justify-end gap-3" aria-label={t.history}>
          <button className={button} disabled={page <= 1 || loading || busy} onClick={() => setPage(page - 1)}>{tr.common.previous}</button>
          <span>{page} / {Math.max(1, Math.ceil(total / 20))}</span>
          <button className={button} disabled={page * 20 >= total || loading || busy} onClick={() => setPage(page + 1)}>{tr.common.next}</button>
        </nav>
        </>}
        {confirmation && <FeedbackConfirmation label={t.confirmTitle} onCancel={() => { if (!busy) setConfirmation(null); }}><div data-import-undo-confirmation className="space-y-3">
          <h3 id="import-undo-title" className="font-semibold">{t.confirmTitle}</h3>
          <p className="text-sm break-words">{t.confirm(confirmation.filename, confirmation.imported_count)}</p>
          <p className="text-sm">{t.confirmHelp}</p>
          <div className="flex justify-end gap-2">
            <button data-confirm-cancel className={button} disabled={busy} onClick={() => setConfirmation(null)}>{tr.common.cancel}</button>
            <button className={feedbackDestructive} disabled={busy || mustReload} onClick={() => void undo()}>{busy ? tr.common.loading : t.undo}</button>
          </div>
        </div></FeedbackConfirmation>}
      </div>
    </FeedbackSection>
  );
}
