import json
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path
from uuid import UUID

import pytest

from app.modules.analysis.need_matching.evaluation import (
    build_report,
    calibrate,
    evaluate,
    load_dataset,
)
from app.modules.analysis.need_matching.scoring import (
    WEIGHTS,
    MatchingPolicy,
    NeedCandidate,
    _dice,
    _rounded,
    match_feedback,
    rank_candidates,
    score_pair,
)
from app.modules.analysis.need_matching.semantics import extract_frame, lexical_features, normalize

DATASET = Path(__file__).parents[1] / "fixtures/need_matching_vi.json"


def candidate(text, identifier=1):
    return NeedCandidate(UUID(int=identifier), text)


@pytest.fixture(scope="module")
def policy():
    _, cases = load_dataset(DATASET)
    return calibrate([case for case in cases if case.split == "development"], candidate_limit=2)


def test_provided_vietnamese_paraphrases_match_without_using_ai_confidence(policy):
    result = match_feedback(
        "Tôi muốn đăng nhập bằng tài khoản Google.",
        [
            candidate(
                "Cho phép người dùng sử dụng Google để đăng nhập mà không cần tạo mật khẩu mới."
            )
        ],
        policy,
    )
    assert result.decision == "MATCH"
    assert result.proposed_need_id == UUID(int=1)
    pair = result.ranked_candidates[0]
    assert dict(pair.components)["action"] == dict(pair.components)["object"] == 1
    assert "confidence" not in json.dumps(result.snapshot())


@pytest.mark.parametrize(
    ("query", "target", "reason"),
    [
        ("Đăng nhập Google.", "Xóa liên kết Google.", "different_action"),
        ("Không muốn đăng nhập Google.", "Đăng nhập Google.", "opposite_action_polarity"),
        ("Đăng nhập Google.", "Đăng nhập Facebook.", "different_object"),
        (
            "Xuất lịch sử ngoại tuyến.",
            "Xuất lịch sử trực tuyến.",
            "conflicting_context:connectivity",
        ),
        (
            "Xem trước lịch nhắc trước khi sửa.",
            "Xem trước lịch nhắc sau khi thay đổi.",
            "conflicting_context:timing",
        ),
    ],
)
def test_explicit_conflicts_veto_even_with_shared_keywords(policy, query, target, reason):
    result = match_feedback(query, [candidate(target)], policy)
    pair = result.ranked_candidates[0]
    assert result.decision == "NO_MATCH"
    assert reason in pair.exclusions and pair.score == 0
    assert pair.weighted_score > pair.score


@pytest.mark.parametrize(
    "query",
    [
        "Google",
        "Tôi muốn đăng nhập.",
        "Không thể đăng nhập Google.",
        "",
        "Đăng nhập và xóa liên kết Google.",
        "Đăng nhập Google nếu tài khoản được xác minh.",
        "Đăng nhập Google với tài khoản cơ quan.",
    ],
)
def test_missing_compound_or_unknown_information_requires_review(policy, query):
    result = match_feedback(query, [candidate("Đăng nhập Google.")], policy)
    assert result.decision == "NEEDS_REVIEW"
    assert result.ranked_candidates[0].review_reasons
    if not query.strip():
        assert result.proposed_need_id is None


def test_unknown_modifiers_do_not_silently_disappear(policy):
    result = match_feedback("Xuất báo cáo tài chính.", [candidate("Xuất báo cáo y tế.")], policy)
    assert result.decision == "NEEDS_REVIEW"
    assert any(
        reason.startswith("unparsed_terms:")
        for reason in result.ranked_candidates[0].review_reasons
    )


def test_unknown_slots_are_not_awarded_points_or_invented():
    frame = extract_frame("Tôi muốn đăng nhập Google.")
    assert not frame.goals and not frame.contexts
    assert frame.polarity == "AFFIRMED"
    pair = score_pair(frame, candidate(frame.source))
    assert dict(pair.components)["goal"] == dict(pair.components)["context"] == 0
    assert pair.score == Decimal("0.8000000")  # .35 object + .40 action + .05 lexical.
    for slot in (frame.objects, frame.actions, frame.goals, frame.contexts):
        assert all(atom.quote in frame.normalized_source for atom in slot)
    assert extract_frame("???").objects == ()


