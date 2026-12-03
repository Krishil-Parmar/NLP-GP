"""`app` schema — operational tables.

User-scoped tables (those with a `user_id` column) get GUC-driven RLS in the
Alembic migration. Models here only describe the shape; RLS policies are SQL
side-effects of the migration, not model properties.

Soft FKs across schemas (e.g., `Transaction.source_consent_id` referencing
`consent.cdr_consents.id`) are intentionally unenforced at the DB level so
audit and consent records can outlive deleted user data per the data
retention policy.
"""

import uuid
from datetime import date, datetime, time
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
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from db_schema.base import Base


class User(Base):
    """`app.users` — application-side user record. Keyed by `supabase_user_id`
    (the JWT `sub` from Supabase Auth). Identity itself lives in Supabase Auth;
    this row holds profile + derived state.
    """

    __tablename__ = "users"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    supabase_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
        unique=True,
        comment="The Supabase Auth user id (JWT `sub`). Never surfaced to users.",
    )
    display_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class Category(Base):
    """`app.categories` — global category taxonomy. Not user-scoped (no RLS)."""

    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("name", name="uq_categories_name"),
        {"schema": "app"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Transaction(Base):
    """`app.transactions` — CDR-sourced + categorised. RLS by `user_id`.

    `source_consent_id` is a soft reference to `consent.cdr_consents.id`; no
    DB-level FK so consent records can outlive transactions and vice versa per
    the data retention policy.
    """

    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint(
            "source_consent_id",
            "provider_tx_id",
            name="uq_transactions_source_consent_provider_tx",
        ),
        Index(
            "ix_transactions_user_id_date",
            "user_id",
            "transaction_date",
        ),
        Index(
            "ix_transactions_idempotency_key",
            "idempotency_key",
        ),
        {"schema": "app"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_consent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment=(
            "Soft reference to consent.cdr_consents.id; no DB-level FK. "
            "NULL for manually-entered transactions (migration 0018)."
        ),
    )
    provider_tx_id: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment=(
            "Upstream CDR-provider transaction id (e.g. Basiq tx id). "
            "NULL for manually-entered transactions (migration 0018)."
        ),
    )
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    transaction_time: Mapped[time | None] = mapped_column(
        Time,
        nullable=True,
        comment=(
            "Local time of day, when the provider supplies a real one. NULL "
            "when the feed carries only a date — the common case. Midnight is "
            "never written as a stand-in for unknown."
        ),
    )
    amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 4),
        nullable=False,
        comment="Signed amount. Positive = credit, negative = debit.",
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    merchant_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    category_confidence: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4),
        nullable=True,
        comment="0.0-1.0 classifier confidence. Null = uncategorised or manual.",
    )

    # --- Categorizer classification metadata (migration 0003) -------------
    # Carried over from the standalone categorizer's DynamoDB transaction
    # store when DynamoDB was folded into this table. All nullable so the
    # column add is non-breaking for the Backend's existing reads.
    bank_account_id: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Provider-side bank account id this txn belongs to."
    )
    clean_description: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Normalised description used by the classifier tiers."
    )
    merchant_id: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Entity-resolution canonical merchant id (soft ref analytics.merchant_entities).",
    )
    base_type: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="DEBIT | CREDIT (signed-amount direction)."
    )
    tier: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Classification tier that produced category_id."
    )
    classify_version: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Version stamp of the classifier ruleset/model."
    )
    category_secondary_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.categories.id", ondelete="SET NULL"),
        nullable=True,
        comment="Secondary category for ambiguous multi-category merchants.",
    )
    ambiguity_flag: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    anomaly_score: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="0.0-1.0 anomaly score from the insights layer."
    )
    retry_eligible: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("false"),
        comment="True when a tier left this UNCATEGORIZED and a later sweep should retry.",
    )
    idempotency_key: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="hash(bank_account_id + provider_tx_id + amount + date) dedup key.",
    )

    # --- User-maintained columns (migration 0018) -------------------------
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="NULL = still needs review. Set when the user confirms the row.",
    )
    is_hidden: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("false"),
        comment="Excluded from spending totals. Still listed and still auditable.",
    )
    is_manual: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("false"),
        comment="Entered by the user rather than received from a provider.",
    )
    merchant_name_original: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment=(
            "Merchant name as received from the provider, preserved when the "
            "user renames merchant_name. NULL = never renamed."
        ),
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


