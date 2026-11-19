from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.modules.analysis.need_matching.policy import configured_policy


def test_policy_uses_explicit_experimental_defaults_and_marks_overrides_uncalibrated():
    settings = Settings(database_url="sqlite+pysqlite:///:memory:")
    policy = configured_policy(settings)
    assert policy.match_threshold == Decimal("0.7625000")
    assert policy.review_threshold == Decimal("0.6388889")
    assert policy.minimum_margin == Decimal("0.0285714")
    assert policy.calibration_id.startswith("synthetic_development:")
    settings.feedback_need_match_threshold = Decimal("1")
    assert configured_policy(settings).calibration_id == "uncalibrated_config_override"


@pytest.mark.parametrize(
    "values",
    [
        {"feedback_need_match_threshold": "NaN"},
        {"feedback_need_minimum_margin": "1.01"},
        {"feedback_need_match_threshold": "0.2", "feedback_need_review_threshold": "0.3"},
        {"feedback_need_candidate_limit": 0},
    ],
)
def test_invalid_matching_runtime_config_is_rejected_without_clamping(values):
    with pytest.raises(ValidationError):
        Settings(database_url="sqlite+pysqlite:///:memory:", **values)
