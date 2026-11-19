import { useEffect, useId, useRef } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { useLanguage } from "../i18n/LanguageContext";

/** Viewport panel: its own scroll area, no fixed form footer over the mobile keyboard. */
export function MatchingReviewPanel({ children, busy, onClose, onRefresh }: {
  children: React.ReactNode; busy: boolean; onClose: () => void; onRefresh: () => void;
}) {
  const { tr } = useLanguage();
  const titleId = useId();
  const panel = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const handlers = useRef({ busy, onClose });
  handlers.current = { busy, onClose };
  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const appRoot = document.getElementById("root");
    const hidden = appRoot?.getAttribute("aria-hidden") ?? null;
    const inert = appRoot?.hasAttribute("inert") ?? false;
    const overflow = document.body.style.overflow;
    heading.current?.focus();
    appRoot?.setAttribute("inert", "");
    appRoot?.setAttribute("aria-hidden", "true");
    document.body.style.overflow = "hidden";
    const keyboard = (event: KeyboardEvent) => {
      // The nested confirmation owns Escape and focus until it closes.
      if (panel.current?.querySelector("[data-matching-confirmation]")) return;
      if (event.key === "Escape") {
        event.preventDefault();
        if (!handlers.current.busy) handlers.current.onClose();
      } else if (event.key === "Tab" && panel.current) {
        const focusable = [...panel.current.querySelectorAll<HTMLElement>(
          'button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),summary,[tabindex="0"]',
        )].filter((node) => {
          if (node.closest("[hidden]")) return false;
          // A nested summary is still hidden when any outer disclosure is closed.
          for (let parent = node.parentElement; parent; parent = parent.parentElement) {
            if (parent.tagName === "DETAILS" && !(parent as HTMLDetailsElement).open
              && node !== parent.querySelector(":scope > summary")) return false;
          }
          return true;
        });
        const first = focusable[0], last = focusable.at(-1);
        if (!first) { event.preventDefault(); heading.current?.focus(); }
        else if (event.shiftKey && (document.activeElement === first || document.activeElement === heading.current)) {
          event.preventDefault(); last?.focus();
        } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === heading.current || !panel.current.contains(document.activeElement))) {
          event.preventDefault(); first.focus();
        }
      }
    };
    document.addEventListener("keydown", keyboard, true);
    return () => {
      document.removeEventListener("keydown", keyboard, true);
      document.body.style.overflow = overflow;
      if (!inert) appRoot?.removeAttribute("inert");
      if (hidden === null) appRoot?.removeAttribute("aria-hidden"); else appRoot?.setAttribute("aria-hidden", hidden);
      if (previous?.isConnected && previous !== document.body) previous.focus();
      else document.querySelector<HTMLElement>("[data-matching-queue-heading]")?.focus();
    };
  }, []);
  return createPortal(<div className="fixed inset-0 z-50" data-testid="matching-panel-overlay">
    <div className="absolute inset-0 bg-slate-950/40" aria-hidden="true" data-testid="matching-panel-backdrop" onClick={() => { if (!busy) onClose(); }} />
    <aside ref={panel} role="dialog" aria-modal="true" aria-labelledby={titleId} data-testid="matching-review-panel"
      className="absolute inset-y-0 right-0 flex h-[100dvh] max-h-[100dvh] w-full flex-col overflow-hidden bg-white shadow-xl md:w-[min(800px,calc(100vw-32px))] md:border-l">
      <header className="flex shrink-0 items-center justify-between gap-3 border-b bg-white px-4 py-3 sm:px-5">
        <h2 id={titleId} ref={heading} tabIndex={-1} className="text-base font-semibold outline-none">{tr.matching.detail}</h2>
        <div className="flex items-center gap-2">
          <button type="button" disabled={busy} onClick={onRefresh} className="rounded border px-3 py-2 text-xs text-blue-800 disabled:opacity-50">{tr.matching.refresh}</button>
          <button type="button" aria-label={tr.matching.closePanel} disabled={busy} onClick={onClose} className="rounded p-2 text-slate-600 hover:bg-slate-100 disabled:opacity-50"><X size={19} /></button>
        </div>
      </header>
      <div data-testid="matching-panel-body" className="min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain px-4 pt-4 sm:px-5" style={{ paddingBottom: "max(1.5rem, env(safe-area-inset-bottom))" }}>{children}</div>
    </aside>
  </div>, document.body);
}
