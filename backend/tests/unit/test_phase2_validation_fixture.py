import asyncio
from copy import deepcopy

import pytest

from manual_e2e.phase2_validation import GUIDANCE_INPUT, PLACEHOLDERS, PROPOSED, fixture_client


@pytest.mark.parametrize(
    "title,description,count,suggestion",
    [
        ("[PHASE2:GUIDANCE] Example", GUIDANCE_INPUT, 1, True),
        ("[PHASE2:GUIDANCE] Example", PROPOSED, 1, True),
        ("[PHASE2:NO-SUGGESTION] Example", GUIDANCE_INPUT, 1, False),
        ("[PHASE2:HIGH] Example", PROPOSED, 1, True),
    ],
)
def test_fixture_is_deterministic_explicit_and_never_claims_real_model_quality(
    title, description, count, suggestion
):
    client = fixture_client()
    context = {"requirement": {"title": title, "description": description}}
    first = asyncio.run(client.validate_requirement(context))
    second = asyncio.run(client.validate_requirement(context))
    assert first == second
    assert "TEST FIXTURE" in first.intent_preservation
    assert len(first.issues) == count
    if first.issues:
        assert bool(first.issues[0].suggestion) == suggestion
        assert first.issues[0].confidence is None


def test_notification_guidance_preserves_sending_intent_and_never_invents_timing():
    output = asyncio.run(
        fixture_client().validate_requirement(
            {"requirement": {"title": "[PHASE2:GUIDANCE] Thông báo", "description": GUIDANCE_INPUT}}
        )
    )
    issue = output.issues[0]
    assert issue.severity.value == "HIGH"
    assert issue.problematic_text == "nhanh chóng"
    assert issue.reason == (
        "TEST FIXTURE: chưa có tiêu chí đo lường thời gian gửi và điều kiện kích hoạt."
    )
    assert issue.suggestion == (
        "BA đối chiếu nguồn để xác nhận sự kiện kích hoạt, đối tượng nhận và thời gian tối đa."
    )
    assert issue.suggested_requirement == PROPOSED
    assert "gửi thông báo" in issue.suggested_requirement
    assert "xem" not in issue.suggested_requirement.lower()
    assert all(value in issue.suggested_requirement for value in PLACEHOLDERS)
    assert not any(character.isdigit() for character in issue.suggested_requirement)
    assert "TEST FIXTURE" in issue.suggested_change
    assert fixture_client().model_name == "phase2-validation-controlled-fixture-v2"


@pytest.mark.parametrize("placeholder", PLACEHOLDERS)
def test_unresolved_placeholder_does_not_clear_validation_issue(placeholder):
    output = asyncio.run(
        fixture_client().validate_requirement(
            {
                "requirement": {
                    "title": "[PHASE2:GUIDANCE] Thông báo",
                    "description": (
                        f"Hệ thống phải gửi thông báo theo nguồn còn thiếu {placeholder}."
                    ),
                }
            }
        )
    )
    assert output.issues and output.issues[0].problematic_text == placeholder


def test_nonfixture_and_completed_text_use_only_the_base_stub_length_check():
    client = fixture_client()
    context = {"needs": [], "feedback": [], "requirement": {"title": "Thông báo"}}
    context["requirement"]["description"] = GUIDANCE_INPUT
    ordinary = asyncio.run(client.validate_requirement(context))
    assert ordinary.issues == []
    assert "CONTROLLED TEST FIXTURE" not in ordinary.intent_preservation
    context["requirement"]["title"] = "[PHASE2:GUIDANCE] Thông báo"
    context["requirement"]["description"] = (
        "Hệ thống phải gửi thông báo theo điều kiện đã được BA đối chiếu với nguồn."
    )
    fallback = asyncio.run(client.validate_requirement(context))
    assert fallback.issues == []
    assert "TEST FIXTURE" in fallback.intent_preservation
    assert "chỉ kiểm tra độ dài" in fallback.intent_preservation


@pytest.mark.parametrize("prefix", ["GUIDANCE", "NO-SUGGESTION", "HIGH"])
def test_controlled_issues_preserve_every_evidence_id_once_without_semantic_claims(prefix):
    grouped = "11111111-1111-4111-8111-111111111111"
    retrieved = "22222222-2222-4222-8222-222222222222"
    context = {
        "requirement": {"title": f"[PHASE2:{prefix}] Thông báo", "description": GUIDANCE_INPUT},
        "needs": [],
        "feedback": [],
        "grouping_evidence": [{"feedback_id": grouped}],
        "validation_evidence_candidates": [
            {"feedback_id": retrieved},
            {"feedback_id": grouped},
        ],
    }
    before = deepcopy(context)
    output = asyncio.run(fixture_client().validate_requirement(context))
    assert [str(item.feedback_id) for item in output.evidence_assessments] == [grouped, retrieved]
    for item in output.evidence_assessments:
        assert item.relation.value == "IRRELEVANT"
        assert "does not assess semantic evidence" in item.rationale
    assert output.issues and "TEST FIXTURE" in output.intent_preservation
    assert context == before
