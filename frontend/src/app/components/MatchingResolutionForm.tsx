import { useEffect, useRef, useState } from "react";
import { getNeed, listNeeds } from "../../services/needs";
import type { MatchingProposalDto, MatchingResolution, MatchingResolveRequest } from "../../types/matching";
import type { UserNeedDto, UserNeedStatusDto } from "../../types/userNeed";
import { useLanguage } from "../i18n/LanguageContext";
import { Modal } from "./Modal";

export function MatchingResolutionForm({ row, busy, blocked, onSubmit }: {
  row: MatchingProposalDto; busy: boolean; blocked: boolean;
  onSubmit: (payload: MatchingResolveRequest) => Promise<boolean>;
}) {
  const { tr } = useLanguage();
  const m = tr.matching;
  const [action, setAction] = useState<MatchingResolution>(row.proposed_need_id || row.llm_proposed_need_id ? "LINK_EXISTING" : "CREATE_NEW");
  const [needId, setNeedId] = useState(row.proposed_need_id ?? row.llm_proposed_need_id ?? "");
  const [selectedNeed, setSelectedNeed] = useState<UserNeedDto | null>(null);
  const [needLoading, setNeedLoading] = useState(false);
  const [needError, setNeedError] = useState(false);
  const [choices, setChoices] = useState<UserNeedDto[]>([]);
  const [choicesLoading, setChoicesLoading] = useState(false);
  const [choicesError, setChoicesError] = useState(false);
  const [status, setStatus] = useState<UserNeedStatusDto>("CANDIDATE");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(1);
  const [currentTotal, setCurrentTotal] = useState<number | null>(null);
  const [otherTotal, setOtherTotal] = useState<number | null>(null);
  const statusTouched = useRef(false);
  const [retry, setRetry] = useState(0);
  const [title, setTitle] = useState(row.matching_snapshot.llm_candidate?.title ?? "");
  const [description, setDescription] = useState(row.matching_snapshot.llm_candidate?.description ?? "");
  const [note, setNote] = useState("");
  const [invalid, setInvalid] = useState(false);
  const [confirmation, setConfirmation] = useState<MatchingResolveRequest | null>(null);
  const submitting = useRef(false);
  const dialog = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!confirmation) return;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const element = dialog.current;
    element?.focus();
    const trap = (event: KeyboardEvent) => {
      if (event.key !== "Tab" || !element) return;
      const buttons = [...element.querySelectorAll<HTMLButtonElement>("button:not(:disabled)")];
      const first = buttons[0], last = buttons.at(-1);
      if (!first || (event.shiftKey && (document.activeElement === first || document.activeElement === element))) {
        event.preventDefault(); (last ?? element).focus();
      } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === element)) {
        event.preventDefault(); first.focus();
      }
    };
    element?.addEventListener("keydown", trap);
    return () => { element?.removeEventListener("keydown", trap); if (previous?.isConnected) previous.focus(); };
  }, [confirmation]);

  useEffect(() => {
    let cancelled = false;
    setSelectedNeed(null); setNeedError(false);
    if (action !== "LINK_EXISTING" || !needId) { setNeedLoading(false); return; }
    setNeedLoading(true);
    void getNeed(row.project_id, needId).then((need) => {
      if (cancelled) return;
      if (need.project_id !== row.project_id || !["CANDIDATE", "CONFIRMED"].includes(need.status)) setNeedError(true);
      else {
        setSelectedNeed(need);
        if (!statusTouched.current) { setStatus(need.status); setPage(1); }
      }
    }).catch(() => { if (!cancelled) setNeedError(true); }).finally(() => { if (!cancelled) setNeedLoading(false); });
    return () => { cancelled = true; };
  }, [row.project_id, action, needId, retry]);

  const otherStatus = status === "CANDIDATE" ? "CONFIRMED" : "CANDIDATE";
  useEffect(() => {
    let cancelled = false;
    if (action !== "LINK_EXISTING") return;
    setChoicesLoading(true); setChoicesError(false); setChoices([]); setCurrentTotal(null); setOtherTotal(null);
    const timer = setTimeout(() => {
      // The API accepts a single status. Read both counts instead of hiding Confirmed Needs
      // or pretending a locally filtered page is a complete eligible list.
      void Promise.all([
        listNeeds(row.project_id, page, 20, { status, search }),
        listNeeds(row.project_id, 1, 1, { status: otherStatus, search }),
      ]).then(([response, other]) => {
        if (cancelled) return;
        setChoices(response.data.filter((need) => need.project_id === row.project_id && ["CANDIDATE", "CONFIRMED"].includes(need.status)));
        const count = Math.max(1, Math.ceil(response.meta.total / response.meta.page_size));
        setCurrentTotal(response.meta.total); setOtherTotal(other.meta.total); setPages(count);
        if (page > count) setPage(count);
      }).catch(() => { if (!cancelled) setChoicesError(true); }).finally(() => { if (!cancelled) setChoicesLoading(false); });
    }, search ? 200 : 0);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [row.project_id, action, page, status, otherStatus, search, retry]);

  const disabled = busy || blocked;
  const hasTarget = !!needId && selectedNeed?.id === needId && !needLoading && !needError;
  const prepare = (event: React.FormEvent) => {
    event.preventDefault();
    if (disabled || submitting.current) return;
    if ((action === "NO_NEED" && !note.trim()) || (action === "LINK_EXISTING" && !hasTarget)
      || (action === "CREATE_NEW" && (!title.trim() || !description.trim()))) { setInvalid(true); return; }
    setInvalid(false);
    const common = { review_note: note.trim() || null };
    setConfirmation(action === "LINK_EXISTING" ? { ...common, resolution: action, need_id: selectedNeed!.id }
      : action === "CREATE_NEW" ? { ...common, resolution: action, title: title.trim(), description: description.trim() }
        : { resolution: action, review_note: note.trim() });
  };
  const commit = async () => {
    if (!confirmation || disabled || submitting.current) return;
    submitting.current = true;
    try { await onSubmit(confirmation); setConfirmation(null); }
    finally { submitting.current = false; }
  };
  const statusLabel = (value: string) => value === "CONFIRMED" ? tr.status.Confirmed : tr.status.Candidate;
  const switchStatus = (next: UserNeedStatusDto) => { statusTouched.current = true; setStatus(next); setPage(1); };

  return <section className="rounded-xl border border-blue-200 bg-blue-50/40 p-4" data-testid="matching-resolution">
    <h3 className="font-semibold text-blue-900">{m.baDecision}</h3>
    <p className="mt-1 text-xs text-slate-600">{m.resolveHelp}</p>
    <form onSubmit={prepare} noValidate className="mt-3 space-y-3">
      <fieldset disabled={disabled} className="space-y-3 disabled:opacity-60">
        <fieldset className="grid gap-2 sm:grid-cols-3">
          <legend className="mb-2 text-sm font-medium">{m.resolution}</legend>
          {Object.entries(m.resolutions).map(([value, label]) => <label key={value} className={`flex cursor-pointer items-start gap-2 rounded-lg border p-3 text-xs font-medium ${action === value ? "border-blue-600 bg-blue-100/60 text-blue-950" : "border-slate-200 bg-white text-slate-700"}`}>
            <input type="radio" name={`resolution-${row.id}`} value={value} checked={action === value} onChange={() => { setAction(value as MatchingResolution); setInvalid(false); }} className="mt-0.5 shrink-0" />
            <span>{label}</span>
          </label>)}
        </fieldset>
        {action === "LINK_EXISTING" && <fieldset className="min-w-0 space-y-3 rounded-lg border border-blue-200 bg-white p-3" data-testid="matching-need-picker">
          <legend className="px-1 text-sm font-semibold text-blue-900">{m.needPickerTitle}</legend>
          <p className="text-xs leading-5 text-slate-600">{m.needPickerHelp}</p>
          {row.matching_snapshot.candidate_scores?.length === 0 && <p className="rounded bg-slate-50 p-2 text-xs text-slate-600">{m.noHistoricalCandidates}</p>}
          <div className="grid gap-2 sm:grid-cols-2">
            <label className="text-xs">{m.needSearch}<input value={search} placeholder={m.needSearchPlaceholder} onChange={(event) => { setSearch(event.target.value); setPage(1); }} className="mt-1 block w-full rounded border p-2 text-sm" /></label>
            <fieldset className="text-xs" aria-label={m.needStatus}>
              <legend className="mb-1">{m.needStatus}</legend>
              <div className="flex flex-wrap gap-2">
                {(["CANDIDATE", "CONFIRMED"] as const).map((value) => <button type="button" key={value} aria-pressed={status === value} onClick={() => switchStatus(value)} className={`rounded border px-2 py-2 ${status === value ? "border-blue-600 bg-blue-50 font-semibold text-blue-900" : "bg-white text-slate-600"}`}>
                  {statusLabel(value)} ({status === value ? currentTotal ?? "—" : otherTotal ?? "—"})
                </button>)}
              </div>
            </fieldset>
          </div>
          <div className="flex justify-end"><button type="button" disabled={disabled || choicesLoading} onClick={() => setRetry((value) => value + 1)} className="text-xs text-blue-800 underline disabled:opacity-50">{m.refreshNeeds}</button></div>
          {choicesLoading && <p role="status" className="text-xs">{tr.common.loading}</p>}
          {choicesError && <div role="alert" className="text-xs text-red-700">{m.needsError} <button type="button" onClick={() => setRetry((value) => value + 1)} className="underline">{tr.common.retry}</button></div>}
          {!choicesLoading && !choicesError && !!choices.length && <fieldset className="max-h-48 space-y-2 overflow-y-auto overscroll-contain rounded border border-slate-200 p-2" aria-label={m.chooseNeed}>
            <legend className="sr-only">{m.chooseNeed}</legend>
            {choices.map((need) => <label key={need.id} className={`flex cursor-pointer items-start gap-2 rounded border p-2 text-sm ${needId === need.id ? "border-blue-600 bg-blue-50" : "border-transparent hover:bg-slate-50"}`}>
              <input type="radio" name={`target-${row.id}`} value={need.id} aria-label={`${m.chooseTarget}: ${need.title}`} checked={needId === need.id} onChange={() => setNeedId(need.id)} className="mt-1 shrink-0" />
              <span className="min-w-0 break-words"><span className="block font-medium">{need.title}</span><span className="mt-0.5 block text-xs text-slate-500">{statusLabel(need.status)}</span></span>
            </label>)}
          </fieldset>}
          {needLoading && <p role="status" className="text-xs">{tr.common.loading}</p>}
          {needError && <p role="alert" className="text-xs text-amber-800">{m.needUnavailable} <button type="button" onClick={() => setNeedId("")} className="underline">{m.clearTarget}</button></p>}
          {hasTarget && selectedNeed && <div className="rounded-lg border border-blue-200 bg-blue-50 p-2 text-xs" data-testid="matching-selected-target">
            <p className="text-slate-500">{m.selectedTarget}</p><p className="font-semibold">{selectedNeed.title}</p><p>{statusLabel(selectedNeed.status)}</p>
            <button type="button" onClick={() => setNeedId("")} className="mt-1 text-blue-800 underline">{m.clearTarget}</button>
          </div>}
          {!needId && <p className="text-xs text-amber-800">{m.selectTargetRequired}</p>}
          {!choicesLoading && !choicesError && choices.length === 0 && <div className="space-y-2 rounded-lg bg-slate-50 p-3 text-xs text-slate-600" data-testid="matching-empty-needs">
            <p>{(otherTotal ?? 0) > 0 ? m.noNeedsInStatus : search.trim() ? m.noNeedSearchResults : m.noCurrentEligibleNeeds}</p>
            {(otherTotal ?? 0) > 0 && <button type="button" onClick={() => switchStatus(otherStatus)} className="font-medium text-blue-800 underline">{m.showOtherStatus(statusLabel(otherStatus), otherTotal!)}</button>}
            {search.trim() && <button type="button" onClick={() => { setSearch(""); setPage(1); }} className="ml-2 text-blue-800 underline">{m.clearNeedSearch}</button>}
          </div>}
          <div className="flex items-center justify-between gap-2 text-xs"><button type="button" aria-label={`${m.chooseNeed}: ${tr.common.previous}`} disabled={page <= 1 || choicesLoading} onClick={() => setPage((value) => value - 1)}>{tr.common.previous}</button>
            <span>{m.page(page, pages)}</span><button type="button" aria-label={`${m.chooseNeed}: ${tr.common.next}`} disabled={page >= pages || choicesLoading} onClick={() => setPage((value) => value + 1)}>{tr.common.next}</button></div>
        </fieldset>}
        {action === "CREATE_NEW" && <>
          <p className="text-xs text-slate-600">{m.createNewHelp}</p>
          <label className="block text-sm">{tr.common.title}<input required maxLength={255} value={title} onChange={(event) => setTitle(event.target.value)} className="mt-1 block w-full rounded border bg-white p-2" /></label>
          <label className="block text-sm">{tr.common.description}<textarea required maxLength={20000} rows={4} value={description} onChange={(event) => setDescription(event.target.value)} className="mt-1 block w-full rounded border bg-white p-2" /></label>
        </>}
        {action === "NO_NEED" && <p className="rounded-lg border border-slate-200 bg-white p-3 text-xs leading-5">{m.noNeedHelp}</p>}
        <label className="block text-sm">{action === "NO_NEED" ? m.reviewNoteRequired : m.reviewNoteOptional}<textarea data-testid="matching-review-note" required={action === "NO_NEED"} aria-required={action === "NO_NEED"} aria-invalid={invalid && action === "NO_NEED" && !note.trim()} aria-describedby={invalid && action === "NO_NEED" && !note.trim() ? `matching-note-error-${row.id}` : undefined} maxLength={2000} rows={2} placeholder={m.noteHint} value={note} onChange={(event) => setNote(event.target.value)} className="mt-1 block w-full rounded border bg-white p-2" /></label>
        {invalid && <p id={`matching-note-error-${row.id}`} role="alert" className="text-sm text-red-700">{action === "NO_NEED" && !note.trim() ? m.noNeedNoteRequired : m.inputError}</p>}
        <button type="submit" disabled={disabled || (action === "LINK_EXISTING" && !hasTarget)} className="w-full rounded-md bg-blue-900 px-4 py-2.5 text-sm font-medium text-white disabled:opacity-50">{busy ? tr.common.saving : m.resolve}</button>
      </fieldset>
    </form>
    {confirmation && <Modal title={m.confirmTitle} onClose={() => { if (!busy && !submitting.current) setConfirmation(null); }}>
      <div ref={dialog} tabIndex={-1} data-matching-confirmation role="dialog" aria-modal="true" aria-label={m.confirmTitle} className="space-y-4 p-5 text-sm">
        <p>{m.confirmMessage}</p><p className="font-semibold">{m.resolutions[confirmation.resolution]}</p>
        {confirmation.resolution === "LINK_EXISTING" && <p>{selectedNeed?.title}</p>}
        {confirmation.resolution === "CREATE_NEW" && <><p>{confirmation.title}</p><p className="whitespace-pre-wrap">{confirmation.description}</p></>}
        <p className="whitespace-pre-wrap">{m.reviewNote}: {confirmation.review_note ?? m.noNote}</p><p className="text-xs text-slate-500">{m.resolveHelp}</p>
        <div className="flex justify-end gap-2"><button disabled={busy} onClick={() => setConfirmation(null)} className="rounded border px-3 py-2">{tr.common.cancel}</button>
          <button disabled={disabled} onClick={() => void commit()} className="rounded bg-blue-900 px-3 py-2 text-white disabled:opacity-50">{busy ? tr.common.saving : m.resolve}</button></div>
      </div>
    </Modal>}
  </section>;
}
