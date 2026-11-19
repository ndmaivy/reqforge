import type { ReactNode } from "react";

/** Full-width workspace content; confirmations remain separate dialogs. */
export function FeedbackSection({ title, children }: { title: string; children: ReactNode }) {
  return <section className="min-w-0 space-y-4 rounded-xl border border-slate-200 bg-white p-4 sm:p-5">
    <h2 className="text-base font-semibold text-slate-900">{title}</h2>
    {children}
  </section>;
}
