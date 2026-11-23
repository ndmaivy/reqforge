import { feedbackAction } from "./feedbackActions";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { ApiError, type ListResponse } from "../../services/api";
import { getExcludedFeedback, listExcludedFeedback } from "../../services/excludedFeedback";
import { conflictHistory } from "../../services/conflictReviews";
import type { ExcludedFeedbackDto, ExclusionFilters } from "../../types/excludedFeedback";
import type { FeedbackContradictionDto } from "../../types/feedbackContradictions";
import { ingestionWindow } from "../../utils/feedbackFilters";
import { useLanguage } from "../i18n/LanguageContext";
import { FeedbackSection } from "./FeedbackSection";
import { FeedbackOrigin } from "./FeedbackOrigin";
import { ConflictReviewPanel } from "./ConflictReviewPanel";

const style = feedbackAction;
export function ExcludedFeedback({ projectId, onClose, onOpenFeedback, onOpenBatch, active = true, refreshKey = 0 }: {
  active?: boolean; refreshKey?: number;
  projectId: string; onClose: () => void; onOpenFeedback: (id: string) => void; onOpenBatch: (id: string) => void;
}) {
  const { tr, lang } = useLanguage(), t = tr.exclusions;
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Math.min(1000000, Math.floor(Number(params.get("ex_page"))) || 1));
  const from = params.get("ex_from") ?? "", to = params.get("ex_to") ?? "", reviewer = params.get("ex_reviewer") ?? "";
  const id = params.get("fb_exclusion_id") ?? "";
  const [draft, setDraft] = useState({ from, to, reviewer });
  const [formError, setFormError] = useState(false), [refresh, setRefresh] = useState(0);
  const [result, setResult] = useState<{ scope: string; list?: ListResponse<ExcludedFeedbackDto>; detail?: ExcludedFeedbackDto; error?: number }>();
  const [pair, setPair] = useState<FeedbackContradictionDto>();
  const [pairBusy, setPairBusy] = useState(false), [pairError, setPairError] = useState(false);
  const change = (patch: Record<string, string>) => setParams((previous) => {
    const next = new URLSearchParams(previous);
    for (const [key, value] of Object.entries(patch)) value ? next.set(key, value) : next.delete(key);
    return next;
  });
  useEffect(() => { setDraft({ from, to, reviewer }); setFormError(false); }, [from, to, reviewer]);
  let filters: ExclusionFilters | undefined, invalid = false;
  try {
    const window = ingestionWindow(from, to);
    if (reviewer && !/^[a-f\d]{8}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{12}$/i.test(reviewer)) throw new Error();
    filters = { decided_from: window.recorded_from, decided_before: window.recorded_before, reviewer_id: reviewer || undefined };
  } catch { invalid = true; }
  const scope = JSON.stringify([projectId, page, from, to, reviewer, id, refresh, refreshKey, active]);
  const currentScope = useRef(scope), alive = useRef(true);
  currentScope.current = scope;
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => {
    let currentRequest = true;
    // Retained tabs must not reuse an empty/stale response after a BA decision.
    if (!active) { setResult(undefined); return; }
    setPair(undefined); setPairError(false); setPairBusy(false);
    if (!invalid) {
      const work = id ? getExcludedFeedback(projectId, id).then((detail) => ({ scope, detail }))
        : listExcludedFeedback(projectId, page, filters ?? {}).then((list) => ({ scope, list }));
      work.then((data) => {
        if (!currentRequest) return;
        if ("list" in data && page > Math.max(1, Math.ceil(data.list.meta.total / 20))) {
          change({ ex_page: String(Math.max(1, Math.ceil(data.list.meta.total / 20))) }); return;
        }
        setResult(data);
      }, (error) => { if (currentRequest) setResult({ scope, error: error instanceof ApiError ? error.status ?? 0 : 0 }); });
    }
    return () => { currentRequest = false; };
  }, [scope, active]);
  const current = result?.scope === scope ? result : undefined;
  const errorText = (status?: number) => status === 409 ? t.inconsistent : status === 403 || status === 404 ? t.unavailable : t.error;
  const date = (value: string) => new Date(value).toLocaleString(lang === "VI" ? "vi-VN" : "en-US");
  const metadata = (row: ExcludedFeedbackDto) => <dl className="space-y-1 text-sm">
    <div><dt className="inline font-medium">{t.reason}: </dt><dd className="inline whitespace-pre-wrap break-words">{row.review_note}</dd></div>
    <div><dt className="inline font-medium">{t.reviewer}: </dt><dd className="inline break-all">{row.reviewer_name ? `${row.reviewer_name} · ` : ""}{row.reviewer_id}</dd></div>
    <div><dt className="inline font-medium">{tr.conflictReview.time}: </dt><dd className="inline">{date(row.decided_at)}</dd></div>
    <div><dt className="sr-only">{tr.conflictReview.review}</dt><dd>{tr.conflictReview.choices[row.resolution]}</dd></div>
  </dl>;
  // The reused CON-02 panel is always read-only, even for Owners/Editors in this view.
  if (pair) return <ConflictReviewPanel projectId={projectId} pair={pair} canEdit={false} onClose={onClose} onBack={() => setPair(undefined)} onUpdated={() => {}} />;
  return <FeedbackSection title={id ? t.detail : t.title}>
    <section aria-label={t.title} data-excluded-feedback className="space-y-4 p-5">
      <p className="text-sm text-slate-600">{t.explanation}</p>
      <button className={style} onClick={() => setRefresh((v) => v + 1)}>{t.refresh}</button>
      {id ? <button className={`${style} ml-2`} onClick={() => change({ fb_exclusion_id: "" })}>{tr.conflictReview.back}</button> : <form className="flex flex-wrap items-end gap-3" onSubmit={(event) => {
        event.preventDefault();
        try {
          ingestionWindow(draft.from, draft.to);
          if (draft.reviewer.trim() && !/^[a-f\d]{8}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{12}$/i.test(draft.reviewer.trim())) throw new Error();
          setFormError(false); change({ ex_from: draft.from, ex_to: draft.to, ex_reviewer: draft.reviewer.trim(), ex_page: "" });
        } catch { setFormError(true); }
      }}>
        <label className="text-sm">{t.from}<input className="block rounded border p-2" type="date" value={draft.from} onChange={(e) => setDraft({ ...draft, from: e.target.value })} /></label>
        <label className="text-sm">{t.to}<input className="block rounded border p-2" type="date" value={draft.to} onChange={(e) => setDraft({ ...draft, to: e.target.value })} /></label>
        <label className="text-sm">{t.reviewerId}<input className="block rounded border p-2" value={draft.reviewer} onChange={(e) => setDraft({ ...draft, reviewer: e.target.value })} /></label>
        <button className={style} type="submit">{t.apply}</button>
        <button className={style} type="button" onClick={() => { setDraft({ from: "", to: "", reviewer: "" }); setFormError(false); change({ ex_from: "", ex_to: "", ex_reviewer: "", ex_page: "" }); }}>{t.reset}</button>
        <p className="w-full text-xs text-slate-500">{t.dateHelp}</p>
      </form>}
      {(invalid || formError) && <p role="alert">{t.invalid}</p>}
      {!invalid && !current && <p role="status">{tr.common.loading}</p>}
      {current?.error !== undefined && <div role="alert">{errorText(current.error)} <button className={style} onClick={() => setRefresh((v) => v + 1)}>{tr.common.retry}</button></div>}
      {current?.list && <>
        {current.list.data.length === 0 && <p>{t.empty}</p>}
        {current.list.data.map((row) => <article key={row.feedback_id} className="space-y-3 rounded-lg border p-4" data-exclusion={row.feedback_id}>
          <p className="text-sm font-semibold text-red-700">{t.state}</p>
          <div className="grid gap-3 sm:grid-cols-2">{[[t.excluded, row.feedback_snapshot.content], [t.kept, row.kept_feedback_snapshot.content]].map(([label, value]) => <div key={label}><h3 className="text-sm font-semibold">{label}</h3><p className="whitespace-pre-wrap break-words text-sm">{value}</p></div>)}</div>
          <p className="text-xs text-slate-500">{t.snapshot}</p>{metadata(row)}
          <button className={style} onClick={() => change({ fb_exclusion_id: row.feedback_id })}>{t.open}</button>
        </article>)}
        <nav className="flex items-center justify-end gap-3" aria-label={t.title}>
          <button className={style} disabled={page <= 1} onClick={() => change({ ex_page: String(page - 1) })}>{tr.common.previous}</button>
          <span className="text-sm">{tr.feedbackFilters.page(page, Math.max(1, Math.ceil(current.list.meta.total / 20)), current.list.meta.total)}</span>
          <button className={style} disabled={page * 20 >= current.list.meta.total} onClick={() => change({ ex_page: String(page + 1) })}>{tr.common.next}</button>
        </nav>
      </>}
      {current?.detail && (() => {
        const row = current.detail;
        return <div className="space-y-4" data-exclusion-detail={row.feedback_id}>
          <p className="font-semibold text-red-700">{t.state}</p>{metadata(row)}<p className="text-xs text-slate-500">{t.reviewerNameHelp}</p>
          <p className="text-sm font-medium">{t.snapshot}</p>
          <div className="grid gap-4 sm:grid-cols-2">{[[t.excluded, row.feedback_snapshot, row.feedback], [t.kept, row.kept_feedback_snapshot, row.kept_feedback]].map(([label, saved, live]) => {
            const snapshot = saved as typeof row.feedback_snapshot, feedback = live as typeof row.feedback;
            return <section key={String(label)} className="space-y-3 rounded border p-3">
              <h3 className="font-semibold">{String(label)}</h3><p className="whitespace-pre-wrap break-words text-sm">{snapshot.content}</p>
              <FeedbackOrigin origin={snapshot.origin} onOpenBatch={onOpenBatch} helpText={t.originSnapshotHelp} />
              <button className={style} onClick={() => onOpenFeedback(feedback.id)}>{t.openFeedback}</button>
              <details className="text-sm"><summary>{t.live}</summary><p className="whitespace-pre-wrap break-words">{feedback.content}</p></details>
            </section>;
          })}</div>
          <p className="break-all text-xs">{t.caseId}: {row.case_id}<br />{t.eventId}: {row.event_id}</p>
          <button className={style} disabled={pairBusy} onClick={async () => {
            setPairBusy(true); setPairError(false);
            try {
              const history = await conflictHistory(projectId, row.case_id);
              const saved = history.data.find((event) => event.id === row.event_id)?.snapshot.pair;
              if (!saved) throw new Error();
              if (alive.current && currentScope.current === scope) setPair(saved);
            } catch { if (alive.current && currentScope.current === scope) setPairError(true); } finally { if (alive.current && currentScope.current === scope) setPairBusy(false); }
          }}>{t.pair}</button>
          {pairBusy && <p role="status">{tr.common.loading}</p>}{pairError && <p role="alert">{t.error}</p>}
        </div>;
      })()}
    </section>
  </FeedbackSection>;
}
