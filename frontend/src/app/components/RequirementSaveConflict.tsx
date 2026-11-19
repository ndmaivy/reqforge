import { useEffect, useState } from "react";
import { getRequirement } from "../../services/requirements";
import type { RequirementDetailDto } from "../../types/requirement";
import { useLanguage } from "../i18n/LanguageContext";
import { RequirementVersionSnapshot, versionError } from "./RequirementVersionHistory";

/** A separate read-only fetch never replaces the editor's captured ETag or draft. */
export function RequirementSaveConflict({ status, projectId, requirementId }: {
  status: 412 | 428; projectId: string; requirementId: string;
}) {
  const { tr } = useLanguage();
  const [latest, setLatest] = useState<RequirementDetailDto | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!attempt) return;
    let active = true;
    setLoading(true); setError(null); setLatest(null);
    void getRequirement(projectId, requirementId)
      .then((data) => { if (active) setLatest(data); })
      .catch((failure) => { if (active) setError(versionError(failure, tr.versions, tr.versions.latestError)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [attempt, projectId, requirementId, tr]);
  return <div className="my-3 rounded border border-amber-300 bg-amber-50 p-3 text-xs" data-testid="save-conflict">
    <p role="alert" className="text-amber-900">{status === 428 ? tr.versions.missingPrecondition : tr.requirements.versionConflict}</p>
    <button type="button" className="my-2 rounded border bg-white px-3 py-2 text-blue-800 disabled:opacity-40" disabled={loading} onClick={() => setAttempt((n) => n + 1)}>{tr.versions.latest}</button>
    <p className="leading-5 text-slate-600">{tr.versions.latestHelp}</p>
    {loading && <p role="status">{tr.common.loading}</p>}
    {error && <p role="alert">{error}</p>}
    {latest && <details open className="mt-3 border-t pt-3" data-testid="latest-saved-content">
      <summary className="mb-3 cursor-pointer font-semibold">{tr.versions.latestTitle}{latest.current_version_number ? ` · ${tr.versions.version(latest.current_version_number)}` : ""}</summary>
      <RequirementVersionSnapshot snapshot={{ ...latest, source_need_ids: latest.needs.map((need) => need.id) }} />
    </details>}
  </div>;
}
