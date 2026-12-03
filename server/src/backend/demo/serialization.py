"""JSON encode/decode helpers shared across Redis blobs + sts_outputs.explanation.

Single module so the encoding policy lives in one place: UTC datetimes,
Decimal as string, msgspec-frozen-dataclass support via __dict__.
"""

from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID


def _default(obj: Any) -> Any:
    """Custom serialiser for types the stdlib json module can't handle."""
    if isinstance(obj, datetime | date):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, UUID):
        return str(obj)
    if is_dataclass(obj) and not isinstance(obj, type):
        return asdict(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def json_encode(obj: Any) -> str:
    """Serialise to a JSON string. Handles datetime/Decimal/UUID/dataclass."""
    return json.dumps(obj, default=_default, separators=(",", ":"))


def json_decode(payload: str | bytes) -> Any:
    """Parse a JSON string/bytes back into a dict/list/scalar."""
    if isinstance(payload, bytes | bytearray):
        payload = payload.decode("utf-8")
    return json.loads(payload)