def test_negation_is_bound_to_action_not_to_passwordless_goal():
    frame = extract_frame("Dùng Google để đăng nhập mà không cần tạo mật khẩu mới.")
    assert frame.polarity == "AFFIRMED"
    assert {atom.concept for atom in frame.actions} == {"authenticate"}
    assert {atom.concept for atom in frame.goals} == {"passwordless"}
    assert {atom.concept for atom in extract_frame("Không muốn xóa liên kết Google.").actions} == {
        "unlink"
    }


def test_unbound_negation_is_not_ignored_as_a_function_word(policy):
    result = match_feedback(
        "Không cần Google để đăng nhập.", [candidate("Đăng nhập Google.")], policy
    )
    assert result.decision == "NEEDS_REVIEW"
    assert "unbound_negation" in result.query_frame.uncertainties


def test_dice_formula_missing_data_and_weighted_sum_are_exact():
    assert _dice({"a", "b"}, {"b", "c"}) == Fraction(1, 2)
    assert _dice(set(), set()) == 0
    assert sum(WEIGHTS.values()) == 1
    frame = extract_frame("Đăng nhập Google.")
    other = "Người dùng cần đăng nhập bằng tài khoản Google."
    lexical = _dice(lexical_features(frame.source), lexical_features(other))
    pair = score_pair(frame, candidate(other))
    assert pair.score == _rounded(Fraction(75, 100) + Fraction(5, 100) * lexical)
    assert _rounded(Fraction(1, 3)) == Decimal("0.3333333")


def test_unicode_accents_punctuation_and_whitespace_normalization_are_equivalent(policy):
    forms = [
        "Tôi muốn ĐĂNG NHẬP bằng Google!",
        "Toi muon dang nhap bang Google",
        unicodedata.normalize("NFD", "Tôi muốn đăng nhập bằng Google"),
        "  Tôi\nmuốn đăng\tnhập bằng Google  ",
    ]
    rankings = [
        rank_candidates(extract_frame(text), [candidate("Đăng nhập Google.")]) for text in forms
    ]
    assert len({ranking[0].score for ranking in rankings}) == 1
    assert normalize("đăng nhập") == "dang nhap"
    assert all(
        match_feedback(text, [candidate("Đăng nhập Google.")], policy).decision == "MATCH"
        for text in forms
    )


def test_rank_ties_are_uuid_ordered_and_top_two_checked_before_reporting_limit(policy):
    choices = [candidate("Đăng nhập Google.", 2), candidate("Đăng nhập Google.", 1)]
    result = match_feedback("Đăng nhập Google.", choices, replace(policy, candidate_limit=1))
    assert result.decision == "NEEDS_REVIEW" and result.reason == "top_candidates_too_close"
    assert len(result.ranked_candidates) == 1 and result.total_candidates == 2
    assert result.ranked_candidates[0].need_id == UUID(int=1)
    assert result.proposed_need_id == UUID(int=1)  # Suggestion only; it must not be auto-linked.
    full = match_feedback("Đăng nhập Google.", choices, replace(policy, candidate_limit=10))
    assert len(full.ranked_candidates) == 2


def test_close_candidates_and_changed_margin_follow_policy(policy):
    text = "Đăng nhập Google."
    choices = [candidate(text), candidate("Đăng nhập bằng tài khoản Google.", 2)]
    ranked = rank_candidates(extract_frame(text), choices)
    gap = _rounded(Fraction(ranked[0].score) - Fraction(ranked[1].score))
    assert gap > 0
    assert (
        match_feedback(text, choices, replace(policy, minimum_margin=gap)).decision
        == "NEEDS_REVIEW"
    )
    assert (
        match_feedback(text, choices, replace(policy, minimum_margin=Decimal(0))).decision
        == "MATCH"
    )


def test_threshold_boundaries_change_decision_without_changing_scores(policy):
    text, choices = "Đăng nhập Google.", [candidate("Đăng nhập Google.")]
    score = rank_candidates(extract_frame(text), choices)[0].score
    at_boundary = replace(policy, match_threshold=score, review_threshold=Decimal(0))
    assert match_feedback(text, choices, at_boundary).decision == "MATCH"
    above_match = replace(at_boundary, match_threshold=Decimal("1"))
    assert match_feedback(text, choices, above_match).decision == "NEEDS_REVIEW"
    above_review = replace(above_match, review_threshold=Decimal("0.8000001"))
    result = match_feedback(text, choices, above_review)
    assert result.decision == "NO_MATCH" and result.ranked_candidates[0].score == score


