"""Vendored subset of Velm's ``packages/db-schema``.

``base.py`` and the four model modules are copied verbatim. The ``audit`` and
``consent`` schemas are not part of the demo (Jeff can never reach them: ADR 021
§3), so they are not vendored.
"""

from db_schema.base import Base

__all__ = ["Base"]
