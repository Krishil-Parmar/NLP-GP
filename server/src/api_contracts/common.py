"""Shared base classes and type aliases used across every contract module.

`StrictBaseModel` is the default. It forbids extra fields and disables
implicit type coercion — catching client typos and server-side schema drift
early. Third-party-incoming payloads (e.g., Supabase webhooks) override
`extra="ignore"` so they don't break when the third party adds fields.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Base classes
# ---------------------------------------------------------------------------


class StrictBaseModel(BaseModel):
    """Default base for every Velm contract model.

    - `extra="forbid"`: unknown fields fail validation. Catches client typos
      and server-side schema drift before bad data reaches the handlers.
    - `strict=True`: no implicit type coercion (string-to-int, string-to-bool,
      etc.). Requires callers to send well-typed JSON.
    - `populate_by_name=False`: aliases require explicit opt-in.
    - `str_strip_whitespace=True`: trims leading/trailing whitespace on all
      string inputs — cheap defence against client encoding quirks.
    """

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        populate_by_name=False,
        str_strip_whitespace=True,
    )


class LooseBaseModel(BaseModel):
    """Variant for incoming payloads from third parties (Supabase, CDR provider).

    `extra="ignore"` so the model doesn't break when the third party adds
    fields. Still strict-typed and whitespace-trimmed.
    """

    model_config = ConfigDict(
        extra="ignore",
        strict=True,
        populate_by_name=False,
        str_strip_whitespace=True,
    )


# ---------------------------------------------------------------------------
# Type aliases
# ---------------------------------------------------------------------------

Timestamp = AwareDatetime
"""ISO-8601 datetime with explicit timezone. Naive datetimes are rejected."""

RequestId = Annotated[str, Field(min_length=1, max_length=128)]
"""Caller-provided X-Request-ID. Echoed in responses and audit log entries."""

ServiceName = Annotated[str, Field(min_length=1, max_length=64)]
"""Internal service identifier ('backend', 'categorizer', etc.) — audited."""


# ---------------------------------------------------------------------------
# Standard error envelope
# ---------------------------------------------------------------------------


class ErrorResponse(StrictBaseModel):
    """Every non-2xx response uses this shape.

    `error` is a stable machine-readable code (e.g., 'consent_revoked',
    'unauthorized'). `message` is the human-readable form — never include
    PII or internal stack-trace data.
    """

    error: Annotated[str, Field(min_length=1, max_length=64)]
    message: Annotated[str, Field(min_length=1, max_length=512)]
    request_id: RequestId
