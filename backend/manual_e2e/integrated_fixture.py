"""Synthetic exact-input responses for integrated browser checks, not semantic AI."""

from app.ai.schemas.requirement_generation import RequirementGenerationOutput
from app.ai.schemas.requirement_validation import RequirementValidationOutput
from manual_e2e.fixture import ManualMatchingAI

EVIDENCE_PROJECT = "[GAP6:EVIDENCE]"
SUPPORT = "Tôi muốn đăng nhập bằng Google."
CONTRADICT = "Không cho phép đăng nhập bằng Google."


class IntegratedManualAI(ManualMatchingAI):
    model_name = "gap2-gap6-controlled-fixture-v1"

    async def generate_requirements(self, context):
        if context["project"]["name"] != EVIDENCE_PROJECT:
            return await super().generate_requirements(context)
        return RequirementGenerationOutput.model_validate(
            {
                "requirements": [
                    {
                        "title": "Đăng nhập bằng Google",
                        "description": (
                            "Hệ thống phải cho phép người dùng đăng nhập "
                            "bằng tài khoản Google của họ."
                        ),
                        "type": "FUNCTIONAL",
                        "source_need_ids": [need["id"]],
                        "confidence": 0.6,
                    }
                    for need in context["needs"]
                ]
            }
        )

    async def validate_requirement(self, context):
        output = await super().validate_requirement(context)
        if context["project"]["name"] != EVIDENCE_PROJECT:
            return output
        evidence = {
            item["feedback_id"]: item["content"]
            for item in (
                context.get("grouping_evidence", [])
                + context.get("validation_evidence_candidates", [])
            )
        }
        result = output.model_dump(mode="json")
        for assessment in result["evidence_assessments"]:
            content = evidence[str(assessment["feedback_id"])]
            assessment["relation"] = (
                "SUPPORTS"
                if content == SUPPORT
                else "CONTRADICTS"
                if content == CONTRADICT
                else "IRRELEVANT"
            )
            assessment["rationale"] = (
                "Kết quả giả lập TEST theo nội dung cố định; "
                "không phải đánh giá semantic của AI thật."
            )
        return RequirementValidationOutput.model_validate(result)
