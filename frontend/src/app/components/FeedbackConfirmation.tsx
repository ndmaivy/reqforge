import { useEffect, useRef, type ReactNode } from "react";

/** Trap focus only while a BA confirmation is open; preserve the underlying draft. */
export function FeedbackConfirmation({ label, children, onCancel }: {
  label: string; children: ReactNode; onCancel: () => void;
}) {
  const dialog = useRef<HTMLDivElement>(null);
  const cancel = useRef(onCancel);
  cancel.current = onCancel;
  useEffect(() => {
    const trigger = document.activeElement as HTMLElement | null;
    const buttons = dialog.current?.querySelectorAll<HTMLButtonElement>("button");
    (dialog.current?.querySelector<HTMLButtonElement>("[data-confirm-cancel]") ?? buttons?.[buttons.length - 1])?.focus();
    return () => { if (trigger?.isConnected) trigger.focus(); };
  }, []);
  return <div className="fixed inset-0 z-[70] flex items-center justify-center bg-slate-900/50 p-4">
    <div ref={dialog} role="alertdialog" aria-modal="true" aria-label={label} tabIndex={-1}
      className="max-h-[85dvh] w-full max-w-lg space-y-3 overflow-y-auto overscroll-contain rounded-xl bg-white p-5 shadow-xl"
      onKeyDown={(event) => {
        if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); cancel.current(); }
        if (event.key === "Tab") {
          const elements = [...event.currentTarget.querySelectorAll<HTMLButtonElement>("button:not(:disabled)")];
          const first = elements[0], last = elements.at(-1);
          if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
          else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
        }
      }}>
      {children}
    </div>
  </div>;
}
