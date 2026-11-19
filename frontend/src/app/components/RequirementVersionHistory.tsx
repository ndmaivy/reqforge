import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { ApiError } from "../../services/api";
import { compareRequirementVersions, getRequirement, getRequirementVersion, listRequirementVersions } from "../../services/requirements";
import type { RequirementVersionComparisonDto, RequirementVersionDto } from "../../types/requirement";
import { getConfidenceDisplay } from "../../utils/confidence";
import { useLanguage } from "../i18n/LanguageContext";

type Labels = ReturnType<typeof useLanguage>["tr"];
const buttonStyle = "rounded-md border px-3 py-1.5 text-xs text-blue-800 disabled:opacity-40";
const fields = ["title", "description", "type", "source_type", "source_reference", "additional_context", "source_need_ids"];

export function versionError(error: unknown, labels: Labels["versions"], fallback: string) {
  if (error instanceof ApiError && error.status === 403) return labels.forbidden;
  if (error instanceof ApiError && error.status === 404) return labels.unavailable;
  return fallback;
}

function positiveInteger(value: string | null): number | null {
  if (!value || !/^\d+$/.test(value)) return null;
  const n = Number(value);
  return Number.isSafeInteger(n) && n > 0 ? n : null;
}

function fieldLabel(field: string, tr: Labels) {
  return (tr.versions.fields as Record<string, string>)[field] ?? tr.versions.unrecognized;
}

export function versionValue(field: string, value: unknown, tr: Labels): string {
  if (value === null || value === undefined) return "—";
  const review = tr.common.reviewHistory;
  const enums: Record<string, string> = {
    FUNCTIONAL: tr.requirements.typeFunctional, USABILITY: tr.requirements.typeUsability,
    INTERACTION: tr.requirements.typeInteraction, ACCESSIBILITY: tr.requirements.typeAccessibility,
    NON_FUNCTIONAL: tr.requirements.typeNonFunctional, AI_FROM_USER_NEED: review.aiFromUserNeed,
    MANUAL: review.manual, STAKEHOLDER: review.stakeholder, POLICY: review.policy,
    COMPLIANCE: review.compliance, EXISTING_SPECIFICATION: review.existingSpecification,
    TECHNICAL_CONSTRAINT: review.technicalConstraint, OTHER: tr.common.other,
  };
  if (field === "type" || field === "source_type") return enums[String(value)] ?? tr.versions.unrecognized;
  if (Array.isArray(value)) return value.length ? value.map(String).join("\n") : "—";
  return typeof value === "object" ? tr.versions.unrecognized : String(value);
}

export function RequirementVersionSnapshot({ snapshot }: { snapshot: Record<string, unknown> }) {
  const { tr } = useLanguage();
  return <dl className="space-y-3" data-testid="version-content">
    {fields.map((field) => <div key={field}>
      <dt className="text-xs font-semibold text-slate-500">{fieldLabel(field, tr)}</dt>
      <dd className="mt-1 whitespace-pre-wrap break-words text-sm leading-6 text-slate-800">{versionValue(field, snapshot[field], tr)}</dd>
    </div>)}
  </dl>;
}

