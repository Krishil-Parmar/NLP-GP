"""`analytics` schema — the Categorizer's derived-data domain.

Houses the merchant graph, spending/income analytics, behavioural insights
(risk, lifestyle, anomalies), cohort benchmarks, the classification-learning
tables, and the ops/observability tables. Source of truth for these is
``services/categorizer`` (role ``categorizer_rw``).

Origin: migrated from the standalone ``transaction_categorizer_v2_lambda``
project, whose persistence was split across DynamoDB (transactions — now
folded into ``app.transactions``) and Aurora (everything here). See
``DECISIONS/010-categorizer-full-migration.md``.

RLS: every table carrying a ``user_id`` is GUC-scoped exactly like the
``app`` schema — ``user_id = app.current_user_id()`` — because risk scores,
lifestyle labels, income estimates, and anomaly events are personal
information under the Privacy Act 1988 / APPs. Aggregate tables
(cohort_benchmarks), global learning tables (merchant graph, promotions,
calibration), and ops tables are NOT user-scoped and carry no RLS.

`user_id` is UUID (soft reference to ``app.users.id`` — no FK, mirroring the
cross-schema soft-ref convention so derived data and user rows can be
deleted independently per the retention policy). `merchant_id` and the
various ``*_txn_id`` columns are TEXT (provider/entity-resolution ids),
matching the migrated pipeline's identifiers.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from db_schema.base import Base

_SCHEMA = {"schema": "analytics"}


# ---------------------------------------------------------------------------
# Merchant graph (UB.md §3.5) — global, no RLS
# ---------------------------------------------------------------------------


class MerchantEntity(Base):
    """`analytics.merchant_entities` — canonical merchant identity. Global."""

    __tablename__ = "merchant_entities"
    __table_args__ = _SCHEMA

    merchant_id: Mapped[str] = mapped_column(Text, primary_key=True)
    canonical_name: Mapped[str] = mapped_column(Text, nullable=False)
    category_mode: Mapped[str | None] = mapped_column(Text, nullable=True)
    alias_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    first_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MerchantAlias(Base):
    """`analytics.merchant_aliases` — alias string -> merchant_id. Global."""

    __tablename__ = "merchant_aliases"
    __table_args__ = (
        Index("ix_merchant_aliases_merchant_id", "merchant_id"),
        _SCHEMA,
    )

    alias_string: Mapped[str] = mapped_column(Text, primary_key=True)
    merchant_id: Mapped[str] = mapped_column(
        Text, ForeignKey("analytics.merchant_entities.merchant_id"), nullable=False
    )
    source: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'manual'"), comment="manual | fuzzy | ai"
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("1.0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


# ---------------------------------------------------------------------------
# User corrections (UB.md §5.2) — user-scoped (RLS)
# ---------------------------------------------------------------------------


class UserMerchantOverride(Base):
    """`analytics.user_merchant_overrides` — per-user merchant->category override."""

    __tablename__ = "user_merchant_overrides"
    __table_args__ = _SCHEMA

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    merchant_id: Mapped[str] = mapped_column(Text, primary_key=True)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    corrected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


# ---------------------------------------------------------------------------
# Analytics (UB.md §6-7) — user-scoped (RLS) except cohort
# ---------------------------------------------------------------------------


class MonthlySpending(Base):
    """`analytics.monthly_spending` — DEBIT aggregates by month x category."""

    __tablename__ = "monthly_spending"
    __table_args__ = (
        Index("ix_monthly_spending_user_id", "user_id", "month"),
        _SCHEMA,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    month: Mapped[str] = mapped_column(Text, primary_key=True, comment="YYYY-MM")
    category: Mapped[str] = mapped_column(Text, primary_key=True)
    txn_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    gross_spend: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    net_spend: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )


class IncomeEstimate(Base):
    """`analytics.income_estimates` — one annual income estimate per user."""

    __tablename__ = "income_estimates"
    __table_args__ = _SCHEMA

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    salary_annual: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    total_inflows_annual: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    stream_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    estimation_method: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'stream_detection'")
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class IncomeStream(Base):
    """`analytics.income_streams` — individual detected recurring inflows."""

    __tablename__ = "income_streams"
    __table_args__ = _SCHEMA

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(Text, primary_key=True)
    merchant_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    cadence: Mapped[str] = mapped_column(Text, nullable=False)
    cadence_days: Mapped[float] = mapped_column(Float, nullable=False)
    median_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    annualized_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    transaction_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    is_salary_like: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RefundPair(Base):
    """`analytics.refund_pairs` — refund txn -> originating purchase txn.

    Not user-scoped in the source pipeline (keyed by txn ids). Pseudonymous
    (transaction ids + amount delta); no RLS. See ADR 010.
    """

    __tablename__ = "refund_pairs"
    __table_args__ = _SCHEMA

    refund_txn_id: Mapped[str] = mapped_column(Text, primary_key=True)
    purchase_txn_id: Mapped[str] = mapped_column(Text, nullable=False)
    match_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    amount_diff: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )


class Subscription(Base):
    """`analytics.subscriptions` — detected recurring subscriptions per user."""

    __tablename__ = "subscriptions"
    __table_args__ = _SCHEMA

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    merchant_id: Mapped[str] = mapped_column(Text, primary_key=True)
    merchant_name: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    cadence: Mapped[str] = mapped_column(Text, nullable=False)
    cadence_days: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default=text("'ACTIVE'"),
        comment="ACTIVE | CANCELLED | IRREGULAR | PRICE_CHANGED",
    )
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    next_expected_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    price_history: Mapped[list] = mapped_column(  # type: ignore[type-arg]
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )


class CashFlowForecast(Base):
    """`analytics.cash_flow_forecasts` — projected daily balance, per run."""

    __tablename__ = "cash_flow_forecasts"
    __table_args__ = _SCHEMA

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True, server_default=func.now()
    )
    forecast_days: Mapped[int] = mapped_column(Integer, nullable=False)
    daily_projections: Mapped[list] = mapped_column(  # type: ignore[type-arg]
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    confidence_level: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0"))
    known_stream_coverage: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    minimum_projected_balance: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)


# ---------------------------------------------------------------------------
# Insights (UB.md §8) — user-scoped (RLS)
# ---------------------------------------------------------------------------


class UserInsight(Base):
    """`analytics.user_insights` — risk + lifestyle + data-quality per user."""

    __tablename__ = "user_insights"
    __table_args__ = _SCHEMA

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    risk_score: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0"))
    risk_level: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'LOW'"), comment="LOW | MEDIUM | HIGH"
    )
    risk_trend: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default=text("'STABLE'"),
        comment="INCREASING | STABLE | DECREASING",
    )
    lifestyle_label: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="URBAN | SUBURBAN | SEMI_RURAL | RURAL"
    )
    lifestyle_confidence: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    data_completeness_score: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MonthlyRatio(Base):
    """`analytics.monthly_ratios` — expense-to-income ratios per user per month."""

    __tablename__ = "monthly_ratios"
    __table_args__ = _SCHEMA

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    month: Mapped[str] = mapped_column(Text, primary_key=True, comment="YYYY-MM")
    rent_to_income: Mapped[float | None] = mapped_column(Float, nullable=True)
    utilities_to_income: Mapped[float | None] = mapped_column(Float, nullable=True)
    super_to_income: Mapped[float | None] = mapped_column(Float, nullable=True)
    debt_to_income: Mapped[float | None] = mapped_column(Float, nullable=True)
    debt_bnpl_to_income: Mapped[float | None] = mapped_column(Float, nullable=True)
    income_strict: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    income_expanded: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )


class RedFlag(Base):
    """`analytics.red_flags` — behavioural-risk flag records per user."""

    __tablename__ = "red_flags"
    __table_args__ = _SCHEMA

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    flag_type: Mapped[str] = mapped_column(
        Text,
        primary_key=True,
        comment="PAYDAY_LOAN | GAMBLING | BNPL | DISHONOUR | LARGE_CASH",
    )
    raw_score: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0"))
    decayed_score: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0"))
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    last_occurrence: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    half_life_months: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("3"))


class AnomalyEvent(Base):
    """`analytics.anomaly_events` — per-transaction anomaly detections."""

    __tablename__ = "anomaly_events"
    __table_args__ = (
        Index("ix_anomaly_events_severity", "severity", "created_at"),
        _SCHEMA,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    transaction_id: Mapped[str] = mapped_column(Text, primary_key=True)
    anomaly_score: Mapped[float] = mapped_column(Float, nullable=False)
    severity: Mapped[str] = mapped_column(Text, nullable=False, comment="HIGH | MEDIUM | LOW")
    signals: Mapped[list] = mapped_column(  # type: ignore[type-arg]
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    notified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


# ---------------------------------------------------------------------------
# Cohort analytics (UB.md §8.6) — aggregate (no RLS) + per-user rank (RLS)
# ---------------------------------------------------------------------------


class CohortBenchmark(Base):
    """`analytics.cohort_benchmarks` — aggregate cohort stats. No user data."""

    __tablename__ = "cohort_benchmarks"
    __table_args__ = _SCHEMA

    cohort_key: Mapped[str] = mapped_column(
        Text, primary_key=True, comment="e.g. MIDDLE_INCOME:URBAN"
    )
    month: Mapped[str] = mapped_column(Text, primary_key=True, comment="YYYY-MM")
    category: Mapped[str] = mapped_column(Text, primary_key=True)
    median_spend: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    p25_spend: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    p75_spend: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class UserCohortRank(Base):
    """`analytics.user_cohort_rank` — a user's percentile within their cohort."""

    __tablename__ = "user_cohort_rank"
    __table_args__ = _SCHEMA

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    month: Mapped[str] = mapped_column(Text, primary_key=True)
    category: Mapped[str] = mapped_column(Text, primary_key=True)
    user_spend: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    cohort_median: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, server_default=text("0")
    )
    percentile_rank: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0"))


