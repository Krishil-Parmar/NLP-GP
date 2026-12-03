"""``uv run python -m backend.demo.seed`` → a fresh demo database.

Drops and recreates the four schemas Jeff reads (app, analytics, sts, goals),
creates the tables from the vendored Velm models, loads the synthetic persona,
then runs the pipeline to derive rollups, safe-to-spend, insight cards and the
State Block.

Velm builds its schema with 22+ Alembic migrations that also create roles, RLS
policies, grants and the consent/audit schemas. None of that is reachable by
Jeff or needed by a single-user local demo, so the demo creates just the tables,
straight from the same SQLAlchemy models the migrations are generated from.

Re-running is safe and resets everything, saved conversations included.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, time

import structlog
from db_schema import Base
from db_schema.models import analytics, app, goals, sts
from sqlalchemy import insert, text
from sqlalchemy.ext.asyncio import AsyncEngine

from backend.adapters.db import make_engine, make_session_factory
from backend.config import Settings
from backend.demo.persona import Persona, build_persona
from backend.demo.pipeline import rebuild_derived

logger = structlog.get_logger(__name__)

SCHEMAS = ("app", "analytics", "sts", "goals")

# Every table Jeff's routes, tools and the demo pipeline touch, and nothing else.
TABLES = [
    app.User.__table__,
    app.Category.__table__,
    app.Transaction.__table__,
    app.TransactionSplit.__table__,
    app.StsOutput.__table__,
    app.UserState.__table__,
    app.UserProfile.__table__,
    app.JeffInsight.__table__,
    app.Conversation.__table__,
    app.ConversationMessage.__table__,
    analytics.MonthlySpending.__table__,
    analytics.Subscription.__table__,
    sts.Bill.__table__,
    sts.IncomeStream.__table__,
    sts.BudgetOverride.__table__,
    goals.Goal.__table__,
]


async def create_schema(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        for schema in SCHEMAS:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
        # `ConversationMessage.seq` defaults to this sequence; in Velm,
        # migration 0021 creates it (a BIGSERIAL, so a question and its answer
        # never tie on created_at, ADR 021 "transcript ordering").
        await conn.execute(text("CREATE SEQUENCE app.conversation_messages_seq_seq"))
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)


async def load_persona(engine: AsyncEngine, user_id: uuid.UUID, persona: Persona) -> None:
    now = datetime.now(UTC)
    async with engine.begin() as conn:
        await conn.execute(
            insert(app.User).values(
                id=user_id, supabase_user_id=uuid.uuid5(user_id, "demo-sub"),
                display_name=persona.display_name,
            )
        )
        await conn.execute(
            insert(app.UserProfile).values(
                user_id=user_id, display_name=persona.display_name, tone=persona.tone,
                next_pay_date=persona.next_pay,
            )
        )

        category_ids = {name: uuid.uuid4() for name in persona.categories}
        await conn.execute(
            insert(app.Category), [{"id": cid, "name": n} for n, cid in category_ids.items()]
        )

        await conn.execute(
            insert(app.Transaction),
            [
                {
                    "user_id": user_id,
                    "transaction_date": t.day,
                    "transaction_time": t.at,
                    "amount": t.amount,
                    "description": t.description,
                    "clean_description": t.merchant,
                    "merchant_name": t.merchant,
                    "category_id": category_ids[t.category],
                    "category_confidence": 0.95,
                    "base_type": "DEBIT" if t.amount < 0 else "CREDIT",
                    "bank_account_id": "demo-everyday",
                    "provider_tx_id": f"demo-{i:05d}",
                    "tier": "demo",
                    "reviewed_at": now,
                }
                for i, t in enumerate(persona.transactions)
            ],
        )

        # Two statements, not one executemany: the rows set different columns.
        await conn.execute(
            insert(sts.IncomeStream).values(
                user_id=user_id, stream_type="salary", is_primary=True,
                avg_amount=persona.salary, interval_median=persona.pay_interval_days,
                regularity="fortnightly", next_pay_date=persona.next_pay,
                confidence=0.98, last_seen_at=now,
            )
        )
        await conn.execute(
            insert(sts.IncomeStream).values(
                user_id=user_id, stream_type="dividend", is_primary=False,
                avg_amount=persona.dividend_avg, amount_cv=0.12,
                interval_median=91, regularity="quarterly", confidence=0.82,
            )
        )
        await conn.execute(
            insert(sts.Bill),
            [
                {
                    "user_id": user_id, "payee": b.payee, "category": b.category,
                    "amount": b.amount, "recurrence_days": b.recurrence_days,
                    "confidence": b.confidence, "next_due_date": b.next_due, "paid": False,
                }
                for b in persona.bills
            ],
        )
        await conn.execute(
            insert(sts.BudgetOverride),
            [
                {"user_id": user_id, "category": category, "monthly_cap": cap}
                for category, cap in persona.budgets.items()
            ],
        )
        await conn.execute(
            insert(analytics.Subscription),
            [
                {
                    "user_id": user_id, "merchant_id": s.merchant_id,
                    "merchant_name": s.merchant, "amount": s.amount, "cadence": s.cadence,
                    "cadence_days": s.cadence_days, "status": s.status,
                    "first_seen": datetime.combine(s.first_seen, time(0), UTC),
                    "last_seen": datetime.combine(s.last_seen, time(0), UTC),
                    "next_expected_date": s.next_expected, "price_history": s.price_history,
                }
                for s in persona.subscriptions
            ],
        )
        await conn.execute(
            insert(goals.Goal),
            [
                {
                    "user_id": user_id, "title": g.title, "target_amount": g.target,
                    "saved_amount": g.saved, "icon": g.icon, "target_date": g.target_date,
                    "forecast_eta": g.forecast_eta,
                }
                for g in persona.goals
            ],
        )


async def seed(settings: Settings | None = None) -> dict[str, object]:
    settings = settings or Settings()
    engine = make_engine(settings.database_url)
    try:
        persona = build_persona()
        await create_schema(engine)
        await load_persona(engine, settings.demo_user_id, persona)
        block = await rebuild_derived(make_session_factory(engine), settings.demo_user_id)
    finally:
        await engine.dispose()
    logger.info(
        "demo_seeded",
        transactions=len(persona.transactions),
        first=persona.transactions[0].day.isoformat(),
        last=persona.transactions[-1].day.isoformat(),
    )
    return block


def main() -> None:
    import json

    block = asyncio.run(seed())
    print("\nState Block Jeff will see:\n")
    print(json.dumps(block, indent=2))


if __name__ == "__main__":
    main()
