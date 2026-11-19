import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router";
import { ApiError } from "../../services/api";
import { getMatchingProposal, listMatchingProposals, resolveMatchingProposal } from "../../services/matching";
import type { MatchingProposalDto, MatchingResolveRequest, MatchingStatus } from "../../types/matching";
import { candidateTitle, formatMatchingDate, formatMatchingScore, matchingReason } from "../../utils/matching";
import { matchingPath } from "../../utils/routing";
import { getConfidenceDisplay } from "../../utils/confidence";
import { useLanguage } from "../i18n/LanguageContext";
import { MatchingProposalDetail } from "./MatchingProposalDetail";
import { MatchingReviewPanel } from "./MatchingReviewPanel";
import { MatchingResolutionForm } from "./MatchingResolutionForm";

export function MatchingReview({ projectId, proposalId, readOnly, onResolved }: {
  projectId: string; proposalId: string | null; readOnly: boolean; onResolved: () => Promise<void>;
}) {
  const { tr, lang } = useLanguage();
  const m = tr.matching;
  const location = useLocation();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const requestedPage = Number(params.get("page") ?? "1");
  const page = Number.isSafeInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1;
  const filter = params.get("status") ?? "PENDING_REVIEW";
  const status = (["PENDING_REVIEW", "APPLIED", "NO_NEED"].includes(filter) ? filter : filter === "ALL" ? undefined : "PENDING_REVIEW") as MatchingStatus | undefined;
  const analysisRunId = params.get("analysis_run_id") ?? undefined;
  const feedbackId = params.get("feedback_id") ?? undefined;
  const [rows, setRows] = useState<MatchingProposalDto[]>([]);
  const [total, setTotal] = useState<number | null>(null);
  const [pages, setPages] = useState(1);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [detail, setDetail] = useState<MatchingProposalDto | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [writeError, setWriteError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mustReload, setMustReload] = useState(false);
  const [forbidden, setForbidden] = useState(false);
  const submitting = useRef(false);
  const identity = `${projectId}:${proposalId}`;
  const identityRef = useRef(identity);
  identityRef.current = identity;
  const active = useRef(true);
  const detailRead = useRef(0);
  useEffect(() => { active.current = true; return () => { active.current = false; }; }, []);

  const updateFilter = (values: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(values)) next.set(key, value);
    setParams(next);
  };
  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();
    setLoading(true); setListError(null); setRows([]); setTotal(null);
    void listMatchingProposals(projectId, { page, status, analysisRunId, feedbackId }, controller.signal).then((response) => {
      if (cancelled) return;
      const pageCount = Math.max(1, Math.ceil(response.meta.total / response.meta.page_size));
      setRows(response.data); setTotal(response.meta.total); setPages(pageCount);
      if (page > pageCount) {
        setParams((previous) => { const next = new URLSearchParams(previous); next.set("page", String(pageCount)); return next; }, { replace: true });
      }
    }).catch((error) => {
      if (!cancelled) setListError(error instanceof ApiError && [403, 404].includes(error.status ?? 0) ? m.unavailable : m.loadError);
    }).finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; controller.abort(); };
  }, [projectId, page, status, analysisRunId, feedbackId, refresh, m.loadError, m.unavailable, setParams]);

  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();
    const ticket = ++detailRead.current;
    setDetail(null); setDetailError(null); setWriteError(null); setMessage(null); setMustReload(false); setForbidden(false);
    if (!proposalId) { setDetailLoading(false); return; }
    setDetailLoading(true);
    void getMatchingProposal(projectId, proposalId, controller.signal).then((row) => {
      if (!cancelled && ticket === detailRead.current) {
        if (row.project_id === projectId && row.id === proposalId) setDetail(row);
        else setDetailError(m.unavailable);
      }
    }).catch((error) => {
      if (!cancelled && ticket === detailRead.current) setDetailError(error instanceof ApiError && [403, 404].includes(error.status ?? 0) ? m.unavailable : m.detailError);
    }).finally(() => { if (!cancelled && ticket === detailRead.current) setDetailLoading(false); });
    return () => { cancelled = true; controller.abort(); };
  }, [projectId, proposalId, m.detailError, m.unavailable]);

  const reloadDetail = async (): Promise<boolean> => {
    if (!proposalId) return true;
    const key = identity;
    const ticket = ++detailRead.current;
    setDetailLoading(true);
    try {
      const row = await getMatchingProposal(projectId, proposalId);
      if (row.project_id !== projectId || row.id !== proposalId) throw new Error("Invalid proposal identity");
      if (active.current && identityRef.current === key && ticket === detailRead.current) {
        setDetail(row); setDetailError(null); setMustReload(false);
      }
      return true;
    } catch (error) {
      if (active.current && identityRef.current === key && ticket === detailRead.current) {
        const denied = error instanceof ApiError && [403, 404].includes(error.status ?? 0);
        setDetailError(denied ? m.unavailable : m.detailError); setMustReload(true);
        if (denied) setDetail(null);
      }
      return false;
    } finally { if (active.current && identityRef.current === key && ticket === detailRead.current) setDetailLoading(false); }
  };
  const refreshData = () => { setRefresh((value) => value + 1); void reloadDetail(); };
  const submit = async (payload: MatchingResolveRequest): Promise<boolean> => {
    if (!detail || detail.id !== proposalId || detail.status !== "PENDING_REVIEW" || readOnly || forbidden || mustReload || submitting.current) return false;
    const key = identity;
    submitting.current = true; setBusy(true); setMessage(null); setWriteError(null);
    try {
      const saved = await resolveMatchingProposal(projectId, detail.id, payload);
      if (active.current && identityRef.current === key) {
        setDetail(saved); setMessage(m.saved);
      }
      if (active.current) setRefresh((value) => value + 1);
      // A navigation away does not cancel a committed write: refresh the parent caches too.
      let refreshFailed = false;
      try { await onResolved(); } catch { refreshFailed = true; }
      if (active.current && identityRef.current === key) {
        if (refreshFailed) setWriteError(m.refreshError);
        await reloadDetail();
      }
      return true;
    } catch (error) {
      if (!active.current || identityRef.current !== key) return false;
      const code = error instanceof ApiError ? error.status : null;
      if (code === 403) { setForbidden(true); setWriteError(m.forbidden); }
      else if (code === 404) { setDetail(null); setDetailError(m.unavailable); setRefresh((value) => value + 1); }
      else if (code === 409 || code === null) {
        setMustReload(true); setWriteError(code === 409 ? m.conflict : m.network);
        setRefresh((value) => value + 1);
        const reloaded = await reloadDetail();
        if (reloaded) {
          if (active.current && identityRef.current === key) setMessage(m.statusReloaded);
          try { await onResolved(); } catch { /* Read retry remains available. */ }
        }
      } else setWriteError(code === 422 ? m.inputError : m.saveError);
      return false;
    } finally {
      submitting.current = false;
      if (active.current) setBusy(false);
    }
  };

  const closePanel = () => {
    if (busy) return;
    const queue = `${matchingPath(projectId)}${location.search}`;
    if (location.state?.matchingQueueOrigin === queue) navigate(-1);
    else navigate(queue, { replace: true });
  };
  const selected = detail?.id === proposalId && detail.project_id === projectId ? detail : null;
  const statusLabel = (value: MatchingStatus) => m.statuses[value] ?? m.unknown;
  return <div className="flex min-w-0 flex-1 flex-col overflow-y-auto p-4 md:p-6">
    <header className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div><h1 data-matching-queue-heading tabIndex={-1} className="text-xl font-semibold">{m.title}</h1><p className="mt-1 text-sm text-slate-500">{m.subtitle}</p></div>
      <button onClick={refreshData} disabled={busy} className="rounded-md border bg-white px-3 py-2 text-sm disabled:opacity-50">{m.refresh}</button>
    </header>
    <div className="min-w-0">
      <section className="min-w-0 space-y-3" aria-label={m.title}>
        <div className="flex flex-wrap items-center gap-3">
          <label className="text-sm">{tr.common.status}<select value={status ?? "ALL"} onChange={(event) => updateFilter({ status: event.target.value, page: "1" })} className="ml-2 rounded border bg-white p-2">
            <option value="PENDING_REVIEW">{m.statuses.PENDING_REVIEW}</option><option value="APPLIED">{m.statuses.APPLIED}</option><option value="NO_NEED">{m.statuses.NO_NEED}</option><option value="ALL">{m.all}</option>
          </select></label><span className="text-xs text-slate-500">{tr.common.total}: {total ?? "—"}</span>
        </div>
        {(analysisRunId || feedbackId) && <p className="text-xs text-slate-600">{m.filtered} · <button className="text-blue-800 underline" onClick={() => setParams({ status: filter, page: "1" })}>{tr.common.clearFilters}</button></p>}
        {loading ? <p role="status" className="rounded-lg border bg-white p-5 text-sm">{tr.common.loading}</p>
          : listError ? <div role="alert" className="rounded-lg border border-red-200 bg-white p-5 text-sm text-red-700">{listError} <button onClick={() => setRefresh((value) => value + 1)} className="underline">{tr.common.retry}</button></div>
            : !rows.length ? <p className="rounded-lg border bg-white p-5 text-sm text-slate-500">{m.empty}</p>
              : rows.map((row) => {
                const confidence = getConfidenceDisplay(row.matching_snapshot.llm_candidate?.confidence);
                return <article key={row.id} className={`space-y-2 rounded-xl border bg-white p-4 ${row.id === proposalId ? "border-blue-500 ring-1 ring-blue-200" : "border-slate-200"}`}>
                  <p className="text-xs font-medium text-amber-800">{statusLabel(row.status)}</p>
                  <p className="line-clamp-3 break-words text-sm">{row.matching_snapshot.feedback?.content ?? m.unavailableValue}</p>
                  <p className="text-sm font-medium">{m.suggestedNeed}: {candidateTitle(row, row.proposed_need_id, m.unavailableValue)}</p>
                  <dl className="flex flex-wrap gap-4 text-xs"><div><dt className="text-slate-500">{m.score}</dt><dd>{formatMatchingScore(row.matching_score, lang)}</dd></div><div><dt className="text-slate-500">{m.confidence}</dt><dd>{confidence.percentage === null ? "N/A" : `${confidence.percentage}%`}</dd></div></dl>
                  <p className="text-xs text-slate-600">{matchingReason(row.reason, m.reasons, m.unknown, m.dimensions)}</p>
                  <p className="text-xs text-slate-500">{formatMatchingDate(row.created_at, lang)}</p>
                  <p className="text-[10px] text-slate-500 break-all">{m.run}: {row.analysis_run_id}</p>
                  <Link to={`${matchingPath(projectId, row.id)}${location.search}`} state={{ matchingQueueOrigin: `${matchingPath(projectId)}${location.search}` }} aria-haspopup="dialog" className="inline-block text-sm font-medium text-blue-800 underline">{m.openDetail}</Link>
                </article>;
              })}
        <div className="flex items-center justify-between gap-3 text-sm"><button aria-label={`${m.title}: ${tr.common.previous}`} disabled={loading || page <= 1} onClick={() => updateFilter({ page: String(page - 1) })} className="rounded border px-3 py-2 disabled:opacity-50">{tr.common.previous}</button>
          <span>{m.page(page, pages)}</span><button aria-label={`${m.title}: ${tr.common.next}`} disabled={loading || page >= pages} onClick={() => updateFilter({ page: String(page + 1) })} className="rounded border px-3 py-2 disabled:opacity-50">{tr.common.next}</button></div>
      </section>
      {proposalId && <MatchingReviewPanel key={identity} busy={busy} onClose={closePanel} onRefresh={refreshData}>
        {detailLoading && <p role="status" className="text-sm">{tr.common.loading}</p>}
        {detailError && <div role="alert" className="rounded-lg border border-red-200 p-3 text-sm text-red-700">{detailError} <button onClick={() => void reloadDetail()} className="underline">{tr.common.retry}</button></div>}
        {message && <p role="status" className="rounded-lg bg-green-50 p-3 text-sm text-green-800">{message}</p>}
        {writeError && <p role="alert" className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">{writeError}</p>}
        {selected && <>
          <p className="text-sm font-medium text-amber-800">{statusLabel(selected.status)}</p>
          <MatchingProposalDetail row={selected} actions={selected.status !== "PENDING_REVIEW" ? <p className="rounded-lg bg-slate-100 p-4 text-sm">{m.resolvedNotice}</p>
            : readOnly || forbidden ? <p className="rounded-lg bg-slate-100 p-4 text-sm">{m.readOnly}</p>
              : <MatchingResolutionForm key={selected.id} row={selected} busy={busy} blocked={mustReload || detailLoading} onSubmit={submit} />} />
        </>}
      </MatchingReviewPanel>}
    </div>
  </div>;
}