class StsOutput(Base):
    """`app.sts_outputs` — Safe-to-Spend computation result. RLS by `user_id`.

    Multiple outputs per user over time (one per recompute). The current
    value is whichever has the latest `computed_at`.

    `anomaly_layer` is the Isolation Forest output. v1 product surface does
    NOT expose this to users; the column stays so the existing STS code can
    keep computing it for future use.
    """

    __tablename__ = "sts_outputs"
    __table_args__ = (
        Index(
            "ix_sts_outputs_user_computed",
            "user_id",
            "computed_at",
        ),
        {"schema": "app"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    safe_to_spend: Mapped[Decimal] = mapped_column(Numeric(15, 4), nullable=False)
    deterministic_layer: Mapped[Decimal] = mapped_column(Numeric(15, 4), nullable=False)
    bayesian_layer: Mapped[Decimal] = mapped_column(Numeric(15, 4), nullable=False)
    anomaly_layer: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 4),
        nullable=True,
        comment="Isolation Forest output. Not user-facing in v1.",
    )
    explanation: Mapped[dict | None] = mapped_column(  # type: ignore[type-arg]
        JSONB,
        nullable=True,
        comment="Per-layer breakdown for explainability + debugging.",
    )


class WorkerRun(Base):
    """`app.worker_runs` — idempotency ledger for SQS-triggered workers.

    Every worker invocation writes a row keyed by `job_id` (the SQS message
    deduplication id or a composed key) at start; the worker exits early on
    conflict. Not user-scoped — no RLS.
    """

    __tablename__ = "worker_runs"
    __table_args__ = {"schema": "app"}

    job_id: Mapped[str] = mapped_column(
        Text,
        primary_key=True,
        comment="SQS message id or composed key (e.g. 'refresh:<user>:<consent>').",
    )
    worker_name: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default=text("'running'"),
        comment="One of: running, completed, failed.",
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class DeviceToken(Base):
    """`app.device_tokens` — APNs / FCM push tokens, per user. RLS by `user_id`."""

    __tablename__ = "device_tokens"
    __table_args__ = (
        UniqueConstraint("user_id", "token", name="uq_device_tokens_user_token"),
        {"schema": "app"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    platform: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="One of: ios, android, web.",
    )
    token: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class NotificationLog(Base):
    """`app.notification_log` — the push-send ledger (ADR 016).

    One row per proposed notification. The UNIQUE `dedupe_key` is the
    idempotency anchor; frequency caps COUNT prior rows in a rolling window.
    Never stores amounts or merchant strings — metadata only, by design.
    """

    __tablename__ = "notification_log"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_notification_log_dedupe"),
        {"schema": "app"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(
        Text, nullable=False, comment="One of: weekly_wrap, sts_drop."
    )
    dedupe_key: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default=text("'pending'"),
        comment="pending | deferred | sent | failed | token_invalid | suppressed",
    )
    suppress_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deferred_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    device_token_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    fcm_message_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class NotificationPref(Base):
    """`app.notification_prefs` — per-kind push toggles. Absent row = enabled."""

    __tablename__ = "notification_prefs"
    __table_args__ = ({"schema": "app"},)

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    weekly_wrap_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    sts_drop_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class UserState(Base):
    """`app.user_state` — Jeff's working memory (JEFF_OVERHAUL.md §5).

    One JSONB State Block per user, rebuilt by the sts-engine pipeline at the
    tail of every recompute. The chat route reads exactly one row per turn;
    Jeff may only state dollar figures that appear in this block or a tool
    result. RLS by `user_id`.
    """

    __tablename__ = "user_state"
    __table_args__ = {"schema": "app"}

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    state: Mapped[dict] = mapped_column(JSONB, nullable=False)  # type: ignore[type-arg]
    built_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class JeffInsight(Base):
    """`app.jeff_insights` — Jeff's proactive insight queue (JEFF_OVERHAUL §7).

    Deliberately distinct from `analytics.user_insights` (risk/lifestyle
    scores). Generators insert scored `pending` rows; the card feed reads
    them and writes status transitions. `copy` is in-app/chat voice ONLY —
    push copy belongs to the ADR 016 notifications worker. RLS by `user_id`.
    """

    __tablename__ = "jeff_insights"
    __table_args__ = (
        Index(
            "ix_jeff_insights_user_pending",
            "user_id",
            "score",
            postgresql_where=text("status = 'pending'"),
        ),
        {"schema": "app"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    type: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment=(
            "One of: over, breach_imminent, anomaly, sub_creep, dup_charge, "
            "sts_risk, bill_ahead, win."
        ),
    )
    payload: Mapped[dict] = mapped_column(  # type: ignore[type-arg]
        JSONB, nullable=False, comment="Structured facts; every number sourced."
    )
    copy: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Jeff-voice text. In-app/chat only — never push."
    )
    score: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default=text("'pending'"),
        comment="pending | delivered | dismissed | acted | expired",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UserProfile(Base):
    """`app.user_profile` — thin chat-personalization profile (JEFF_OVERHAUL §8).

    Tone + cached pay facts + consent-confirmed `facts` from Jeff's
    `save_fact` tool. Goals stay in `goals.*`; push prefs stay in
    `app.notification_prefs`. RLS by `user_id`.
    """

    __tablename__ = "user_profile"
    __table_args__ = {"schema": "app"}

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    display_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    tone: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default=text("'casual'"),
        comment="casual | direct | gentle",
    )
    next_pay_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    facts: Mapped[list] = mapped_column(  # type: ignore[type-arg]
        JSONB,
        nullable=False,
        server_default=text("'[]'::jsonb"),
        comment="save_fact() entries — only what the user explicitly confirmed.",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class DashboardLayout(Base):
    """`app.dashboard_layout` — which dashboard widgets a user shows, in order
    (migration 0016).

    Server-held rather than device-local because Velm runs on iPhone, iPad and
    the web: the arrangement has to follow the user across clients.

    `widgets` is an ordered array of `{"id": str, "enabled": bool}`. The list
    position IS the display order. The id vocabulary is owned by the client
    registry, not by this schema — see the migration for why. RLS by `user_id`.
    """

    __tablename__ = "dashboard_layout"
    __table_args__ = {"schema": "app"}

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    widgets: Mapped[list] = mapped_column(  # type: ignore[type-arg]
        JSONB,
        nullable=False,
        comment="Ordered [{id, enabled}]. Position is the display order.",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class MarketWatchlist(Base):
    """`app.market_watchlist` — ASX symbols a user tracks (migration 0017).

    One row per (user, symbol); `position` carries the user's arrangement.
    No prices are stored — quotes are shared across users, cached in Redis and
    refetched from the vendor. RLS by `user_id`.
    """

    __tablename__ = "market_watchlist"
    __table_args__ = {"schema": "app"}

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    symbol: Mapped[str] = mapped_column(
        Text,
        primary_key=True,
        comment="ASX code, 2-5 uppercase alphanumerics.",
    )
    position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("0"),
        comment="Display order within the user's watchlist.",
    )
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class Tag(Base):
    """`app.tags` — user-defined labels, orthogonal to the category taxonomy.

    Categories answer "what kind of spending is this" and are single-valued and
    global. Tags answer "what is this *for*" — deductible, reimbursable, the
    Bali trip — are many-per-transaction, and belong to one user. Conflating
    the two produces a category tree that grows a branch per user intention.

    `color` is a token name the client resolves against `AppColorScheme`, never
    a hex string: a stored hex is a colour the app cannot re-theme, and Velm
    ships light and OLED dark.
    """

    __tablename__ = "tags"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    color: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default=text("'slate'"),
        comment="AppColorScheme token name: slate | green | amber | red | blue | violet.",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TransactionTag(Base):
    """`app.transaction_tags` — many-to-many between transactions and tags.

    Carries its own `user_id` so the RLS policy is a column comparison rather
    than a subquery through two parent tables. A policy that joins to establish
    ownership runs that join on every row of every query touching the table.
    """

    __tablename__ = "transaction_tags"
    __table_args__ = {"schema": "app"}

    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.transactions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.tags.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TransactionSplit(Base):
    """`app.transaction_splits` — one transaction's amount across categories.

    A separate table rather than child rows in `app.transactions`, because
    child rows would double-count in every aggregate that has not been taught
    about them (migration 0018 documents the nine). The transaction keeps its
    authoritative amount; split-aware consumers LEFT JOIN here and coalesce.

    Legs summing to the transaction amount is a backend-enforced invariant, not
    a database constraint — a cross-row sum needs a trigger, and a trigger
    firing per row rejects the legitimate intermediate states of a multi-row
    insert.
    """

    __tablename__ = "transaction_splits"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    transaction_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.transactions.id", ondelete="CASCADE"),
        nullable=False,
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 4),
        nullable=False,
        comment="Signed, same convention as the parent transaction. Never zero.",
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TransactionRule(Base):
    """`app.transaction_rules` — user-authored if/then automation.

    `criteria` and `actions` are JSONB because both are open sets that will
    grow, and a rule is only ever read whole — nothing queries for "rules whose
    amount operator is Between" without wanting the rest of the rule.

    `position` makes conflicting rules resolvable: they apply top to bottom, the
    user can see that order and reorder it. Rules with implicit precedence are
    rules nobody trusts, and a user who does not trust their rules turns them
    off.
    """

    __tablename__ = "transaction_rules"
    __table_args__ = {"schema": "app"}

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    criteria: Mapped[dict] = mapped_column(JSONB, nullable=False)
    actions: Mapped[dict] = mapped_column(JSONB, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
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


class Conversation(Base):
    """`app.conversations` — a saved Jeff chat thread (ADR 021).

    Chat was stateless until now: the client held the transcript and posted the
    last 20 turns each request. Persisting it server-side is what lets a
    conversation follow the user between phone, iPad and web — and is what makes
    the transcript personal information, hence FORCE RLS by `user_id` and a
    CASCADE to `app.users` so `app.delete_user_data()` reaches it unchanged.

    The five-per-user cap is enforced in the API, not by a constraint: a sixth
    create answers 409 with the existing five so the user picks what to replace.
    A trigger evicting the oldest would silently delete someone's financial
    history.
    """

    __tablename__ = "conversations"
    __table_args__ = (
        Index("ix_conversations_user_recent", "user_id", "updated_at"),
        {"schema": "app"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class ConversationMessage(Base):
    """`app.conversation_messages` — one turn of a saved thread (ADR 021).

    `user_id` is denormalised from the parent deliberately. RLS wants a
    predicate it can evaluate per row; keying the policy off a subquery into
    `app.conversations` would run that subquery per row and make this table's
    isolation depend on the parent policy resolving first. A plain column keeps
    the isolation self-contained.

    `role` uses the v1 wire vocabulary (`user` | `model`) rather than
    Bedrock's (`user` | `assistant`), matching `api_contracts.v1.ai.ChatTurn`
    so the stored transcript and the shipped app speak the same language.

    Read this table ordered by `seq`, never by `created_at`: a question and its
    answer are written in one transaction and Postgres' `now()` is
    transaction-stable, so they share a timestamp exactly.
    """

    __tablename__ = "conversation_messages"
    __table_args__ = (
        Index("ix_conversation_messages_thread", "conversation_id", "seq"),
        {"schema": "app"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    seq: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        server_default=text("nextval('app.conversation_messages_seq_seq')"),
        comment="Monotonic order within the transcript. Order by this, not created_at.",
    )
    role: Mapped[str] = mapped_column(Text, nullable=False, comment="'user' | 'model'")
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
