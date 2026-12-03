"""SQLAlchemy Base + shared metadata conventions.

A single MetaData with explicit naming conventions so constraint and
index names are stable and reviewable in migrations. Alembic uses these
names when generating downgrade ops.
"""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Project-wide SQLAlchemy Base. Use this for every model in every schema."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
