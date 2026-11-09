import { Link } from "react-router";
import { useLanguage } from "../i18n/LanguageContext";

export function RouteState({ loading = false, message, onRetry, backTo = "/dashboard" }: {
  loading?: boolean;
  message?: string;
  onRetry?: () => void;
  backTo?: string;
}) {
  const { tr } = useLanguage();
  return <div className="flex min-h-64 flex-1 flex-col items-center justify-center gap-3 p-6" role={loading ? "status" : "alert"}>
    {loading && <span className="h-6 w-6 animate-spin rounded-full border-2 border-blue-800 border-t-transparent" />}
    <p className="max-w-lg text-center text-sm text-slate-600">{loading ? tr.common.loading : message ?? tr.routing.notFound}</p>
    {!loading && <div className="flex gap-3">
      {onRetry && <button onClick={onRetry} className="rounded-md border px-3 py-2 text-sm">{tr.common.retry}</button>}
      <Link to={backTo} className="rounded-md border px-3 py-2 text-sm text-blue-800">{tr.routing.back}</Link>
    </div>}
  </div>;
}
