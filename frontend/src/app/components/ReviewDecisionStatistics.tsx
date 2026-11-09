import { useCallback, useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { getErrorMessage } from "../../services/api";
import { getReviewDecisionStatistics } from "../../services/reviewDecisionStatistics";
import type { ReviewDecisionStatistics, ReviewSubjectType } from "../../types/reviewDecisionStatistics";
import { useLanguage } from "../i18n/LanguageContext";

interface ReviewDecisionStatisticsProps {
  projectId: string;
}

const BAND_ORDER = ["LOW", "MEDIUM", "HIGH", "NULL"] as const;

export function ReviewDecisionStatistics({ projectId }: ReviewDecisionStatisticsProps) {
  const { lang, tr } = useLanguage();
  const copy = tr.reports.reviewStats;
  const [subjectType, setSubjectType] = useState<ReviewSubjectType>("USER_NEED");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [statistics, setStatistics] = useState<ReviewDecisionStatistics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retryIndex, setRetryIndex] = useState(0);

  const fetchStatistics = useCallback(async (signal: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const decidedFrom = fromDate ? `${fromDate}T00:00:00Z` : undefined;
      const decidedTo = toDate ? `${toDate}T23:59:59.999Z` : undefined;
      const result = await getReviewDecisionStatistics(projectId, {
        subjectType,
        decidedFrom,
        decidedTo,
      });
      if (!signal.aborted) setStatistics(result);
    } catch (requestError) {
      if (!signal.aborted) setError(getErrorMessage(requestError, copy.loadError));
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }, [projectId, subjectType, fromDate, toDate, retryIndex, copy.loadError]);

  useEffect(() => {
    const controller = new AbortController();
    void fetchStatistics(controller.signal);
    return () => controller.abort();
  }, [fetchStatistics]);

  const chartData = useMemo(() => {
    const buckets = statistics?.event_level.by_confidence ?? [];
    const byBand = new Map(buckets.map((bucket) => [bucket.band, bucket]));
    return BAND_ORDER.map((band) => {
      const bucket = byBand.get(band);
      return {
        band: copy.bands[band],
        accepted: bucket?.accepted_events ?? 0,
        rejected: bucket?.rejected_events ?? 0,
        reopened: bucket?.reopened_events ?? 0,
      };
    });
  }, [statistics, copy.bands]);

  const locale = lang === "VI" ? "vi-VN" : "en-GB";
  const formatRate = (value: number | null) => value === null
    ? copy.notAvailable
    : new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 1 }).format(value);
  const isEmpty = statistics !== null
    && statistics.event_level.total_events === 0
    && statistics.proposal_level.total_ai_proposals === 0;

  return (
    <section className="rounded-xl border bg-white p-5" style={{ borderColor: "var(--border)" }}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 style={{ color: "#0F172A", fontSize: "15px", fontWeight: 700 }}>{copy.title}</h2>
          <p className="mt-1 max-w-3xl" style={{ color: "#64748B", fontSize: "12px" }}>{copy.disclaimer}</p>
        </div>
        <label className="text-xs text-slate-600">
          {copy.subject}
          <select value={subjectType} onChange={(event) => setSubjectType(event.target.value as ReviewSubjectType)} className="ml-2 rounded-md border px-2 py-1.5">
            <option value="USER_NEED">{copy.userNeed}</option>
            <option value="REQUIREMENT">{copy.requirement}</option>
          </select>
        </label>
      </div>

      <div className="mt-4 flex flex-wrap items-end gap-3">
        <label className="text-xs text-slate-600">{copy.from}<input type="date" value={fromDate} onChange={(event) => setFromDate(event.target.value)} className="ml-2 rounded-md border px-2 py-1.5" /></label>
        <label className="text-xs text-slate-600">{copy.to}<input type="date" value={toDate} onChange={(event) => setToDate(event.target.value)} className="ml-2 rounded-md border px-2 py-1.5" /></label>
        <span className="text-xs text-slate-500">{copy.dateFilterNote}</span>
      </div>

      {loading ? (
        <div className="flex items-center justify-center py-12 text-sm text-slate-500"><span className="mr-2 h-4 w-4 animate-spin rounded-full border-2 border-blue-800 border-t-transparent" />{copy.loading}</div>
      ) : error ? (
        <div role="alert" className="mt-4 rounded-lg border border-red-200 bg-red-50 p-4">
          <p className="text-sm text-red-800">{error}</p>
          <button onClick={() => setRetryIndex((index) => index + 1)} className="mt-2 rounded-md px-3 py-1.5 text-xs text-white" style={{ background: "var(--primary)" }}>{copy.retry}</button>
        </div>
      ) : statistics ? (
        <>
          {isEmpty && <p className="mt-4 rounded-lg bg-slate-50 p-3 text-sm text-slate-600">{copy.empty}</p>}
          <p className="mt-4 text-xs text-slate-500">{copy.eventScope} · {copy.proposalScope}</p>
          <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label={copy.aiProposals} value={statistics.proposal_level.total_ai_proposals} />
            <StatCard label={copy.reviewed} value={statistics.proposal_level.reviewed_proposals} detail={`${copy.unreviewed}: ${statistics.proposal_level.proposals_without_recorded_review}`} />
            <StatCard label={copy.accepted} value={statistics.proposal_level.accepted_proposals} detail={`${copy.rejected}: ${statistics.proposal_level.rejected_proposals}`} />
            <StatCard label={copy.reopened} value={statistics.event_level.reopened_events} detail={`${copy.nullConfidence}: ${statistics.event_level.confidence_null_events}`} />
          </div>

          <div className="mt-4 grid gap-4 lg:grid-cols-2">
            <div className="rounded-lg border p-4" style={{ borderColor: "#E2E8F0" }}>
              <h3 className="text-sm font-semibold text-slate-800">{copy.eventChartTitle}</h3>
              <p className="mt-1 text-xs text-slate-500">{copy.eventAcceptance}: {formatRate(statistics.event_level.acceptance_rate)}</p>
              <div className="mt-3 h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData} margin={{ top: 8, right: 8, left: -18, bottom: 4 }}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="band" tick={{ fontSize: 11 }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Legend />
                    <Bar dataKey="accepted" name={copy.accepted} fill="#059669" />
                    <Bar dataKey="rejected" name={copy.rejected} fill="#DC2626" />
                    <Bar dataKey="reopened" name={copy.reopened} fill="#7C3AED" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
            <div className="rounded-lg border p-4" style={{ borderColor: "#E2E8F0" }}>
              <h3 className="text-sm font-semibold text-slate-800">{copy.proposalSummaryTitle}</h3>
              <p className="mt-1 text-xs text-slate-500">{copy.proposalConfidenceNote}</p>
              <p className="mt-1 text-xs text-slate-500">{copy.thresholdText(String(statistics.confidence_thresholds.low_below), String(statistics.confidence_thresholds.high_from))}</p>
              <div className="mt-3 overflow-x-auto">
                <table className="w-full min-w-[420px] text-left text-xs">
                  <thead className="text-slate-500"><tr><th className="border-b p-2">{copy.confidence}</th><th className="border-b p-2">{copy.proposals}</th><th className="border-b p-2">{copy.accepted}</th><th className="border-b p-2">{copy.rejected}</th><th className="border-b p-2">{copy.awaiting}</th></tr></thead>
                  <tbody className="text-slate-700">{statistics.proposal_level.by_first_review_confidence.map((bucket) => <tr key={bucket.band}><td className="border-b p-2">{copy.bands[bucket.band]}</td><td className="border-b p-2">{bucket.proposal_count}</td><td className="border-b p-2">{bucket.accepted_proposals}</td><td className="border-b p-2">{bucket.rejected_proposals}</td><td className="border-b p-2">{bucket.awaiting_review_proposals}</td></tr>)}</tbody>
                </table>
              </div>
              <dl className="mt-4 grid grid-cols-2 gap-3 text-xs">
                <Metric label={copy.reviewCoverage} value={formatRate(statistics.proposal_level.review_coverage)} />
                <Metric label={copy.proposalAcceptance} value={formatRate(statistics.proposal_level.acceptance_rate)} />
                <Metric label={copy.awaiting} value={statistics.proposal_level.awaiting_review_proposals} />
                <Metric label={copy.nonAi} value={statistics.proposal_level.non_ai_or_unattributed_current_entities} />
              </dl>
            </div>
          </div>
          <details className="mt-4 text-xs text-slate-500">
            <summary className="cursor-pointer font-medium">{copy.methodology}</summary>
            <ul className="mt-2 list-disc space-y-1 pl-5">{statistics.limitations.map((limitation) => <li key={limitation}>{limitation}</li>)}</ul>
          </details>
        </>
      ) : null}
    </section>
  );
}

function StatCard({ label, value, detail }: { label: string; value: number; detail?: string }) {
  return <div className="rounded-lg bg-slate-50 p-3"><p className="text-xs text-slate-500">{label}</p><p className="mt-1 text-xl font-semibold text-slate-800">{value}</p>{detail && <p className="mt-1 text-xs text-slate-500">{detail}</p>}</div>;
}

function Metric({ label, value }: { label: string; value: string | number }) {
  return <div><dt className="text-slate-500">{label}</dt><dd className="mt-1 font-semibold text-slate-800">{value}</dd></div>;
}
