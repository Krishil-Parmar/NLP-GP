"""Importing this module registers every vendored table on ``Base.metadata``."""

from db_schema.models import analytics, app, goals, sts

__all__ = ["analytics", "app", "goals", "sts"]
