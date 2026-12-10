import { feedbackAction, feedbackPrimary, feedbackDestructive } from "./feedbackActions";
import { FeedbackConfirmation } from "./FeedbackConfirmation";
import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../services/api";
import { previewConflict, resolveConflict, conflictHistory } from "../../services/conflictReviews";
import type { ConflictEvent, ConflictResolution, ConflictState } from "../../types/conflictReview";
import type { FeedbackContradictionDto } from "../../types/feedbackContradictions";
import { useLanguage } from "../i18n/LanguageContext";
import { FeedbackSection } from "./FeedbackSection";

export function ConflictReviewPanel({ projectId, pair, canEdit, onClose, onBack, onUpdated }: {
  projectId: string; pair: FeedbackContradictionDto; canEdit: boolean;
  onClose: () => void; onBack: () => void; onUpdated: () => void;
}) {
  const { tr } = useLanguage(), t = tr.conflictReview;
  const [state, setState] = useState<ConflictState>();
  const [events, setEvents] = useState<ConflictEvent[]>([]);
  const [historyPage, setHistoryPage] = useState(1), [historyTotal, setHistoryTotal] = useState(0);
  const [historyRefresh, setHistoryRefresh] = useState(0), [historyLoading, setHistoryLoading] = useState(false);
  const [loading, setLoading] = useState(true), [saving, setSaving] = useState(false);
  const [error, setError] = useState<string>(), [historyError, setHistoryError] = useState(false);
  const [resolution, setResolution] = useState<ConflictResolution>("NEEDS_CLARIFICATION");
  const [note, setNote] = useState(""), [confirming, setConfirming] = useState(false);
  const [blockedFeedback, setBlockedFeedback] = useState<{ id: string; content: string }>();
  const alive = useRef(true), request = useRef(0);
  const a = pair.feedback_a.id, b = pair.feedback_b.id;
  const load = async () => {
    const ticket = ++request.current;
    setLoading(true);
    try { const data = await previewConflict(projectId, a, b); if (alive.current && ticket === request.current) setState(data); }
    catch (err) { if (alive.current && ticket === request.current) { setState(undefined); setError(err instanceof ApiError && [403, 404].includes(err.status ?? 0) ? t.unavailable : t.error); } }
    finally { if (alive.current && ticket === request.current) setLoading(false); }
  };
  useEffect(() => { alive.current = true; void load(); return () => { alive.current = false; request.current++; }; }, [projectId, a, b]);
  useEffect(() => {
    let active = true;
    setEvents([]); setHistoryError(false);
    setHistoryLoading(Boolean(state?.case_id));
    if (state?.case_id) conflictHistory(projectId, state.case_id, historyPage).then((data) => {
      if (active) { setEvents(data.data); setHistoryTotal(data.meta.total); setHistoryLoading(false); }
    }, () => { if (active) { setHistoryError(true); setHistoryLoading(false); } });
    return () => { active = false; };
  }, [projectId, state?.case_id, state?.revision, historyPage, historyRefresh]);
  const apply = async () => {
    if (!state || saving) return;
    setSaving(true); setError(undefined); setBlockedFeedback(undefined); setConfirming(false);
    try {
      const result = await resolveConflict(projectId, a, b, state.token, resolution, note);
      if (alive.current) { setState(result); setHistoryPage(1); onUpdated(); }
    } catch (err) {
      if (!alive.current) return;
      const status = err instanceof ApiError ? err.status : null;
      const reason = err instanceof ApiError ? (err.details as { reason?: string })?.reason : undefined;
      const reasonText = reason && reason in t.reasons ? t.reasons[reason as keyof typeof t.reasons] : "";
      const dependency = ["not_new", "analysis_history", "dependent_data", "historical_reference", "unverifiable_history", "active_analysis", "already_excluded"].includes(reason ?? "");
      if (status === 409 && dependency) {
        const details = (err as ApiError).details as { feedback_id?: string; current?: ConflictState };
        const selectedId = details?.feedback_id ?? (reason === "already_excluded" ? details?.current?.feedback.find((row) => row.excluded)?.id : undefined) ?? (resolution === "KEEP_A_EXCLUDE_B" ? b : a);
        const subject = (details?.current?.feedback ?? state.feedback).find((row) => row.id === selectedId);
        if (subject) setBlockedFeedback({ id: subject.id, content: subject.content });
      }
      setError(status === 409 ? `${dependency ? t.dependency : t.conflict} ${reasonText}` : status === 403 ? t.forbidden : status === 404 ? t.unavailable : status === 422 ? t.invalid : t.error);
      if (status === 409) await load(); // Never retry POST or discard the draft/note.
    } finally { if (alive.current) setSaving(false); }
  };
  const keepUnavailable = Boolean(state?.feedback.some((row) => row.excluded));
  const rows = state?.feedback ?? [pair.feedback_a, pair.feedback_b];
  return <FeedbackSection title={t.review}>
    <section aria-label={t.review} className="space-y-4 p-5" data-conflict-review>
      <button onClick={onBack} disabled={saving} className="text-sm text-blue-800 underline">{t.back}</button>
      <p className="text-sm text-slate-600">{t.policy}</p>
      <p className="text-sm text-amber-900">{pair.llm_result?.judgment.explanation ?? (pair.reason_code === "ENABLE_DISABLE" ? tr.contradictions.toggle : tr.contradictions.opposite)}</p>
      {pair.llm_result && <p className="text-xs text-slate-600">LLM · {pair.llm_result.model} · {pair.llm_result.prompt_version}</p>}
      <div className="grid gap-3 md:grid-cols-2">{rows.map((row, index) => <article key={row.id} className="rounded border p-3">
        <strong>{index === 0 ? "A" : "B"}</strong><p className="whitespace-pre-wrap break-words text-sm">{row.content}</p>
        <p className="text-xs text-slate-500">{row.status === "NEW" ? tr.status.New : row.status === "ANALYZED" ? tr.status.Analyzed : tr.status.Archived}</p>
        {row.excluded && <p className="text-sm text-red-700">{t.excluded}</p>}
      </article>)}</div>
      <details className="text-sm"><summary>{tr.contradictions.details}</summary><p>{pair.evidence_a?.normalized_content ?? pair.llm_result?.judgment.evidence_a.join(" / ")}</p><p>{pair.evidence_b?.normalized_content ?? pair.llm_result?.judgment.evidence_b.join(" / ")}</p></details>
      {loading && <p role="status">{tr.common.loading}</p>}
      {error && <div role="alert" className="space-y-2 text-sm text-red-700"><p>{error}</p>{blockedFeedback && <div className="rounded-lg border border-red-200 bg-red-50 p-3"><p className="font-semibold">{t.blockedFeedback}</p><p className="break-all text-xs">{blockedFeedback.id}</p><p className="whitespace-pre-wrap break-words">{blockedFeedback.content}</p><p className="mt-2">{t.policy}</p><p>{t.clarificationHint}</p></div>}<button disabled={saving || loading} onClick={() => { setError(undefined); void load(); }}>{tr.common.retry}</button></div>}
      {state && <p className="text-sm font-semibold">{t.statuses[state.status]}</p>}
      {state && !state.pair_available && <p>{t.stale}</p>}
      {canEdit && state && state.status !== "RESOLVED" && state.pair_available && <fieldset disabled={saving || loading} className="space-y-3">
        {keepUnavailable && <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">{t.excludedPairHint}</p>}
        {(Object.keys(t.choices) as ConflictResolution[]).map((value) => <label key={value} className="flex gap-2 text-sm">
          <input type="radio" name="conflict-resolution" value={value} checked={resolution === value} disabled={value !== "NEEDS_CLARIFICATION" && keepUnavailable} onChange={() => { setResolution(value); setConfirming(false); }} />{t.choices[value]}
        </label>)}
        <label className="block text-sm">{t.note}<textarea aria-label={t.note} maxLength={5000} value={note} onChange={(e) => { setNote(e.target.value); setConfirming(false); }} className="mt-1 w-full rounded border p-2" /></label>
        {resolution !== "NEEDS_CLARIFICATION" && !note.trim() && <p className="text-sm text-amber-800">{t.required}</p>}
        <button disabled={confirming || (resolution !== "NEEDS_CLARIFICATION" && (!note.trim() || keepUnavailable))} onClick={() => setConfirming(true)} className={feedbackPrimary}>{t.apply}</button>
          {confirming && <FeedbackConfirmation label={t.confirm} onCancel={() => setConfirming(false)}><p className="font-semibold">{t.choices[resolution]}</p><p className="text-sm">{t.confirmHelp}</p><div className="flex flex-wrap justify-end gap-2"><button data-confirm-cancel className={feedbackAction} onClick={() => setConfirming(false)}>{tr.common.cancel}</button><button onClick={() => void apply()} className={resolution === "NEEDS_CLARIFICATION" ? feedbackPrimary : feedbackDestructive}>{t.confirm}</button></div></FeedbackConfirmation>}
      </fieldset>}
      {state?.case_id && <section aria-label={t.history} className="space-y-3 border-t pt-3"><h3>{t.history}</h3>
        {historyLoading && <p role="status">{tr.common.loading}</p>}
        {historyError && <p role="alert">{t.error} <button onClick={() => setHistoryRefresh((r) => r + 1)}>{tr.common.retry}</button></p>}
        {events.map((event) => <div key={event.id} className="rounded border p-3 text-sm"><strong>{t.choices[event.resolution]}</strong><p>{t.reviewer}: {event.reviewer_id}</p><p>{t.time}: {new Date(event.decided_at).toLocaleString()}</p><p>{event.review_note ?? t.noNote}</p>
          <details><summary>{tr.contradictions.details}</summary>{event.snapshot.feedback.map((feedback) => <p key={feedback.id} className="whitespace-pre-wrap">{feedback.content}</p>)}</details>
        </div>)}
        <div className="flex gap-3"><button disabled={historyPage <= 1} onClick={() => setHistoryPage((p) => p - 1)}>{tr.common.previous}</button><span>{tr.feedbackFilters.page(historyPage, Math.max(1, Math.ceil(historyTotal / 20)), historyTotal)}</span><button disabled={historyPage * 20 >= historyTotal} onClick={() => setHistoryPage((p) => p + 1)}>{tr.common.next}</button></div>
      </section>}
    </section>
  </FeedbackSection>;
}
