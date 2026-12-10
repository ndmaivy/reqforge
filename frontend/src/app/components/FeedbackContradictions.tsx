import { feedbackAction, feedbackPrimary } from "./feedbackActions";
import { useSearchParams } from "react-router";
import { previewConflict } from "../../services/conflictReviews";
import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../services/api";
import { listFeedbackContradictions } from "../../services/feedback";
import type { FeedbackContradictionsResponse } from "../../types/feedbackContradictions";
import { useLanguage } from "../i18n/LanguageContext";
import { FeedbackSection } from "./FeedbackSection";
import { ConflictReviewPanel } from "./ConflictReviewPanel";
import { ConflictCaseHistory } from "./ConflictCaseHistory";
import type { FeedbackContradictionDto } from "../../types/feedbackContradictions";
import { HybridContradictionControls } from "./HybridContradictionControls";

export function FeedbackContradictions({ projectId, onClose, onOpenFeedback, canEdit = false, onUpdated, active = true, refreshKey = 0, feedbackRevision }: {
  projectId: string; active?: boolean; refreshKey?: number; feedbackRevision?: unknown;
  onClose: () => void;
  onOpenFeedback: (id: string) => void;
  canEdit?: boolean;
  onUpdated?: () => void;
}) {
  const { tr } = useLanguage();
  const t = tr.contradictions;
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Math.floor(Number(params.get("con_page"))) || 1);
  const change = (patch: Record<string, string>) => setParams((old) => { const next = new URLSearchParams(old); for (const [key, value] of Object.entries(patch)) value ? next.set(key, value) : next.delete(key); return next; });
  const setPage = (value: number) => change({ con_page: String(value) });
  const a = params.get("con_a"), b = params.get("con_b");
  const showHistory = params.get("con_history") === "1";
  const [reviewError, setReviewError] = useState(false);
  const openPair = (pair: FeedbackContradictionDto) => { setReviewPair(pair); change({ con_a: pair.feedback_a.id, con_b: pair.feedback_b.id, con_history: "" }); };
  const back = () => change({ con_a: "", con_b: "", con_history: "" });
  const [reviewPair, setReviewPair] = useState<FeedbackContradictionDto>();

  const [refresh, setRefresh] = useState(0);
  const [capabilities, setCapabilities] = useState<{ project: string; enabled: boolean; external: boolean }>();
  const [result, setResult] = useState<{ scope: string; data?: FeedbackContradictionsResponse; error?: number }>();
  const ticket = useRef(0);
  useEffect(() => {
    let active = true;
    setReviewError(false);
    if (!a || !b) { setReviewPair(undefined); return; }
    if (reviewPair?.feedback_a.id === a && reviewPair.feedback_b.id === b) return;
    setReviewPair(undefined);
    previewConflict(projectId, a, b).then((data) => {
      if (active) { if (data.pair) setReviewPair(data.pair); else setReviewError(true); }
    }, () => { if (active) setReviewError(true); });
    return () => { active = false; };
  }, [projectId, a, b]);
  const scope = `${projectId}:${page}:${refresh}:${refreshKey}:${active}`;

  useEffect(() => {
    const request = ++ticket.current;
    if (!active) { setResult(undefined); return; }
    setResult(undefined);
    listFeedbackContradictions(projectId, page).then(
      (data) => {
        if (request !== ticket.current) return;
        const lastPage = Math.max(1, Math.ceil(data.meta.total / data.meta.page_size));
        if (page > lastPage) { setPage(lastPage); return; }
        setCapabilities({ project: projectId, enabled: Boolean(data.llm_detection_enabled), external: Boolean(data.external_processing_required) });
        setResult({ scope, data });
      },
      (error) => { if (request === ticket.current) setResult({ scope, error: error instanceof ApiError ? (error.status ?? 0) : 0 }); },
    );
    return () => { ticket.current++; };
  }, [projectId, page, refresh, scope, active, feedbackRevision]);
  const current = result?.scope === scope ? result : undefined;
  const data = current?.data;
  const loading = !current;
  const pages = data ? Math.max(1, Math.ceil(data.meta.total / data.meta.page_size)) : 1;
  const reload = () => { setPage(1); setRefresh((value) => value + 1); };
  if (a && b && reviewPair?.feedback_a.id === a && reviewPair.feedback_b.id === b) return <ConflictReviewPanel key={`${a}:${b}`} projectId={projectId} pair={reviewPair} canEdit={canEdit}
    onClose={onClose} onBack={back} onUpdated={() => { reload(); onUpdated?.(); }} />;
  if (showHistory) return <ConflictCaseHistory projectId={projectId} onClose={onClose}
    onBack={back} onOpen={openPair} />;
  if (a && b) return <FeedbackSection title={tr.conflictReview.review}><p role={reviewError ? "alert" : "status"}>{reviewError ? t.unavailable : t.loading}</p><button className="rounded border px-3 py-2 text-sm" onClick={back}>{tr.conflictReview.back}</button></FeedbackSection>;
  return <FeedbackSection title={t.title}>
    <section data-contradictions aria-label={t.title} className="space-y-4 p-5">
      <p className="text-sm text-slate-700">{t.help}</p>
      <p className="text-xs text-slate-500">{t.scope}</p>
      <button onClick={reload} disabled={loading} className={feedbackAction}>{t.refresh}</button>
      <button onClick={() => change({ con_history: "1" })} className={`${feedbackAction} ml-2`}>{tr.conflictReview.history}</button>
      {canEdit && capabilities?.project === projectId && capabilities.enabled && <HybridContradictionControls key={projectId} projectId={projectId} external={capabilities.external} onCompleted={reload} />}
      {loading && <p role="status">{t.loading}</p>}
      {current?.error !== undefined && <div role="alert" className="space-y-2 text-sm text-red-700">
        <p>{[403, 404].includes(current.error) ? t.unavailable : t.error}</p>
        <button onClick={reload} className="rounded border px-3 py-2">{tr.common.retry}</button>
      </div>}
      {data && <>
        <p className="text-xs text-slate-500">{t.counts(data.scanned_feedback_count, data.recognized_feedback_count)}</p>
        {data.data.length === 0 && <p role="status" className="text-sm text-slate-600">{t.empty}</p>}
        {data.data.map((pair) => <article key={`${pair.feedback_a.id}:${pair.feedback_b.id}`} data-conflict-status={pair.review?.status ?? "UNREVIEWED"} className={`space-y-3 rounded-lg border p-4 ${pair.review?.status === "RESOLVED" ? "border-slate-200 bg-slate-50" : "border-amber-300 bg-amber-50"}`}>
          <p className={`text-sm font-semibold ${pair.review?.status === "RESOLVED" ? "text-slate-600" : "text-amber-900"}`}>{pair.review?.status === "RESOLVED" ? tr.conflictReview.statuses.RESOLVED : pair.review?.status === "CLARIFICATION_REQUIRED" ? tr.conflictReview.statuses.CLARIFICATION_REQUIRED : t.review}</p>
          <p className={`text-sm ${pair.review?.status === "RESOLVED" ? "text-slate-600" : "text-amber-900"}`}>{pair.llm_result?.judgment.explanation ?? (pair.reason_code === "ENABLE_DISABLE" ? t.toggle : t.opposite)}</p>
          <p className="text-xs text-slate-600">{pair.detection_source === "LLM" ? `LLM · ${pair.llm_result?.model} · ${pair.llm_result?.prompt_version}` : "Rule-based"}</p>
          {pair.llm_result && <details className="text-sm"><summary>{t.details}</summary><p>{pair.llm_result.judgment.opposition}</p><p>A: {pair.llm_result.judgment.evidence_a.join(" / ")}</p><p>B: {pair.llm_result.judgment.evidence_b.join(" / ")}</p><p>{pair.llm_result.judgment.assumptions.join("; ")}</p></details>}
          <div className="grid gap-3 md:grid-cols-2">
            {(["a", "b"] as const).map((side) => {
              const feedback = pair[`feedback_${side}`], evidence = pair[`evidence_${side}`];
              return <div key={side} className="space-y-2 rounded border bg-white p-3">
                <p className="whitespace-pre-wrap break-words text-sm">{feedback.content}</p>
                <p className="text-xs text-slate-500">{feedback.status === "NEW" ? tr.status.New : tr.status.Analyzed}</p>
                {feedback.excluded && <p className="text-sm text-red-700">{tr.conflictReview.excluded}</p>}
                <button onClick={() => onOpenFeedback(feedback.id)} className="text-sm text-blue-800 underline">{t.open}</button>
                {evidence && <details className="text-xs text-slate-600">
                  <summary className="cursor-pointer">{t.details}</summary>
                  <dl className="mt-2 space-y-1 break-words">
                    <dt>{t.normalized}</dt><dd>{evidence.normalized_content}</dd>
                    <dt>{t.action}</dt><dd>{evidence.action_quote} · {evidence.polarity === "REQUESTED" ? t.requested : t.opposed}</dd>
                    {evidence.directive_quote && <><dt>{t.cue}</dt><dd>{evidence.directive_quote}</dd></>}
                    {evidence.feedback_context && <><dt>{tr.common.context}</dt><dd>{evidence.feedback_context}</dd></>}
                    {evidence.user_segment && <><dt>{tr.common.segment}</dt><dd>{evidence.user_segment}</dd></>}
                  </dl>
                </details>}
              </div>;
            })}
          </div>
          <button onClick={() => openPair(pair)} className={pair.review?.status === "RESOLVED" ? feedbackAction : feedbackPrimary}>{tr.conflictReview.review}</button>
        </article>)}
        <nav aria-label={t.title} className="flex items-center justify-between gap-3 text-sm">
          <button disabled={page <= 1} onClick={() => setPage(page - 1)} className="rounded border px-3 py-2 disabled:opacity-40">{tr.common.previous}</button>
          <span>{tr.feedbackFilters.page(page, pages, data.meta.total)}</span>
          <button disabled={page >= pages} onClick={() => setPage(page + 1)} className="rounded border px-3 py-2 disabled:opacity-40">{tr.common.next}</button>
        </nav>
        <p className="text-xs text-slate-400">{t.algorithm}: {data.algorithm_version}</p>
      </>}
      
    </section>
  </FeedbackSection>;
}
