"""Scripted AI responses, NOT a semantic AI evaluator. All publication still uses real policy."""

from __future__ import annotations

from app.ai.client import StubAIClient
from app.ai.schemas.feedback_analysis import FeedbackAnalysisOutput

SCENARIOS = {"MATCH", "UNKNOWN", "VETO", "NEAR_TIE", "DISAGREE", "NO_MATCH", "PAGINATION"}
LOGIN = "Đăng nhập Google."
SECOND_LOGIN = "Cho phép đăng nhập Google."
QUERY = "Tôi muốn đăng nhập Google."
UNLINK = "Tôi muốn xóa liên kết Google."
EXPORT = "Xuất lịch sử uống thuốc."


class ManualMatchingAI(StubAIClient):
    model_name = "gap2c-controlled-fixture-v1"

    async def analyze_feedback(self, context):
        name = context["project"]["name"]
        scenario = next((key for key in sorted(SCENARIOS) if name == f"[GAP2C:{key}]"), None)
        if scenario is None:
            return await super().analyze_feedback(context)
        existing = sorted(context["existing_needs"], key=lambda need: need["id"])
        login_needs = [need for need in existing if need["title"] == LOGIN]
        feedback_results, candidates = [], []
        for feedback in context["feedback"]:
            content = feedback["content"].strip()
            # Deliberately scripted contradictions/disagreement exercise backend guards.
            # No similarity, semantic decision, threshold or score is calculated here.
            matched = login_needs[0]["id"] if login_needs else None
            if scenario in {"DISAGREE", "NO_MATCH"}:
                matched = None
            if scenario == "NEAR_TIE" and content == SECOND_LOGIN:
                matched = None  # BA must explicitly CREATE_NEW to set up two tied candidates.
            exporting = content == EXPORT
            if exporting:
                matched = None
            feedback_results.append(
                {
                    "feedback_id": feedback["id"],
                    "category": "FUNCTIONAL",
                    "is_noise": False,
                    "similar_feedback_ids": [],
                }
            )
            candidates.append(
                {
                    "title": EXPORT if exporting else LOGIN,
                    "description": "Người dùng cần xuất lịch sử uống thuốc."
                    if exporting
                    else "Người dùng cần đăng nhập Google.",
                    "source_feedback_ids": [feedback["id"]],
                    "matched_existing_need_id": matched,
                    # Scripted synthetic values, explicitly identified by model_name/run provenance.
                    "confidence": None if scenario == "UNKNOWN" else 0.6,
                }
            )
        return FeedbackAnalysisOutput.model_validate(
            {"feedback_results": feedback_results, "candidate_needs": candidates}
        )
