import { useEffect, useState } from "react";
import { listConflictCases } from "../../services/conflictReviews";
import type { ConflictState } from "../../types/conflictReview";
import type { FeedbackContradictionDto } from "../../types/feedbackContradictions";
import { useLanguage } from "../i18n/LanguageContext";
import { FeedbackSection } from "./FeedbackSection";

export function ConflictCaseHistory({ projectId, onClose, onBack, onOpen }: {
  projectId: string; onClose: () => void; onBack: () => void; onOpen: (pair: FeedbackContradictionDto) => void;
}) {
  const { tr } = useLanguage(), t = tr.conflictReview;
  const [page, setPage] = useState(1), [refresh, setRefresh] = useState(0);
  const [result, setResult] = useState<{ scope: string; data?: Array<Pick<ConflictState, "case_id" | "status" | "latest_event">>; total?: number; error?: boolean }>();
  const scope = `${projectId}:${page}:${refresh}`;
  useEffect(() => {
    let active = true;
    listConflictCases(projectId, page).then((data) => {
      if (active) setResult({ scope, data: data.data, total: data.meta.total });
    }, () => { if (active) setResult({ scope, error: true }); });
    return () => { active = false; };
  }, [scope, projectId, page]);
  const current = result?.scope === scope ? result : undefined;
  return <FeedbackSection title={t.history}><section className="space-y-3 p-5">
    <button onClick={onBack}>{t.back}</button>
    {!current && <p role="status">{tr.common.loading}</p>}
    {current?.error && <div role="alert">{t.error}<button onClick={() => setRefresh((r) => r + 1)}>{tr.common.retry}</button></div>}
    {current?.data?.length === 0 && <p>{tr.common.reviewHistory.empty}</p>}
    {current?.data?.map((row) => <article key={row.case_id} className="space-y-2 rounded border p-3 text-sm">
      <strong>{t.statuses[row.status]}</strong>
      {row.latest_event && <><p>{t.choices[row.latest_event.resolution]}</p><p>{t.reviewer}: {row.latest_event.reviewer_id}</p><p>{new Date(row.latest_event.decided_at).toLocaleString()}</p><p>{row.latest_event.review_note ?? t.noNote}</p>
        <button onClick={() => onOpen(row.latest_event!.snapshot.pair)} className="text-blue-800 underline">{t.review}</button></>}
    </article>)}
    {current?.data && <div className="flex gap-3"><button disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>{tr.common.previous}</button><span>{tr.feedbackFilters.page(page, Math.max(1, Math.ceil((current.total ?? 0) / 20)), current.total ?? 0)}</span><button disabled={page * 20 >= (current.total ?? 0)} onClick={() => setPage((p) => p + 1)}>{tr.common.next}</button></div>}
  </section></FeedbackSection>;
}