function VersionProvenance({ version }: { version: RequirementVersionDto }) {
  const { tr, lang } = useLanguage();
  const v = tr.versions;
  const actors: Record<string, string> = { HUMAN: v.human, AI: v.ai, SYSTEM: v.system };
  const sources: Record<string, string> = { MANUAL_CREATE: v.manualCreate, AI_GENERATION: v.aiGeneration, HUMAN_EDIT: v.humanEdit, LEGACY_CAPTURE: v.legacyCapture };
  const recorded = new Date(version.recorded_at);
  return <div className="space-y-1.5 break-words text-xs text-slate-600">
    {version.change_kind === "LEGACY_CAPTURE" && <p className="rounded border border-amber-200 bg-amber-50 p-2 text-amber-900">{v.legacy}</p>}
    <p>{v.recordedAt}: {Number.isNaN(recorded.getTime()) ? "—" : new Intl.DateTimeFormat(lang === "VI" ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short" }).format(recorded)}</p>
    <p>{v.actor}: {actors[version.actor_type] ?? v.unrecognized} · {v.source}: {sources[version.change_kind] ?? v.unrecognized}</p>
    {version.actor_user_id && <p>{v.actorId}: <code className="break-all">{version.actor_user_id}</code></p>}
    {version.initiated_by_user_id && <p>{v.initiatorId}: <code className="break-all">{version.initiated_by_user_id}</code></p>}
    <p>{v.changed}: {version.changed_fields.length ? version.changed_fields.map((field) => fieldLabel(field, tr)).join(", ") : "—"}</p>
    {version.change_analysis_run_id && <p>{v.changeRun}: <code className="break-all">{version.change_analysis_run_id}</code></p>}
    {version.proposal_source_analysis_run_id && <p>{v.proposalRun}: <code className="break-all">{version.proposal_source_analysis_run_id}</code></p>}
    {version.change_note && <p className="whitespace-pre-wrap">{v.note}: {version.change_note}</p>}
  </div>;
}

/** All displayed snapshots/differences come from the scoped API; URL only selects records. */
export function RequirementVersionHistory({ projectId, requirementId, refreshToken }: {
  projectId: string; requirementId: string; refreshToken: string;
}) {
  const { tr } = useLanguage();
  const v = tr.versions;
  const [params, setParams] = useSearchParams();
  const page = positiveInteger(params.get("versions_page")) ?? 1;
  const selected = positiveInteger(params.get("version"));
  const from = positiveInteger(params.get("from_version"));
  const to = positiveInteger(params.get("to_version"));
  const [rows, setRows] = useState<RequirementVersionDto[]>([]);
  const [total, setTotal] = useState(0);
  const [head, setHead] = useState<number | null>(null);
  const [historyStatus, setHistoryStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [detail, setDetail] = useState<RequirementVersionDto | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [comparison, setComparison] = useState<RequirementVersionComparisonDto | null>(null);
  const [compareError, setCompareError] = useState<string | null>(null);
  const [compareLoading, setCompareLoading] = useState(false);
  const [fromInput, setFromInput] = useState(from ? String(from) : "");
  const [toInput, setToInput] = useState(to ? String(to) : "");
  const [retry, setRetry] = useState(0);
  const pages = Math.max(1, Math.ceil(total / 20));
  const scope = `${projectId}/${requirementId}`;
  const detailHeading = useRef<HTMLHeadingElement>(null);
  const snapshotConfidence = getConfidenceDisplay(
    typeof detail?.content_snapshot.confidence === "number" || typeof detail?.content_snapshot.confidence === "string"
      ? detail.content_snapshot.confidence : null,
  );

  useEffect(() => {
    if (!detail && !detailError) return;
    detailHeading.current?.focus({ preventScroll: true });
    detailHeading.current?.scrollIntoView({ block: "nearest" });
  }, [detail, detailError]);

  const changeParams = (changes: Record<string, string | null>) => {
    setParams((current) => {
      const next = new URLSearchParams(current);
      Object.entries(changes).forEach(([key, value]) => value === null ? next.delete(key) : next.set(key, value));
      return next;
    });
  };
  useEffect(() => { setFromInput(from ? String(from) : ""); setToInput(to ? String(to) : ""); }, [from, to]);

  useEffect(() => {
    let active = true;
    setLoading(true); setError(null); setRows([]);
    void Promise.all([listRequirementVersions(projectId, requirementId, page), getRequirement(projectId, requirementId)])
      .then(([list, requirement]) => {
        if (!active) return;
        setRows(list.data); setTotal(list.meta.total);
        setHead(requirement.current_version_number ?? null);
        setHistoryStatus(requirement.version_history_status ?? "NOT_RECORDED");
      }).catch((failure) => { if (active) setError(versionError(failure, v, v.error)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [scope, page, refreshToken, retry, v]);

  useEffect(() => {
    let active = true;
    setDetail(null); setDetailError(null); setDetailLoading(selected !== null);
    if (selected !== null) void getRequirementVersion(projectId, requirementId, selected)
      .then((data) => { if (active) setDetail(data); })
      .catch((failure) => { if (active) setDetailError(versionError(failure, v, v.detailError)); })
      .finally(() => { if (active) setDetailLoading(false); });
    return () => { active = false; };
  }, [scope, selected, retry, v]);

  useEffect(() => {
    let active = true;
    setComparison(null); setCompareError(null); setCompareLoading(from !== null && to !== null);
    if (from !== null && to !== null) void compareRequirementVersions(projectId, requirementId, from, to)
      .then((data) => { if (active) setComparison(data); })
      .catch((failure) => { if (active) setCompareError(versionError(failure, v, v.compareError)); })
      .finally(() => { if (active) setCompareLoading(false); });
    return () => { active = false; };
  }, [scope, from, to, retry, v]);

  const failureBox = (message: string) => <div role="alert" className="rounded border border-red-200 bg-red-50 p-3 text-xs text-red-800">
    <p>{message}</p><button type="button" className={buttonStyle + " mt-2"} onClick={() => setRetry((n) => n + 1)}>{tr.common.retry}</button>
  </div>;
  return <section aria-label={v.title} data-testid="version-history" className="mt-4 rounded-lg border bg-white p-4" style={{ borderColor: "var(--border)" }}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="text-sm font-semibold text-slate-800">{v.title}</h3>
      <button type="button" onClick={() => setRetry((n) => n + 1)} className={buttonStyle}>{v.refresh}</button>
    </div>
    <p className="my-2 text-xs leading-5 text-slate-500">{v.intro}</p>
    {loading ? <p role="status" className="py-3 text-xs text-slate-500">{v.loading}</p> : error ? failureBox(error) : <>
      {historyStatus === "INCONSISTENT" && <p role="alert" className="my-2 text-xs text-amber-800">{v.inconsistent}</p>}
      {!rows.length && <p className="py-3 text-xs text-slate-500">{page === 1 ? v.empty : v.unavailable}</p>}
      <ol className="space-y-3">
        {rows.map((version) => <li key={version.id} className="rounded-lg border p-3" data-testid={`version-${version.version_number}`}>
          <div className="mb-2 flex flex-wrap justify-between gap-2">
            <strong className="text-sm text-slate-800">{v.version(version.version_number)}</strong>
            {historyStatus === "RECORDED" && version.version_number === head && <span className="rounded bg-blue-50 px-2 py-1 text-xs text-blue-800">{v.current}</span>}
          </div>
          <VersionProvenance version={version} />
          <button type="button" className={buttonStyle + " mt-3"} aria-label={`${v.open}: ${v.version(version.version_number)}`} onClick={() => changeParams({ version: String(version.version_number) })}>{v.open}</button>
        </li>)}
      </ol>
      {total > 20 && <div className="mt-3 flex items-center justify-between gap-2 text-xs text-slate-500">
        <span>{v.page(page, pages)}</span><div className="flex gap-2">
          <button aria-label={v.previous} disabled={page <= 1} onClick={() => changeParams({ versions_page: String(page - 1) })} className={buttonStyle}>{tr.common.previous}</button>
          <button aria-label={v.next} disabled={page >= pages} onClick={() => changeParams({ versions_page: String(page + 1) })} className={buttonStyle}>{tr.common.next}</button>
        </div>
      </div>}
    </>}

    {selected !== null && <div className="mt-4 rounded-lg border border-blue-200 bg-blue-50/30 p-3" data-testid="version-detail">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h4 ref={detailHeading} tabIndex={-1} className="text-sm font-semibold">{v.snapshot} · {v.version(selected)}</h4>
        <button className={buttonStyle} onClick={() => changeParams({ version: null })}>{v.close}</button>
      </div>
      <p className="mb-3 text-xs text-slate-500">{v.immutable}</p>
      {detailLoading ? <p role="status" className="text-xs">{v.loading}</p> : detailError ? failureBox(detailError) : detail && <>
        <VersionProvenance version={detail} />
        <div className="mt-4"><RequirementVersionSnapshot snapshot={detail.content_snapshot} /></div>
        <p className="mt-3 text-xs text-slate-500" title={v.confidenceHelp}>{v.originalConfidence}: {snapshotConfidence.percentage === null ? "N/A" : `${snapshotConfidence.percentage}%`}</p>
        <p className="mt-1 text-xs text-slate-500">{v.confidenceHelp}</p>
      </>}
    </div>}

    <form className="mt-4 border-t pt-4" onSubmit={(event) => {
      event.preventDefault();
      const a = positiveInteger(fromInput), b = positiveInteger(toInput);
      if (!a || !b) { setCompareError(v.invalidVersions); return; }
      if (a === from && b === to) setRetry((n) => n + 1);
      else changeParams({ from_version: String(a), to_version: String(b) });
    }}>
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-xs text-slate-600">{v.from}<input type="number" min="1" step="1" value={fromInput} onChange={(e) => setFromInput(e.target.value)} aria-label={v.from} className="mt-1 block w-28 rounded border p-2" required /></label>
        <label className="text-xs text-slate-600">{v.to}<input type="number" min="1" step="1" value={toInput} onChange={(e) => setToInput(e.target.value)} aria-label={v.to} className="mt-1 block w-28 rounded border p-2" required /></label>
        <button type="submit" className={buttonStyle} disabled={compareLoading}>{v.compare}</button>
      </div>
    </form>
    {compareLoading ? <p role="status" className="mt-3 text-xs">{v.loading}</p> : compareError ? <div className="mt-3">{failureBox(compareError)}</div> : comparison && <div data-testid="version-comparison" className="mt-4 space-y-3">
      <h4 className="text-xs font-semibold">{v.version(comparison.from_version)} → {v.version(comparison.to_version)}</h4>
      {!comparison.differences.length && <p className="text-xs text-slate-500">{v.noDifferences}</p>}
      {comparison.differences.map((diff) => <div key={diff.field} className="rounded border border-blue-200 p-3">
        <h5 className="mb-2 text-xs font-semibold text-blue-900">{fieldLabel(diff.field, tr)}</h5>
        <div className="grid gap-3 md:grid-cols-2">
          <div className="min-w-0 rounded bg-slate-50 p-2"><p className="text-xs font-semibold text-slate-500">{v.before}</p><p className="whitespace-pre-wrap break-words text-sm leading-6">{versionValue(diff.field, diff.before, tr)}</p></div>
          <div className="min-w-0 rounded bg-blue-50 p-2"><p className="text-xs font-semibold text-blue-800">{v.after}</p><p className="whitespace-pre-wrap break-words text-sm leading-6">{versionValue(diff.field, diff.after, tr)}</p></div>
        </div>
      </div>)}
    </div>}
  </section>;
}
