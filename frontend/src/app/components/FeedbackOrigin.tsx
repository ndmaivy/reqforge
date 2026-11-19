import type { FeedbackOriginDto } from "../../types/feedback";
import { useLanguage } from "../i18n/LanguageContext";

export function FeedbackOrigin({ origin, onOpenBatch, helpText }: {
  origin?: FeedbackOriginDto | null;
  helpText?: string;
  onOpenBatch: (batchId: string) => void;
}) {
  const { tr, lang } = useLanguage();
  const t = tr.imports;
  const batch = origin?.kind === "FILE_IMPORT" && origin.import_batch?.status === "ACTIVE"
    ? origin.import_batch : null;
  const label = batch ? t.originFile
    : origin?.kind === "MANUAL" ? t.originManual
    : origin?.kind === "PUBLIC_FORM" ? t.originPublic : t.originUnknown;
  return <section data-feedback-origin className="space-y-2 rounded-lg border border-slate-200 p-3" aria-label={t.originTitle}>
    <h3 className="text-xs font-semibold text-slate-500">{t.originTitle}</h3>
    <p className="text-sm font-medium">{label}</p>
    {batch && <>
      <dl className="space-y-2 text-xs">
        <div><dt className="text-slate-500">{t.filename}</dt><dd className="break-all">{batch.filename}</dd></div>
        <div><dt className="text-slate-500">{t.importedAt}</dt><dd>{new Date(batch.created_at).toLocaleString(lang === "VI" ? "vi-VN" : "en-US")}</dd></div>
        <div><dt className="text-slate-500">{t.importer}</dt><dd className="break-all">{batch.imported_by_id}</dd></div>
        {typeof origin?.batch_position === "number" && origin.batch_position > 0 && <div>
          <dt className="text-slate-500">{t.originPosition}</dt><dd>{origin.batch_position}</dd>
          <p className="mt-1 text-slate-500">{t.originPositionHelp}</p>
        </div>}
      </dl>
      <button onClick={() => onOpenBatch(batch.id)} className="text-left text-xs font-medium text-blue-800 underline">{t.originOpenBatch}</button>
      {origin?.location && <p className="text-xs text-slate-600">{tr.fileImport.source}: {origin.location.format} · {(["page", "paragraph", "table", "row", "column", "sheet"] as const).filter((key) => origin.location?.[key] != null).map((key) => `${tr.fileImport[key]} ${origin.location![key]}`).join(" · ")}</p>}
      {origin?.extracted_content != null && <details className="text-xs text-slate-500"><summary>{tr.fileImport.original}</summary><p className="whitespace-pre-wrap break-words">{origin.extracted_content}</p>{origin.was_edited && <p>{tr.fileImport.edited}</p>}</details>}
      <details className="text-xs text-slate-500"><summary>{t.batchId}</summary><p className="break-all">{batch.id}</p></details>
      <p className="text-xs text-slate-500">{helpText ?? t.originHelp}</p>
    </>}
  </section>;
}
