import { feedbackAction, feedbackDanger } from "./feedbackActions";
import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../services/api";
import { getFeedbackImportBatch, listFeedbackImportBatchMembers } from "../../services/feedback";
import type { FeedbackImportBatchDetailDto, FeedbackImportBatchDto, FeedbackImportBatchMemberDto } from "../../types/feedback";
import { useLanguage } from "../i18n/LanguageContext";

interface Props {
  projectId: string;
  batchId: string;
  refreshKey: number;
  canUndo: boolean;
  busy: boolean;
  onBack: () => void;
  onUndo: (batch: FeedbackImportBatchDto) => void;
}

export function FeedbackImportBatchDetail({ projectId, batchId, refreshKey, canUndo, busy, onBack, onUndo }: Props) {
  const { tr, lang } = useLanguage();
  const t = tr.imports;
  const [batch, setBatch] = useState<FeedbackImportBatchDetailDto | null>(null);
  const [members, setMembers] = useState<FeedbackImportBatchMemberDto[]>([]);
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const generation = useRef(0);
  const load = async () => {
    const ticket = ++generation.current;
    setLoading(true); setError("");
    try {
      const [metadata, rows] = await Promise.all([
        getFeedbackImportBatch(projectId, batchId),
        listFeedbackImportBatchMembers(projectId, batchId, page),
      ]);
      if (ticket !== generation.current) return;
      setBatch(metadata); setMembers(rows.data); setTotal(rows.meta.total);
    } catch (err) {
      if (ticket !== generation.current) return;
      setBatch(null); setMembers([]);
      setError(err instanceof ApiError && [403, 404].includes(err.status ?? 0) ? t.detailUnavailable : t.detailError);
    } finally { if (ticket === generation.current) setLoading(false); }
  };
  useEffect(() => { void load(); return () => { generation.current++; }; }, [projectId, batchId, page, refreshKey]);
  const date = (value: string) => new Date(value).toLocaleString(lang === "VI" ? "vi-VN" : "en-US");
  const button = feedbackAction;
  const statusLabels = { NEW: tr.status.New, ANALYZED: tr.status.Analyzed, ARCHIVED: tr.status.Archived };
  return (
    <section data-import-detail={batchId} className="space-y-4" aria-label={t.detailTitle}>
      <div className="flex flex-wrap gap-2">
        <button className={button} disabled={busy} onClick={onBack}>{t.back}</button>
        <button className={button} disabled={loading || busy} onClick={() => void load()}>{t.retryDetail}</button>
        {canUndo && batch?.status === "ACTIVE" && <button className={`${feedbackDanger} sm:ml-auto`} disabled={busy || loading} onClick={() => onUndo(batch)}>{t.undo}</button>}
      </div>
      {loading ? <p role="status">{tr.common.loading}</p> : error ? <p role="alert" className="rounded-md bg-red-50 p-3 text-sm text-red-800">{error}</p> : batch && <>
        <h3 className="text-lg font-semibold break-all">{batch.filename}</h3>
        <dl className="grid gap-3 rounded-lg border border-slate-200 p-4 text-sm sm:grid-cols-2">
          <div><dt className="text-slate-500">{t.importedAt}</dt><dd>{date(batch.created_at)}</dd></div>
          <div><dt className="text-slate-500">{tr.feedback.status}</dt><dd>{batch.status === "UNDONE" ? t.undone : t.imported}</dd></div>
          <div><dt className="text-slate-500">{t.importer}</dt><dd className="break-all">{batch.imported_by_id}</dd></div>
          <div><dt className="text-slate-500">{tr.feedback.total}</dt><dd>{t.count(batch.imported_count)}</dd></div>
          {batch.undone_at && <div className="sm:col-span-2"><dt className="text-slate-500">{t.undoer}</dt><dd className="break-all">{batch.undone_by_id} · {date(batch.undone_at)}</dd></div>}
        </dl>
        <p className="rounded-md bg-slate-50 p-3 text-sm text-slate-600">{batch.status === "UNDONE" ? t.undoneContent : t.liveContent}</p>
        <h4 className="font-semibold">{t.members}</h4>
        {!members.length && <p>{t.noMembers}</p>}
        <ol className="space-y-3" start={(page - 1) * 20 + 1}>
          {members.map((member, index) => <li key={member.feedback_id} data-import-member={member.feedback_id} className="rounded-lg border border-slate-200 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
              <span>#{(page - 1) * 20 + index + 1}</span>
              {member.feedback && <span>{statusLabels[member.feedback.status]}</span>}
            </div>
            {member.feedback ? <>
              <p className="mt-2 whitespace-pre-wrap break-words text-sm">{member.feedback.content}</p>
              <p className="mt-2 text-xs text-slate-500">{tr.feedback.source}: {member.feedback.source ? t.sourceLabels[member.feedback.source as keyof typeof t.sourceLabels] ?? member.feedback.source : t.unavailableValue}{member.feedback.feedback_date ? ` · ${tr.feedback.date}: ${date(member.feedback.feedback_date)}` : ""}</p>
            </> : <p className="mt-2 text-sm text-slate-500">{t.missingFeedback}</p>}
            <details className="mt-2 text-xs text-slate-500"><summary>{t.feedbackId}</summary><p className="break-all">{member.feedback_id}</p></details>
          </li>)}
        </ol>
        <nav aria-label={t.members} className="flex items-center justify-end gap-3">
          <button className={button} disabled={page <= 1 || busy} onClick={() => setPage(page - 1)}>{tr.common.previous}</button>
          <span>{page} / {Math.max(1, Math.ceil(total / 20))}</span>
          <button className={button} disabled={page * 20 >= total || busy} onClick={() => setPage(page + 1)}>{tr.common.next}</button>
        </nav>
      </>}
    </section>
  );
}
