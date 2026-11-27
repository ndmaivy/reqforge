"""Deterministic CON-01 rules, isolated from matching policy and AI providers."""

import unicodedata
from uuid import UUID

import pytest

from app.db.models import Feedback
from app.db.models.enums import FeedbackStatus
from app.modules.feedback.contradictions import detect_pairs, recognize_intent


def feedback(index, content, **kwargs):
    return Feedback(id=UUID(int=index), content=content, status=FeedbackStatus.NEW, **kwargs)


@pytest.mark.parametrize(
    "positive,negative",
    [
        ("Cho phép đăng nhập Google.", "Không cho phép đăng nhập Google."),
        ("Cho phép đăng nhập bằng Google", "Cấm đăng nhập bằng tài khoản Google"),
        ("Tôi muốn đăng nhập bằng Google", "Tôi không muốn đăng nhập bằng Google"),
        ("Cho phép người dùng đăng nhập Google", "Không cho phép người dùng đăng nhập Google"),
        ("Bật thông báo", "Tắt thông báo"),
        ("Cho phép bật thông báo", "Không bật thông báo"),
        ("Allow login with Google", "Do not allow sign in with Google"),
        ("Enable notification", "Disable notification"),
        ("Cho phep dang nhap bang Google", "KHÔNG CHO PHÉP ĐĂNG NHẬP GOOGLE!"),
        (
            unicodedata.normalize("NFD", "Cho phép đăng nhập Google"),
            "Không cho phép đăng nhập Google",
        ),
        ("Cho phép đăng nhập Google trên web", "Không cho phép đăng nhập Google trên web"),
    ],
)
def test_explicit_opposites_are_grounded_not_lexical_scores(positive, negative):
    rows, total, recognized = detect_pairs([feedback(1, positive), feedback(2, negative)], 1, 20)
    assert total == 1 and recognized == 2
    pair = rows[0]
    assert pair.evidence_a.polarity != pair.evidence_b.polarity
    assert pair.evidence_a.object_concepts == pair.evidence_b.object_concepts
    assert pair.evidence_a.action_family == pair.evidence_b.action_family
    assert pair.assessment == "HEURISTIC_NEEDS_BA_REVIEW"
    assert "score" not in pair.model_dump()
    assert pair.feedback_a.content == positive  # Never replace live content with normalization.


@pytest.mark.parametrize(
    "left,right",
    [
        ("Cho phép đăng nhập Google", "Tôi muốn đăng nhập bằng tài khoản Google"),
        ("Cho phép đăng nhập Google", "Không cho phép đăng nhập Facebook"),
        ("Cho phép đăng nhập Google", "Không cho phép xóa liên kết Google"),
        ("Cho phép đăng nhập Google", "Tôi không thể đăng nhập Google"),
        ("Cho phép đăng nhập Google", "Không cho phép đăng nhập Google?"),
        ("Cho phép đăng nhập Google", "Không phải không cho phép đăng nhập Google"),
        ("Cho phép đăng nhập Google", "Không chỉ cho phép đăng nhập Google"),
        ("Cho phép đăng nhập Google", 'Khách hàng nói: "Không cho phép đăng nhập Google"'),
        ("Cho phép đăng nhập Google trên web", "Không cho phép đăng nhập Google trên điện thoại"),
        ("Cho phép đăng nhập Google trên web", "Không cho phép đăng nhập Google"),
        ("Bật thông báo", "Tắt thông báo khi đang lái xe"),
        ("Bật thông báo", "Không tắt thông báo"),
        ("Tạo báo cáo", "Xóa báo cáo"),  # Different actions are not inherently contradictory.
        ("Cho phép đăng nhập Google", "Không cho phép đăng nhập Google và Facebook"),
        ("Cho phép đăng nhập Google", "Không cho phép đăng nhập Google. Bật thông báo."),
        ("Cho phép đăng nhập Google", "Không cho phép đăng nhập Google cho trẻ em"),
        ("Cho phép đăng nhập Google", "Không cho phép đăng nhập Google để tiết kiệm thời gian"),
        ("Cho phép đăng nhập Google", "Google có liên quan đến đăng nhập"),
        ("Cho phép đăng nhập Google", "Có thể đăng nhập Google"),
        ("", "Không cho phép đăng nhập Google"),
    ],
)
def test_abstain_on_same_intent_unrelated_or_unsupported_scope(left, right):
    assert detect_pairs([feedback(1, left), feedback(2, right)], 1, 20)[1] == 0


def test_external_context_and_user_segment_must_agree():
    left = feedback(1, "Bật thông báo", context="Buổi sáng", user_segment="Nhân viên")
    right = feedback(2, "Tắt thông báo", context="Buổi tối", user_segment="Nhân viên")
    assert detect_pairs([left, right], 1, 20)[1] == 0
    right.context = "buoi sang"
    right.user_segment = "Khách hàng"
    assert detect_pairs([left, right], 1, 20)[1] == 0
    right.user_segment = "nhan vien"
    assert detect_pairs([left, right], 1, 20)[1] == 1
    right.context = None
    assert detect_pairs([left, right], 1, 20)[1] == 0


