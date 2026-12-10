import { feedbackAction, feedbackPrimary } from "./feedbackActions";
import { useEffect, useRef, useState } from "react";
import type { ImportConfirmationRequest, ImportPreviewDto } from "../../types/importPreview";
import type { FeedbackImportResult, FeedbackSourceLocation } from "../../types/feedback";
import { ApiError } from "../../services/api";
import { useLanguage } from "../i18n/LanguageContext";
import { Modal } from "./Modal";

export function FeedbackImportPreview({ onPreview, onConfirm, onClose, onImported, onOpenBatch, onCancel }: {
  onCancel?: (id: string) => Promise<void>;
  onPreview: (file: File, pdfOcr?: boolean) => Promise<ImportPreviewDto>;
  onConfirm: (request: ImportConfirmationRequest) => Promise<FeedbackImportResult>;
  onClose: () => void; onImported: (result: FeedbackImportResult) => void;
  onOpenBatch: (id: string) => void;
}) {
  const { tr, lang } = useLanguage(), t = tr.fileImport;
  const [file, setFile] = useState<File>(), [preview, setPreview] = useState<ImportPreviewDto>();
  const [draft, setDraft] = useState<Array<{ id: string; content: string; selected: boolean }>>([]);
  const [pdfOcr, setPdfOcr] = useState(false);
  const [busy, setBusy] = useState<"parse" | "save">(), [error, setError] = useState<string>();
  const [saved, setSaved] = useState<FeedbackImportResult>();
  const alive = useRef(true), inFlight = useRef(false);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const message = (error: unknown, phase: "parse" | "save" = "parse") => {
    if (!(error instanceof ApiError)) return t.error;
    if (error.status === 403) return t.forbidden;
    if (error.status === 404) return t.unavailable;
    if (error.status === 410) return t.expired;
    if (error.status === 409) return t.conflict;
    if (error.status === 413) return t.limit;
    if (error.status === 429) return t.busy;
    if (error.code === "IMPORT_PREVIEW_INVALID") return t.previewInvalid;
    if (error.status === 422 && phase === "save") return t.confirmInvalid;
    const reason = (error.details as { reason?: string })?.reason;
    if (reason === "PDF_OCR_REQUIRED") return t.ocr;
    if (reason === "OCR_UNAVAILABLE") return t.ocrUnavailable;
    if (reason === "OCR_LANGUAGES") return t.ocrLanguages;
    if (reason === "OCR_DISABLED") return t.ocrDisabled;
    if (reason === "OCR_TIMEOUT") return t.ocrTimeout;
    if (reason === "OCR_FAILED") return t.ocrFailed;
    if (reason === "OCR_NO_TEXT") return t.noText;
    if (reason === "PDF_ENCRYPTED") return t.encrypted;
    if (reason === "ACTIVE_CONTENT") return t.active;
    if (["NO_FEEDBACK", "PDF_NO_TEXT"].includes(reason ?? "")) return t.noText;
    if ((reason ?? "").endsWith("LIMIT") || reason === "FILE_SIZE") return t.limit;
    return error.status === 422 ? t.invalidFile : t.error;
  };
  const warning = (code: string) => code in t.warn ? t.warn[code as keyof typeof t.warn]
    : code.startsWith("PDF_COLUMNS_PAGE_") ? t.columnsPage(code.split("_").at(-1) ?? "") : code.startsWith("PDF_OCR_EMPTY_PAGE_") || code.startsWith("PDF_OCR_PAGE_") || code.startsWith("PDF_EMPTY_PAGE_") ? t.skippedPage(code.split("_").at(-1) ?? "") : t.genericWarning;
  const location = (value: FeedbackSourceLocation) => [value.format, ...(["page", "paragraph", "table", "row", "column", "sheet"] as const).filter((key) => value[key] != null).map((key) => `${t[key]} ${value[key]}`)].join(" · ");
  const globalWarningCodes = new Set(["PDF_BOUNDARIES_REVIEW", "PDF_READING_ORDER_REVIEW", "PDF_COLUMNS_REVIEW", "PDF_TABLE_REVIEW", "DOCX_BOUNDARIES_REVIEW", "PDF_PARAGRAPHS_REVIEW"]);
  const sharedWarnings = [...new Set([...(preview?.warnings ?? []), ...(preview?.rows.flatMap((row) => row.warnings.filter((code) => globalWarningCodes.has(code))) ?? [])])].filter((code, _index, all) => code !== "PDF_COLUMNS_REVIEW" || !all.some((value) => value.startsWith("PDF_COLUMNS_PAGE_")));
  const selected = draft.filter((row) => row.selected);
  const valid = selected.length > 0 && selected.every((row) => row.content.trim().length > 0 && row.content.length <= 20000);
  const parse = async () => {
    if (!file || inFlight.current) return;
    inFlight.current = true; setBusy("parse"); setError(undefined);
    try {
      const result = await onPreview(file, pdfOcr && /\.pdf$/i.test(file.name));
      if (!alive.current) return;
      setPreview(result); setDraft(result.rows.map((row) => ({ id: row.id, content: row.fields.content, selected: row.selected })));
    } catch (error) { if (alive.current) setError(message(error)); }
    finally { inFlight.current = false; if (alive.current) setBusy(undefined); }
  };
  const confirm = async () => {
    if (!preview || inFlight.current || !valid) return;
    inFlight.current = true; setBusy("save"); setError(undefined);
    const payload = { preview_token: preview.preview_token, original_rows: preview.rows,
      edits: selected.map((row) => ({ row_id: row.id, content: row.content })) };
    try {
      const result = await onConfirm(payload);
      if (alive.current) { setSaved(result); onImported(result); }
    } catch (error) { if (alive.current) setError(message(error, "save")); }
    finally { inFlight.current = false; if (alive.current) setBusy(undefined); }
  };
  const close = async () => {
    if (busy) return;
    if (preview?.document_id && !saved && onCancel) {
      setBusy("save");
      try { await onCancel(preview.document_id); }
      catch (err) { setError(message(err)); setBusy(undefined); return; }
      setBusy(undefined);
    }
    onClose();
  };
  return <Modal title={t.title} onClose={() => void close()} width="1000px" bodyClassName="flex min-h-0 flex-1 flex-col overflow-hidden">
    <section data-import-preview className="flex min-h-0 flex-1 flex-col">
      <div className="shrink-0 space-y-2 border-b border-slate-100 px-4 py-3 sm:px-5">
        {error && <p role="alert" className="rounded bg-red-50 p-2 text-sm text-red-800">{error}</p>}
        {!preview && !saved && <>
          <label className="block text-sm font-medium">{t.select}<input type="file" accept=".csv,.xlsx,.docx,.pdf" disabled={!!busy} className="mt-2 block w-full text-sm" onChange={(event) => {
            const value = event.target.files?.[0]; setError(undefined); setPdfOcr(false);
            if (value && !/\.(csv|xlsx|docx|pdf)$/i.test(value.name)) { setFile(undefined); setError(t.format); return; }
            setFile(value);
          }} /></label>
          {file && /\.pdf$/i.test(file.name) && <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={pdfOcr} disabled={!!busy} onChange={(event) => setPdfOcr(event.target.checked)} />
            {t.ocrOptIn}
          </label>}
          <button className={feedbackPrimary} disabled={!file || !!busy} onClick={() => void parse()}>{t.extract}</button>
        </>}
        {preview && !saved && <>
          <h3 className="text-sm font-semibold">{t.review}</h3><p className="break-words text-xs text-slate-500">{preview.filename}</p>
          <p className="text-xs text-slate-600">{t.help}</p>
          <p className="text-xs text-slate-500">{t.expiry}: {new Date(preview.expires_at).toLocaleString(lang === "VI" ? "vi-VN" : "en-US")}</p>
        </>}
        {busy && <p role="status" className="text-sm text-blue-900">{busy === "parse" ? t.parsing : t.saving}</p>}
      </div>
      <div data-import-preview-scroll className="min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain px-4 py-3 sm:px-5">
        {preview && !saved && <>
          {sharedWarnings.length > 0 && <details className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900" open>
            <summary className="cursor-pointer font-medium">{tr.feedbackWorkspace.warnings(sharedWarnings.length)}</summary>
            <ul className="mt-2 list-disc space-y-1 pl-4">{sharedWarnings.map((value) => <li key={value}>{warning(value)}</li>)}</ul>
          </details>}
          <fieldset disabled={!!busy} className="space-y-3">
            {draft.map((row, index) => <article key={row.id} className={`rounded-lg border p-3 ${row.selected ? "border-slate-200" : "border-slate-100 bg-slate-50 opacity-60"}`} data-import-preview-row={row.id}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <label className="flex items-center gap-2 text-sm font-medium"><input type="checkbox" checked={row.selected} onChange={(e) => setDraft((rows) => rows.map((item) => item.id === row.id ? { ...item, selected: e.target.checked } : item))} />{t.include} #{index + 1}</label>
                <p className="text-xs text-slate-500">{t.source}: {location(preview.rows[index].location)}</p>
              </div>
              {preview.rows[index].warnings.filter((value) => !sharedWarnings.includes(value)).map((value) => <p key={value} className="mt-2 rounded bg-amber-50 p-2 text-xs text-amber-900">{warning(value)}</p>)}
              <label className="mt-2 block text-xs text-slate-600">{t.content}<textarea aria-label={`${t.content} ${index + 1}`} rows={3} maxLength={20000} value={row.content} disabled={!row.selected} className="mt-1 w-full rounded border border-slate-300 p-2 text-sm text-slate-900" onChange={(e) => setDraft((rows) => rows.map((item) => item.id === row.id ? { ...item, content: e.target.value } : item))} /></label>
              <details className="mt-1 text-xs text-slate-500"><summary className="cursor-pointer">{t.original}</summary><p className="whitespace-pre-wrap break-words py-2">{preview.rows[index].fields.content}</p></details>
            </article>)}
          </fieldset>
        </>}
        {saved && <div data-import-confirmed className="space-y-3 py-3"><h3 className="font-semibold text-green-800">{t.done}</h3><p>{tr.feedback.importedSuccess(saved.imported_count)}</p>
          {saved.import_batch_id && <button className="rounded border p-2 text-sm" onClick={() => onOpenBatch(saved.import_batch_id!)}>{t.history}</button>}
        </div>}
      </div>
      <footer data-import-preview-footer className="shrink-0 border-t border-slate-200 bg-white px-4 py-3 sm:px-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="text-sm" aria-live="polite">{preview && !saved && <><p className="font-semibold">{t.selected(selected.length)}</p>{!valid && <p className="mt-1 text-xs text-amber-800">{selected.length ? t.invalid : t.empty}</p>}</>}</div>
          <div className="ml-auto flex items-center gap-2">
            <button className={feedbackAction} disabled={!!busy} onClick={() => void close()}>{saved ? tr.common.close : tr.common.cancel}</button>
            {preview && !saved && <button className={feedbackPrimary} disabled={!valid || !!busy} onClick={() => void confirm()}>{t.confirm}</button>}
          </div>
        </div>
      </footer>
    </section>
  </Modal>;
}
