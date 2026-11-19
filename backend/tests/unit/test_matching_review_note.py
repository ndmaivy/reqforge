"""Review note is a resolution-specific input contract, not a fake default reason."""

import pytest
from pydantic import ValidationError

from app.modules.analysis.need_matching.schemas import MatchingResolution


@pytest.mark.parametrize("resolution", ["LINK_EXISTING", "CREATE_NEW", "NO_NEED"])
@pytest.mark.parametrize("note", [False, 42, ["reason"], {"reason": "x"}, "x" * 2001])
def test_review_note_rejects_invalid_type_or_length(resolution, note):
    payload = {"resolution": resolution, "review_note": note}
    if resolution == "LINK_EXISTING":
        payload["need_id"] = "11111111-1111-4111-8111-111111111111"
    with pytest.raises(ValidationError):
        MatchingResolution.model_validate(payload)


def test_optional_note_does_not_relax_other_resolution_fields():
    with pytest.raises(ValidationError):
        MatchingResolution.model_validate({"resolution": "LINK_EXISTING"})
    with pytest.raises(ValidationError):
        MatchingResolution.model_validate({"resolution": "CREATE_NEW", "title": " "})
    with pytest.raises(ValidationError):
        MatchingResolution.model_validate(
            {"resolution": "NO_NEED", "review_note": "reason", "title": "must not create a need"}
        )