# ---------------------------------------------------------------------------
# Learning (UB.md §5.1-5.3)
# ---------------------------------------------------------------------------


class CorrectionEvent(Base):
    """`analytics.correction_events` — user category corrections (training signal).

    User-scoped (RLS) — carries user_id + transaction_id.
    """

    __tablename__ = "correction_events"
    __table_args__ = (
        Index("ix_correction_events_user_id", "user_id", "corrected_at"),
        _SCHEMA,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    transaction_id: Mapped[str] = mapped_column(Text, nullable=False)
    old_category: Mapped[str] = mapped_column(Text, nullable=False)
    new_category: Mapped[str] = mapped_column(Text, nullable=False)
    corrected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PendingPromotion(Base):
    """`analytics.pending_promotions` — AI->Tier2 promotion candidates. Global."""

    __tablename__ = "pending_promotions"
    __table_args__ = _SCHEMA

    merchant_id: Mapped[str] = mapped_column(Text, primary_key=True)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    user_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    agreement_rate: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0"))
    proposed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default=text("'pending'"),
        comment="pending | approved | rejected",
    )


class CalibrationSnapshot(Base):
    """`analytics.calibration_snapshots` — per-tier confidence calibration. Global."""

    __tablename__ = "calibration_snapshots"
    __table_args__ = _SCHEMA

    tier: Mapped[str] = mapped_column(Text, primary_key=True)
    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    expected_accuracy: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    observed_accuracy: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )


# ---------------------------------------------------------------------------
# Operations (UB.md §15) — global, no RLS
# ---------------------------------------------------------------------------


class PipelineRun(Base):
    """`analytics.pipeline_runs` — batch-stage execution metadata."""

    __tablename__ = "pipeline_runs"
    __table_args__ = _SCHEMA

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stage: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default=text("'running'"),
        comment="running | completed | failed",
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    classify_version: Mapped[str | None] = mapped_column(Text, nullable=True)
    transactions_processed: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    tier_breakdown: Mapped[dict] = mapped_column(  # type: ignore[type-arg]
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class DataQualityMetric(Base):
    """`analytics.data_quality_metrics` — per-partner ingestion quality. Global."""

    __tablename__ = "data_quality_metrics"
    __table_args__ = _SCHEMA

    banking_partner_id: Mapped[str] = mapped_column(Text, primary_key=True)
    metric_date: Mapped[date] = mapped_column(Date, primary_key=True)
    avg_description_length: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    structured_field_fill_rate: Mapped[float] = mapped_column(
        Float, nullable=False, server_default=text("0")
    )
    transaction_volume: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    anomalies_detected: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