def test_empty_candidates_do_not_create_random_proposals(policy):
    result = match_feedback("Đăng nhập Google.", [], policy)
    assert result.decision == "NO_MATCH" and result.proposed_need_id is None
    assert result.total_candidates == 0 and not result.ranked_candidates


def test_duplicate_candidate_ids_are_rejected(policy):
    with pytest.raises(ValueError, match="unique"):
        match_feedback("Đăng nhập Google.", [candidate("Google"), candidate("Facebook")], policy)


@pytest.mark.parametrize(
    "changes",
    [
        {"match_threshold": Decimal("NaN")},
        {"review_threshold": Decimal("-0.01")},
        {"minimum_margin": Decimal("1.01")},
        {"match_threshold": 0.8},
        {"candidate_limit": 0},
        {"candidate_limit": True},
        {"calibration_id": ""},
        {"review_threshold": Decimal("1")},
    ],
)
def test_invalid_config_fails_instead_of_clamping_or_defaulting(policy, changes):
    with pytest.raises(ValueError):
        replace(policy, **changes)


def test_replay_permutation_threads_and_decimal_context_are_stable(policy):
    choices = [candidate("Đăng nhập Google.", 2), candidate("Đăng nhập Facebook.", 1)]
    expected = match_feedback("Đăng nhập Google.", choices, policy).snapshot()

    def replay(_):
        with localcontext() as context:
            context.prec = 4
            return match_feedback("Đăng nhập Google.", list(reversed(choices)), policy).snapshot()

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(actual == expected for actual in pool.map(replay, range(12)))
    changed = match_feedback("Đăng nhập Google.", choices, replace(policy, candidate_limit=1))
    assert changed.input_fingerprint != expected["input_fingerprint"]
    json.dumps(expected)  # Snapshot is serializable without an ORM or custom encoder.


def test_calibration_uses_only_development_and_is_order_independent(policy):
    _, cases = load_dataset(DATASET)
    development = [case for case in cases if case.split == "development"]
    assert calibrate(list(reversed(development)), candidate_limit=2) == policy
    with pytest.raises(ValueError, match="development"):
        calibrate(cases, candidate_limit=2)
    with pytest.raises(ValueError, match="three labels"):
        calibrate([case for case in development if case.label == "MATCH"], candidate_limit=2)


def test_evaluation_is_reproducible_and_does_not_hide_deferrals_or_null_denominators(policy):
    report = build_report(DATASET)
    assert report == build_report(DATASET)
    assert report["policy"] == policy.snapshot()
    assert report["development"]["count"] == 30 and report["held_out"]["count"] == 32
    assert report["held_out"]["false_merges"] == 0
    assert report["held_out"]["deferred_matches"] > 0
    empty = evaluate([], policy)
    assert empty["match_precision"] is None and empty["match_recall"] is None
    assert empty["false_split_rate"] is None


def test_policy_snapshot_and_scores_are_immutable_and_legacy_confidence_is_not_required(policy):
    result = match_feedback("Đăng nhập Google.", [candidate("Đăng nhập Google.")], policy)
    with pytest.raises(AttributeError):
        result.decision = "NO_MATCH"
    assert MatchingPolicy(**{**policy.__dict__}) == policy


def test_evaluation_counts_matching_the_wrong_need_as_a_false_merge(policy):
    _, cases = load_dataset(DATASET)
    case = next(case for case in cases if case.label == "MATCH" and len(case.needs) == 2)
    wrong_target_label = replace(case, expected_need_index=1)
    metrics = evaluate([wrong_target_label], policy)
    assert metrics["wrong_target_matches"] == metrics["false_merges"] == 1
    assert metrics["match_precision"] == metrics["match_recall"] == 0


def test_compound_context_is_reviewed_instead_of_selecting_one_condition(policy):
    result = match_feedback(
        "Xuất lịch sử ngoại tuyến hoặc trực tuyến.",
        [candidate("Xuất lịch sử ngoại tuyến.")],
        policy,
    )
    assert result.decision == "NEEDS_REVIEW"
    assert "compound_context:connectivity" in result.ranked_candidates[0].review_reasons
