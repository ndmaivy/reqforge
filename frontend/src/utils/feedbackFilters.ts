import type { FeedbackListFilters } from "../types/feedback";

function localDay(value: string): Date {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) throw new Error("INVALID_DAY");
  const [year, month, day] = value.split("-").map(Number);
  const date = new Date(year, month - 1, day);
  if (year < 100) date.setFullYear(year);
  if (date.getFullYear() !== year || date.getMonth() !== month - 1 || date.getDate() !== day) throw new Error("INVALID_DAY");
  return date;
}

/** Browser-local calendar days; exclusive next midnight handles 23/25-hour DST days. */
export function ingestionWindow(from: string, to: string): Pick<FeedbackListFilters, "recorded_from" | "recorded_before"> {
  const start = from ? localDay(from) : null;
  const end = to ? localDay(to) : null;
  if (from && to && from > to) throw new Error("INVALID_RANGE");
  if (end) { end.setDate(end.getDate() + 1); end.setHours(0, 0, 0, 0); }
  return { recorded_from: start?.toISOString(), recorded_before: end?.toISOString() };
}
