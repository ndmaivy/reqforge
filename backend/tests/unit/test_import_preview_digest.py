import pytest

from app.modules.feedback.import_preview import digest, preview_rows_digest


def test_preview_hash_uses_numeric_values_not_json_number_spelling():
    original = {
        "geometry": {
            "width": 595.0,
            "height": 842.0,
            "rects": [[0.0, 1e-7, 0.5, 1.0]],
            "nested": [{"zero": -0.0}],
        }
    }
    browser = {
        "geometry": {
            "width": 595,
            "height": 842,
            "rects": [[0, 1e-7, 0.5, 1]],
            "nested": [{"zero": 0}],
        }
    }
    assert preview_rows_digest(original) == preview_rows_digest(browser)
    assert digest(original) != digest(browser)  # Historical/raw hashing is unchanged.


@pytest.mark.parametrize(
    "changed",
    [
        {"width": 596},
        {"width": "595"},
        {"width": True},
        {"width": 595, "extra": "forged"},
    ],
)
def test_actual_value_type_or_field_changes_still_change_preview_hash(changed):
    assert preview_rows_digest({"width": 595.0}) != preview_rows_digest(changed)


@pytest.mark.parametrize("number", [float("nan"), float("inf"), float("-inf")])
def test_nonfinite_numbers_are_rejected(number):
    with pytest.raises(ValueError, match="nonfinite"):
        preview_rows_digest([{"geometry": {"rects": [[number, 0, 1, 1]]}}])
