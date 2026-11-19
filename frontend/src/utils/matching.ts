import type { BackendScore, MatchingProposalDto, MatchingSummary } from "../types/matching";

export function formatMatchingScore(value: BackendScore | undefined, lang: "VI" | "EN"): string {
  if (value === null || value === undefined || String(value).trim() === "") return "N/A";
  const score = Number(value);
  if (!Number.isFinite(score) || score < 0 || score > 1) return "N/A";
  // Presentation only: never compute a new score, confidence band or decision.
  return new Intl.NumberFormat(lang === "VI" ? "vi-VN" : "en-US", { style: "percent", maximumFractionDigits: 1 }).format(score);
}
export function candidateTitle(row: MatchingProposalDto, id: string | null, fallback: string): string {
  if (!id) return fallback;
  const frame = row.matching_snapshot.candidate_scores?.find((pair) => pair.need_id === id)?.candidate_frame;
  return frame?.source?.split("\n")[0] || fallback;
}
export function matchingReason(reason: string, labels: Record<string, string>, fallback: string, dimensions: Record<string, string> = {}): string {
  const [key, ...details] = reason.split(":");
  const label = labels[key];
  if (!label) return fallback;
  const detail = details.join(":");
  return detail ? `${label}: ${dimensions[detail] ?? detail}` : label;
}
export function readMatchingSummary(output: Record<string, unknown> | null): MatchingSummary | null {
  const data = output?.matching_summary;
  if (!data || typeof data !== "object") return null;
  const count = (key: string) => {
    const value = (data as Record<string, unknown>)[key];
    return typeof value === "number" && Number.isInteger(value) && value >= 0 ? value : null;
  };
  return {
    processed_feedback_count: count("processed_feedback_count"), pending_proposal_count: count("pending_proposal_count"),
    pending_feedback_count: count("pending_feedback_count"), linked_existing_feedback_count: count("linked_existing_feedback_count"),
    created_need_count: count("created_need_count"), no_need_feedback_count: count("no_need_feedback_count"),
  };
}
export function formatMatchingDate(value: string | null | undefined, lang: "VI" | "EN"): string {
  if (!value || Number.isNaN(new Date(value).getTime())) return "—";
  return new Intl.DateTimeFormat(lang === "VI" ? "vi-VN" : "en-US", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}
