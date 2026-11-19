import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { needPath, projectPath } from "../../utils/routing";
import { candidateTitle, formatMatchingDate, formatMatchingScore, matchingReason } from "../../utils/matching";
import { getConfidenceDisplay } from "../../utils/confidence";
import type { MatchingProposalDto } from "../../types/matching";
import { useLanguage } from "../i18n/LanguageContext";

const box = "rounded-xl border border-slate-200 bg-white p-4 space-y-3";

export function MatchingProposalDetail({ row, actions }: { row: MatchingProposalDto; actions?: ReactNode }) {
  const [feedbackExpanded, setFeedbackExpanded] = useState(false);
  const { tr, lang } = useLanguage();
  const m = tr.matching;
  const snapshot = row.matching_snapshot;
  const evaluation = snapshot.evaluation;
  const policy = evaluation?.policy;
  const frame = evaluation?.query_frame;
  const confidence = getConfidenceDisplay(snapshot.llm_candidate?.confidence);
  const decision = (value: string | undefined) => m.decisions[value as keyof typeof m.decisions] ?? m.unknown;
  const reason = (value: string) => matchingReason(value, m.reasons, m.unknown, m.dimensions);
  const feedbackSource = snapshot.feedback?.source;
  const source = feedbackSource ? m.sources[feedbackSource.toUpperCase().replaceAll(" ", "_") as keyof typeof m.sources] ?? feedbackSource : m.unavailableValue;
  const need = (id: string | null) => id
    ? <Link className="text-blue-800 underline break-words" to={needPath(row.project_id, id)}>{candidateTitle(row, id, m.unavailableValue)}{candidateTitle(row, id, "") === "" && <code className="ml-2 text-[10px] break-all">{id}</code>}</Link>
    : <span>{tr.common.none}</span>;
  return <div className="space-y-4" data-testid="matching-explanation">
    <section className={box}>
      <h3 className="font-semibold">{m.sourceFeedback}</h3>
      <p className={`whitespace-pre-wrap break-words text-sm ${feedbackExpanded ? "" : "line-clamp-4"}`}>{snapshot.feedback?.content ?? m.unavailableValue}</p>
      <button type="button" aria-expanded={feedbackExpanded} onClick={() => setFeedbackExpanded((value) => !value)} className="text-xs text-blue-800 underline">{feedbackExpanded ? m.collapseFeedback : m.expandFeedback}</button>
      <p className="text-xs text-slate-500">{source} · {formatMatchingDate(snapshot.feedback?.feedback_date, lang)}</p>
      <p className="text-xs text-slate-500">{m.snapshot}</p>
    </section>
    <div className="grid gap-3 sm:grid-cols-2">
      <section className={box} data-testid="backend-matching-score"><h3 className="text-sm font-semibold">{m.score}</h3>
        <p className="text-xl font-semibold text-blue-900">{formatMatchingScore(row.matching_score, lang)}</p>
        <p className="text-xs text-slate-500">{m.scoreNote}</p>
        {row.matching_score == null && <p className="text-xs text-slate-500">{evaluation?.algorithm_version && snapshot.candidate_scores?.length === 0 ? m.noCandidatesScore : m.legacyScore}</p>}
      </section>
      <section className={box} data-testid="matching-ai-confidence"><h3 className="text-sm font-semibold">{m.confidence}</h3>
        <p className="text-xl font-semibold">{confidence.percentage === null ? "N/A" : `${confidence.percentage}% · ${tr.common[confidence.level.toLowerCase() as "high" | "medium" | "low"]}`}</p>
        <p className="text-xs text-slate-500">{m.confidenceNote}</p>
      </section>
    </div>
    <section className="rounded-lg bg-slate-50 p-3 text-sm">
      <p className="font-medium text-slate-500">{m.reason}</p><p>{reason(row.reason)}</p>
      <p className="mt-2 text-xs">{m.decision}: {decision(row.match_decision)}</p>
      <p className="mt-1 text-xs">{m.backendNeed}: {need(row.proposed_need_id)}</p>
    </section>
    {actions}
    {row.resolution && <section className="space-y-2 rounded-lg border border-green-200 bg-green-50 p-3 text-xs text-slate-700" data-testid="matching-resolution-result">
      <p className="font-semibold">{m.resolution}: {m.resolutions[row.resolution]}</p>
      <p>{m.resolvedAt}: {formatMatchingDate(row.resolved_at, lang)}</p>
      {row.reviewed_by_id && <p>{m.reviewer}: <code className="break-all">{row.reviewed_by_id}</code></p>}
      <p className="whitespace-pre-wrap break-words">{m.reviewNote}: {row.review_note?.trim() ? row.review_note : m.noNote}</p>
      {row.final_need_id && <Link to={needPath(row.project_id, row.final_need_id)} className="inline-block text-sm font-medium text-blue-800 underline">{String((row.resolution_snapshot?.need as { title?: string } | undefined)?.title ?? row.resolution_snapshot?.title ?? m.suggestedNeed)}</Link>}
    </section>}
    <details className="rounded-xl border border-slate-200 bg-slate-50 p-4" data-testid="matching-analysis-details">
      <summary className="cursor-pointer text-sm font-semibold text-blue-900">{m.analysisDetails}</summary>
      <div className="mt-4 space-y-4">
    <section className={box}>
      <dl className="space-y-3 text-sm">
        <div><dt className="text-slate-500">{m.decision}</dt><dd className="font-medium">{decision(row.match_decision)}</dd></div>
        <div><dt className="text-slate-500">{m.rawDecision}</dt><dd>{decision(evaluation?.decision)}</dd></div>
        <div><dt className="text-slate-500">{m.reason}</dt><dd>{reason(row.reason)}</dd></div>
        <div><dt className="text-slate-500">{m.backendNeed}</dt><dd>{need(row.proposed_need_id)}</dd></div>
        <div><dt className="text-slate-500">{m.llmNeed}</dt><dd>{need(row.llm_proposed_need_id)}</dd></div>
      </dl>
      {snapshot.llm_candidate && <details><summary className="cursor-pointer text-sm text-blue-800">{m.aiDraft}</summary>
        <p className="mt-2 font-medium break-words">{snapshot.llm_candidate.title}</p><p className="whitespace-pre-wrap text-sm break-words">{snapshot.llm_candidate.description}</p>
      </details>}
    </section>
    <section className={box}>
      <h3 className="font-semibold">{m.ranking}</h3>
      {!snapshot.candidate_scores?.length && <p className="text-sm text-slate-500">{m.noRanking}</p>}
      {snapshot.candidate_scores?.map((pair, index) => <article key={pair.need_id} className="rounded-lg border border-slate-200 p-3 space-y-2">
        <div className="flex flex-wrap justify-between gap-2 text-sm"><span>{m.rank} {index + 1} · {need(pair.need_id)}</span><strong>{formatMatchingScore(pair.score, lang)}</strong></div>
        <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-3">
          {Object.entries(m.components).map(([key, label]) => <div key={key}><span className="text-slate-500">{label}</span><p>{formatMatchingScore(pair.components?.[key], lang)}</p></div>)}
        </div>
        {pair.candidate_frame && <details className="text-xs"><summary className="cursor-pointer text-blue-800">{m.candidateSnapshot}</summary>
          <p className="mt-2 whitespace-pre-wrap break-words">{pair.candidate_frame.source ?? m.unavailableValue}</p>
          <dl className="mt-2 grid gap-2 sm:grid-cols-2">{([ ["objects", "object"], ["actions", "action"], ["goals", "goal"], ["contexts", "context"] ] as const).map(([key, label]) => <div key={key}><dt className="text-slate-500">{m.components[label]}</dt><dd>{pair.candidate_frame?.[key]?.map((atom) => `“${atom.quote}”`).join(" · ") || m.unknown}</dd></div>)}</dl>
        </details>}
        {!!pair.exclusions?.length && <div className="rounded border border-amber-200 bg-amber-50 p-2 text-xs"><p className="font-medium">{m.veto}</p>
          <ul className="list-disc pl-4">{pair.exclusions.map((value) => <li key={value}>{reason(value)}</li>)}</ul>
          <p>{m.weightedScore}: {formatMatchingScore(pair.weighted_score, lang)}</p>
        </div>}
        {!!pair.review_reasons?.length && <div className="text-xs"><p className="font-medium">{m.uncertainty}</p><ul className="list-disc pl-4">{pair.review_reasons.map((value) => <li key={value}>{reason(value)}</li>)}</ul></div>}
      </article>)}
    </section>
    <section className={box}>
      <h3 className="font-semibold">{m.semantic}</h3><p className="text-xs text-slate-500">{m.normalizedQuotes}</p>
      <dl className="grid gap-3 text-sm sm:grid-cols-2">{([ ["objects", "object"], ["actions", "action"], ["goals", "goal"], ["contexts", "context"] ] as const).map(([key, label]) => <div key={key}><dt className="text-slate-500">{m.components[label]}</dt><dd>{frame?.[key]?.map((atom) => `“${atom.quote}”`).join(" · ") || m.unknown}</dd></div>)}</dl>
      <p className="text-sm">{m.polarity[frame?.polarity as keyof typeof m.polarity] ?? m.unknown}</p>
      {frame?.uncertainties?.map((value) => <p key={value} className="text-xs text-amber-800">{reason(value)}</p>)}
    </section>
    <details className={box}><summary className="cursor-pointer font-semibold">{m.policy}</summary>
      <p className="text-xs text-amber-800">{m.experimental}</p>
      <dl className="grid gap-2 text-xs sm:grid-cols-2">{[
        [m.algorithm, evaluation?.algorithm_version], [m.policyVersion, policy?.version],
        [m.matchThreshold, policy?.match_threshold], [m.reviewThreshold, policy?.review_threshold],
        [m.margin, policy?.minimum_margin], [m.candidateLimit, policy?.candidate_limit],
      ].map(([label, value]) => <div key={label}><dt className="text-slate-500">{label}</dt><dd className="break-all">{value ?? "—"}</dd></div>)}</dl>
    </details>
    <section className={`${box} text-xs text-slate-600`}>
      <p>{m.createdAt}: {formatMatchingDate(row.created_at, lang)}</p>
      <p>{m.run}: <code className="break-all">{row.analysis_run_id}</code></p>
      <Link to={projectPath(row.project_id, "analysis")} className="inline-block text-blue-800 underline">{m.history}</Link>

    </section>
      </div>
    </details>
  </div>;
}
