from __future__ import annotations

from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, Field


def _validate_confidence_precision(value: float) -> float:
    # AI confidence is stored in NUMERIC(5, 4); reject lossy values instead of
    # allowing the database to silently round them.
    if Decimal(str(value)).as_tuple().exponent < -4:
        raise ValueError("confidence supports at most four decimal places")
    return value

# Confidence is an AI-reported evidence-strength score, not a calibrated probability.
ConfidenceScore = Annotated[
    float,
    Field(strict=True, ge=0, le=1, allow_inf_nan=False),
    AfterValidator(_validate_confidence_precision),
]