def test_stable_canonical_pairs_pagination_without_reverse_duplicates():
    items = [feedback(i, "Bật thông báo" if i % 2 else "Tắt thông báo") for i in range(1, 9)]
    rows, total, _ = detect_pairs(items, 1, 100)
    assert total == 16
    keys = [(row.feedback_a.id.int, row.feedback_b.id.int) for row in rows]
    assert keys == sorted(set(keys)) and all(a < b for a, b in keys)
    assert detect_pairs(list(reversed(items)), 1, 100)[0] == rows
    paged = [pair for page in range(1, 7) for pair in detect_pairs(items, page, 3)[0]]
    assert paged == rows
    assert detect_pairs(items, 100, 3)[:2] == ([], 16)


def test_recognition_reports_unknown_instead_of_inventing_objects():
    assert recognize_intent("Cho phép tính năng mới") is None
    assert recognize_intent("Bật") is None
    assert recognize_intent("Cho phép đăng nhập Google và xóa hồ sơ") is None


@pytest.mark.parametrize("stride", [1, 2, 3, 5, 50])
def test_pending_resolved_ranking_is_global_deterministic_and_matches_small_oracle(stride):
    from app.modules.feedback.contradictions import ranked_pairs

    items = [feedback(i, "Bật thông báo" if i % 2 else "Tắt thông báo") for i in range(1, 11)]
    all_rows, total, _ = detect_pairs(items, 1, 100)

    def key(pair):
        return pair.feedback_a.id.int, pair.feedback_b.id.int

    resolved = {key(pair) for pair in all_rows[::stride]}
    expected = sorted(all_rows, key=lambda pair: (key(pair) in resolved, key(pair)))
    pages = []
    for page in range(1, 10):
        data, count, recognized, pending = ranked_pairs(list(reversed(items)), page, 3, resolved)
        assert count == total and recognized == 10 and pending == total - len(resolved)
        pages.extend(data)
    assert pages == expected
    assert ranked_pairs(items, 10**100, 20, resolved)[0] == []


@pytest.mark.parametrize(
    "positive,negative",
    [
        ("Cho phép thông báo", "Không cho phép thông báo"),
        ("Cho phép bật thông báo", "Không cho phép bật thông báo"),
        ("Bật thông báo", "Tắt thông báo"),
        ("CHO PHEP THONG BAO.", "khong cho phep thong bao!"),
        (unicodedata.normalize("NFD", "Cho phép thông báo"), "Không cho phép thông báo"),
    ],
)
def test_notification_permission_and_toggle_opposites(positive, negative):
    pairs, total, recognized = detect_pairs([feedback(1, positive), feedback(2, negative)], 1, 20)
    assert total == 1 and recognized == 2
    pair = pairs[0]
    assert pair.evidence_a.object_concepts == pair.evidence_b.object_concepts == ["notification"]
    assert pair.evidence_a.polarity == "REQUESTED" and pair.evidence_b.polarity == "OPPOSED"
    assert pair.assessment == "HEURISTIC_NEEDS_BA_REVIEW"
    if "bật" not in positive and not positive.startswith("Bật"):
        assert pair.evidence_a.action_quote == "cho phep"
        assert pair.evidence_b.action_quote == "khong cho phep"


@pytest.mark.parametrize(
    "other",
    [
        "Cho phép thông báo",
        "Không cho phép đăng nhập Google",
        "Không cho phép báo cáo",
        "Không thể bật thông báo",
        "Thông báo không hoạt động",
        "Lỗi không cho phép thông báo",
        "Trình duyệt không cho phép thông báo",
        "Không cho phép thông báo do lỗi trình duyệt",
        "Không cho phép thông báo?",
        "Không chỉ cho phép thông báo",
        "Không phải không cho phép thông báo",
        "Không cho phép thông báo trên điện thoại",
        "Không cho phép thông báo khi đang lái xe",
    ],
)
def test_notification_permission_abstains_for_same_intent_other_objects_and_incidents(other):
    assert detect_pairs([feedback(1, "Cho phép thông báo"), feedback(2, other)], 1, 20)[1] == 0


def test_notification_permission_respects_external_context_and_segment():
    first = feedback(1, "Cho phép thông báo", context="web", user_segment="BA")
    second = feedback(2, "Không cho phép thông báo", context="mobile", user_segment="BA")
    assert detect_pairs([first, second], 1, 20)[1] == 0
    second.context = "web"
    second.user_segment = "end user"
    assert detect_pairs([first, second], 1, 20)[1] == 0
    second.user_segment = "ba"
    assert detect_pairs([first, second], 1, 20)[1] == 1
