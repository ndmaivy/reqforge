// Synthetic API fixtures only. No runtime/mock records are added to the application.
import type { MatchingProposalDto } from "../src/types/matching.ts";

export const PROPOSAL = "77777777-7777-4777-8777-777777777777";
export const SOURCE_FEEDBACK = "99999999-9999-4999-8999-999999999999";
export const CREATED_NEED = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
export const SECOND_NEED = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
export function matchingFixture(projectId: string, needId: string, runId: string): MatchingProposalDto {
  return {
    id: PROPOSAL, project_id: projectId, analysis_run_id: runId, feedback_id: SOURCE_FEEDBACK,
    signal_index: 0, llm_proposed_need_id: null, proposed_need_id: needId,
    match_decision: "NEEDS_REVIEW", matching_score: "0.7857143", reason: "llm_backend_disagreement",
    matching_snapshot: {
      feedback: { id: SOURCE_FEEDBACK, content: "Tôi muốn đăng nhập bằng Google.", source: "SURVEY", feedback_date: "2026-11-09T01:00:00Z" },
      evaluation: { decision: "MATCH", algorithm_version: "structured_dice_vi_v1", query_frame: {
        source: "Tôi muốn đăng nhập bằng Google.", objects: [{ concept: "google_account", quote: "google" }],
        actions: [{ concept: "authenticate", quote: "dang nhap" }], goals: [], contexts: [], polarity: "AFFIRMED", uncertainties: [],
      }, policy: { version: "conservative_match_v1", match_threshold: "0.7625000", review_threshold: "0.6388889", minimum_margin: "0.0285714", candidate_limit: 10 } },
      candidate_scores: [{ need_id: needId, score: "0.7857143", weighted_score: "0.7857143",
        components: { object: "1", action: "1", goal: "0", context: "0", lexical: "0.714286" },
        exclusions: [], review_reasons: [], candidate_frame: { source: "Đăng nhập Google\nNgười dùng cần đăng nhập bằng Google." } }],
      llm_candidate: { title: "Đăng nhập Google", description: "Người dùng cần đăng nhập bằng Google.", confidence: 0.1 },
    }, status: "PENDING_REVIEW", resolution: null, final_need_id: null, reviewed_by_id: null,
    resolved_at: null, review_note: null, resolution_snapshot: null, created_at: "2026-11-09T02:00:00Z",
  };
}
