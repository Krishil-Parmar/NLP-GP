"""`sts` schema — services/sts-engine user-state domain.

Houses the Bayesian-Gamma allocator's input state: detected bills + escrow
liabilities, salary streams (for payday cycle resets), user-set monthly
budget caps, learned per-category cumulative spending profiles (PCHIP
day-of-cycle curves), and the global cohort priors that seed users with
limited history. Source of truth for these is ``services/sts-engine``
(role ``sts_rw``).

Origin: migrated from the standalone ``Safe-to-Spend_Model`` project,
which used a flat public schema + Redis. Persistence is now Postgres
(this schema) with Redis kept for hot ephemeral state (cycle-day counter,
current-cycle category spend totals, intermediate result cache). See
``DECISIONS/011-sts-engine-migration.md``.

`app.sts_outputs` (already in the `app` schema from migration 0001) is
the WRITE side — the full STSResult lands in its ``explanation`` JSONB
column with the four canonical layer scalars (safe_to_spend,
deterministic_layer, bayesian_layer, anomaly_layer) lifted into typed
columns for the Backend's read flow.

RLS: the four user-scoped tables (bills, income_streams, budget_overrides,
spending_profiles) are FORCE-RLS'd on ``app.current_user_id()`` — bills
and income detection are personal information under the Privacy Act
1988 / APPs. ``cohort_priors`` is aggregate / global (no user_id) and
carries no RLS.

`user_id` is UUID (soft reference to ``app.users.id`` — no FK, matching
the cross-schema soft-ref convention). Categories are TEXT (matching the
``analytics`` schema convention; not foreign-keyed to ``app.categories``
because the source pipeline used free-text category labels and we keep
the same shape for the port).
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    ARRAY,
    Boolean,
    Date,
    DateTime,
    Float,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from db_schema.base import Base

_SCHEMA = {"schema": "sts"}


# ---------------------------------------------------------------------------
# Bills (user-scoped, RLS) — feeds the F (confirmed bills) and E (escrow)
# layers of compute_sts. See README_STS §3 + sts_engine/compute.py.
# ---------------------------------------------------------------------------


class Bill(Base):
    """`sts.bills` — detected recurring upcoming bills per user.

    ``is_escrow=True`` rows feed the E (escrow accrual) layer; the rest
    feed F (confirmed bills with confidence >= 0.80).
    """

    __tablename__ = "bills"
    __table_args__ = (
        Index("ix_bills_user", "user_id"),
        _SCHEMA,
    )

    bill_id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    payee: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    recurrence_days: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence: Mapped[Decimal] = mapped_column(
        Numeric(3, 2),
        nullable=False,
        comment="0.00-1.00 confidence the recurrence detection is correct.",
    )
    is_escrow: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    escrow_cycle: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="Escrow cycle length in days; null for non-escrow bills.",
    )
    next_due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    paid: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("false"),
        comment="True once this cycle's instance has been observed in app.transactions.",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


# ---------------------------------------------------------------------------
# Income streams (user-scoped, RLS) — feeds total_monthly_income, income_cv,
# and the payday trigger (cycle reset on next_pay_date hit).
# ---------------------------------------------------------------------------


class IncomeStream(Base):
    """`sts.income_streams` — detected recurring inflows per user."""

    __tablename__ = "income_streams"
    __table_args__ = (
        Index("ix_income_streams_user", "user_id"),
        _SCHEMA,
    )

    stream_id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    stream_type: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="One of: salary, government, dividend, freelance, other.",
    )
    is_primary: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("false"),
        comment="The user's main income stream; drives the cycle reset.",
    )
    avg_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    amount_cv: Mapped[Decimal] = mapped_column(
        Numeric(5, 4),
        nullable=False,
        server_default=text("0"),
        comment="Coefficient of variation of stream amount; drives buffer sizing.",
    )
    interval_median: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Median days between observed inflows (~7/14/30/365).",
    )
    regularity: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default=text("'irregular'"),
        comment="One of: weekly, fortnightly, monthly, quarterly, yearly, irregular.",
    )
    next_pay_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    confidence: Mapped[Decimal] = mapped_column(
        Numeric(3, 2),
        nullable=False,
        server_default=text("0"),
        comment="0.00-1.00 confidence the stream is correctly characterised.",
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---------------------------------------------------------------------------
# Budget overrides (user-scoped, RLS) — user-set monthly category caps that
# truncate v_hat in compute_sts (§4.4.2 budget override).
# ---------------------------------------------------------------------------


class BudgetOverride(Base):
    """`sts.budget_overrides` — per-category monthly cap, user-defined."""

    __tablename__ = "budget_overrides"
    __table_args__ = _SCHEMA

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(Text, primary_key=True)
    monthly_cap: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


# ---------------------------------------------------------------------------
# Spending profiles (user-scoped, RLS) — per-category cumulative spend by
# day-of-cycle (PCHIP control points). Drives psi(t) evaluation in compute.
# ---------------------------------------------------------------------------


class SpendingProfile(Base):
    """`sts.spending_profiles` — per-category PCHIP cumulative curve."""

    __tablename__ = "spending_profiles"
    __table_args__ = _SCHEMA

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(Text, primary_key=True)
    day_indices: Mapped[list[int]] = mapped_column(
        ARRAY(Integer),
        nullable=False,
        comment="Day-of-cycle control points (e.g. [0,5,10,15,20,25,30]).",
    )
    profile: Mapped[list[float]] = mapped_column(
        ARRAY(Float),
        nullable=False,
        comment="Cumulative spend fraction at each day_indices entry, ending at 1.0.",
    )
    confidence: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default=text("'low'"),
        comment="One of: low, medium, high — drives blend weight with cohort profile.",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


# ---------------------------------------------------------------------------
# Cohort priors (GLOBAL — no RLS) — Bayesian Gamma priors per
# (income_quintile, city_tier, category) used to seed users with < cold_txn
# transactions in a category. Computed by the weekly cohort-refresh job.
# ---------------------------------------------------------------------------


class CohortPrior(Base):
    """`sts.cohort_priors` — aggregate Bayesian priors. Global, no RLS.

    Empty at first run; the weekly ``cohort_refresh`` job fills this from
    the user population. Until then, compute_sts uses the in-code fallback
    in ``algo/compute.py`` (``cohort.get(cat, {"alpha": 2.0, "beta": 0.02})``).
    """

    __tablename__ = "cohort_priors"
    __table_args__ = _SCHEMA

    income_quintile: Mapped[int] = mapped_column(
        SmallInteger,
        primary_key=True,
        comment="1=lowest, 5=highest. Per the AU wage-distribution buckets.",
    )
    city_tier: Mapped[str] = mapped_column(
        Text,
        primary_key=True,
        comment="One of: metro, regional, remote (or whatever scheme cohort_refresh emits).",
    )
    category: Mapped[str] = mapped_column(Text, primary_key=True)
    alpha: Mapped[float] = mapped_column(Float, nullable=False, comment="Gamma shape parameter.")
    beta: Mapped[float] = mapped_column(Float, nullable=False, comment="Gamma rate parameter.")
    sample_size: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("0"),
        comment="Users contributing to this prior; affects trust weight.",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
