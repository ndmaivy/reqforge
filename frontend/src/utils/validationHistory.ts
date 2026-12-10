import type { AnalysisRunDto } from "../types/analysis";
import { requirementPath } from "./routing";
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export function validValidationId(value: string | null | undefined): value is string { return !!value && uuid.test(value); }
export function validationRequirementPath(projectId: string, requirementId: string, issueId?: string | null, runId?: string | null) {
  const params = new URLSearchParams();
  if (validValidationId(issueId)) params.set("validation_issue", issueId);
  if (validValidationId(runId)) params.set("validation_run", runId);
  return requirementPath(projectId, requirementId) + (params.size ? `?${params}` : "");
}
export function record(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null;
}
export function text(value: unknown): string | null { return typeof value === "string" && value.trim() ? value : null; }
export function validationSubject(run: AnalysisRunDto): string | null {
  const captured = text(run.input_snapshot?.requirement_id);
  if (run.analysis_type !== "REQUIREMENT_VALIDATION") return null;
  if (run.subject_requirement_id && captured && run.subject_requirement_id !== captured) return null;
  const id = run.subject_requirement_id || captured;
  return validValidationId(id) ? id : null;
}
export function belongsToRequirement(run: AnalysisRunDto, projectId: string, requirementId: string): boolean {
  const evaluated = record(record(run.input_snapshot?.context)?.requirement);
  const evaluatedId = text(evaluated?.id);
  return run.project_id === projectId && validationSubject(run) === requirementId && (!evaluatedId || evaluatedId === requirementId);
}
export interface ValidationGuidanceIssue {
  problematicText: string | null; reason: string | null; severity: string | null;
  suggestion: string | null; suggestedChange: string | null; suggestedRequirement: string | null;
}
export function validationSnapshot(run: AnalysisRunDto) {
  const output = record(run.output_json), context = record(run.input_snapshot?.context);
  const requirement = record(context?.requirement), version = record(run.input_snapshot?.requirement_version);
  const issues = Array.isArray(output?.issues) ? output.issues.map(value => {
    const issue = record(value);
    return { problematicText: text(issue?.problematic_text), reason: text(issue?.reason), severity: text(issue?.severity),
      suggestion: text(issue?.suggestion), suggestedChange: text(issue?.suggested_change), suggestedRequirement: text(issue?.suggested_requirement) } satisfies ValidationGuidanceIssue;
  }) : null;
  return { requirement, versionNumber: typeof version?.version_number === "number" ? version.version_number : null,
    issues, intent: text(output?.intent_preservation), evidence: text(output?.evidence_strength), priority: text(output?.review_priority) };
}
