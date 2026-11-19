import type { RequirementVersionDto } from "../src/types/requirement.ts";

export function versionFixture(version: number, requirementId: string, projectId: string): RequirementVersionDto {
  const run = "55555555-5555-4555-8555-555555555555";
  const user = "66666666-6666-4666-8666-666666666666";
  return {
    id: `cccccccc-cccc-4ccc-8ccc-${String(version).padStart(12, "0")}`,
    project_id: projectId, requirement_id: requirementId, version_number: version,
    snapshot_schema_version: "requirement_version_snapshot_v1", content_hash: "a".repeat(64),
    validation_fingerprint: "b".repeat(64), validation_fingerprint_version: "requirement_content_v1",
    content_snapshot: {
      title: `Nội dung tiêu đề V${version}`, description: `Mô tả đầy đủ V${version}\nDòng thứ hai có dấu.`,
      type: "FUNCTIONAL", source_type: "AI_FROM_USER_NEED", source_reference: null,
      additional_context: "Ngữ cảnh được ghi nhận", source_need_ids: ["33333333-3333-4333-8333-333333333333"],
      confidence: version === 1 ? "0.85" : null, generated_by: "AI", source_analysis_run_id: run,
    },
    change_kind: version === 1 ? "AI_GENERATION" : "HUMAN_EDIT",
    actor_type: version === 1 ? "AI" : "HUMAN", actor_user_id: version === 1 ? null : user,
    initiated_by_user_id: user, change_analysis_run_id: version === 1 ? run : null,
    proposal_source_analysis_run_id: run, changed_fields: version === 1 ? [] : ["title", "description"],
    change_note: null, recorded_at: "2026-11-10T04:00:00Z",
  };
}
