"""Jeff insight generators — pipeline stage 6 (docs/JEFF_OVERHAUL.md §7).

Copied from Velm-Main ``services/sts-engine/src/sts_engine_service/flows/insights.py``:
the pure detection half (scoring + ``generate_candidates``) VERBATIM. The
persistence half (``generate_and_store_insights``, novelty decay) is replaced by
``backend.demo.pipeline``, which stores the candidates for the one demo user.

Original docstring follows.

Detection is deterministic, delivery is generative: pure SQL/Python over
tables the pipeline already maintains, zero LLM involvement. Runs inside
``recompute_and_persist`` right before the State Block build, so the block's
``top_insight`` is current the moment Jeff answers.

v1 generators (all six inside migration 0014's type CHECK):

  * ``over``            — spent > budget this month
  * ``breach_imminent`` — pace projection crosses the budget before month end
  * ``sub_creep``       — subscription price increased (analytics already
                          detects it — ``status='PRICE_CHANGED'``)
  * ``bill_ahead``      — recurring bill due within 5 days
  * ``dup_charge``      — same merchant + same amount within 48 h
  * ``win``             — category under budget two consecutive prior months

Deliberately NOT generated in v1: ``anomaly`` (Isolation Forest is not
user-facing in v1 — sts-engine CLAUDE.md; re-enabling is a product decision)
and ``sts_risk`` (the acute case already ships as the ADR 016 ``sts_drop``
push; a card duplicate would double-alarm).

Fatigue control at the source: a candidate whose (type, subject key) already
produced an insight in the last 14 days is dropped (novelty decay), and
pending rows older than 14 days are expired. Push is NOT this module's
business — insights surface as in-app cards + chat openers only (ADR 016
owns push).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from backend.demo.state_build import _money, _months_back

NOVELTY_DAYS = 14
BILL_LOOKAHEAD_DAYS = 5
DUP_WINDOW_DAYS = 2
# $25: a duplicate below this is noise at adult transaction sizes (ADR 020).
DUP_MIN_DOLLARS = Decimal("25")
# Projection needs a few days of signal before it's meaningful.
BREACH_MIN_DAY = 7

# Deterministic scoring (JEFF_OVERHAUL §7.2, v1: base-per-type + dollar
# impact; engagement_prior arrives in Phase 4).
_BASE_SCORE = {
    "bill_ahead": 0.50,
    "dup_charge": 0.50,
    "over": 0.45,
    "breach_imminent": 0.40,
    "sub_creep": 0.35,
    "win": 0.30,
}


# Dollar impact saturates here. At $500 a $3,000 mortgage anomaly ranked
# identically to a $500 one, so the most consequential insight could never
# outrank a mild one. $2,500 spans the adult range (ADR 020).
_IMPACT_SATURATION = 2500.0
_IMPACT_MAX = 0.4


def _score(type_: str, dollars: Decimal) -> float:
    impact = min(float(dollars) / _IMPACT_SATURATION, 1.0) * _IMPACT_MAX
    return round(_BASE_SCORE[type_] + impact, 4)


def engagement_multipliers(history: list[tuple[str, str, int]]) -> dict[str, float]:
    """Per-type engagement prior (JEFF_OVERHAUL §7.2 w5) from this user's own
    card history: acted is a strong yes, delivered a mild yes, dismissed a no.
    Laplace-smoothed so no history → 1.0; range ~[0.76, 1.24]."""
    counts: dict[str, dict[str, int]] = {}
    for type_, status, count in history:
        counts.setdefault(type_, {})[status] = count
    multipliers: dict[str, float] = {}
    for type_, by_status in counts.items():
        acted = by_status.get("acted", 0)
        delivered = by_status.get("delivered", 0)
        dismissed = by_status.get("dismissed", 0)
        prior = (1 + acted + 0.3 * delivered) / (2 + acted + delivered + dismissed)
        multipliers[type_] = round(0.76 + 0.48 * prior, 4)
    return multipliers


def _days_in_month(day: date) -> int:
    year, month = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
    return (date(year, month, 1) - date(day.year, day.month, 1)).days


def generate_candidates(
    *,
    today: date,
    month_rows: list[tuple[str, Decimal]],
    budgets: dict[str, Decimal],
    prior_rows: list[tuple[str, str, Decimal]],
    bills: list[tuple[str, Decimal, date]],
    price_changed_subs: list[tuple[str, Decimal, Any, float]],
    dup_pairs: list[tuple[str, Decimal, date, date]],
) -> list[dict[str, Any]]:
    """Pure detection: rows in, scored candidates out. ``k`` is the novelty
    subject key; every payload number is an exact 2-dp string."""
    candidates: list[dict[str, Any]] = []
    spent_by_cat = {category: Decimal(str(net)) for category, net in month_rows}

    # over / breach_imminent — one insight per category, over wins.
    day = today.day
    days_in_month = _days_in_month(today)
    for category, budget in budgets.items():
        spent = spent_by_cat.get(category, Decimal("0"))
        if budget <= 0:
            continue
        if spent > budget:
            over_by = spent - budget
            candidates.append(
                {
                    "type": "over",
                    "payload": {
                        "k": category,
                        "cat": category,
                        "b": _money(budget),
                        "s": _money(spent),
                        "over_by": _money(over_by),
                    },
                    "score": _score("over", over_by),
                }
            )
        elif day >= BREACH_MIN_DAY:
            projected = spent / day * days_in_month
            if projected > budget:
                overshoot = projected - budget
                candidates.append(
                    {
                        "type": "breach_imminent",
                        "payload": {
                            "k": category,
                            "cat": category,
                            "b": _money(budget),
                            "s": _money(spent),
                            "projected": _money(projected),
                            "days_left": days_in_month - day,
                        },
                        "score": _score("breach_imminent", overshoot),
                    }
                )

    # sub_creep — analytics already detected the price change.
    for merchant, amount, price_history, cadence_days in price_changed_subs:
        old: Decimal | None = None
        try:
            amounts = [entry["amount"] for entry in price_history if "amount" in entry]
            if amounts:
                old = Decimal(str(amounts[0]))
        except (TypeError, KeyError):
            old = None
        delta = (Decimal(str(amount)) - old) if old is not None else Decimal("0")
        if old is not None and delta <= 0:
            continue  # price went down or unchanged — not creep
        annualized = (
            delta * Decimal(str(round(365 / cadence_days, 2)))
            if cadence_days and delta > 0
            else delta
        )
        payload: dict[str, Any] = {"k": merchant, "merch": merchant, "new": _money(amount)}
        if old is not None:
            payload["old"] = _money(old)
            payload["annualized"] = _money(annualized)
        candidates.append(
            {"type": "sub_creep", "payload": payload, "score": _score("sub_creep", delta)}
        )

    # bill_ahead — due soon, not yet paid this cycle.
    for payee, amount, due in bills:
        candidates.append(
            {
                "type": "bill_ahead",
                "payload": {
                    "k": payee,
                    "name": payee,
                    "amt": _money(amount),
                    "due": due.isoformat(),
                },
                "score": _score("bill_ahead", Decimal(str(amount))),
            }
        )

    # dup_charge — same merchant + amount within the window.
    for merchant, amount, first_date, second_date in dup_pairs:
        candidates.append(
            {
                "type": "dup_charge",
                "payload": {
                    "k": f"{merchant}:{_money(-Decimal(str(amount)))}",
                    "merch": merchant,
                    "amt": _money(-Decimal(str(amount))),
                    "dates": [first_date.isoformat(), second_date.isoformat()],
                },
                "score": _score("dup_charge", -Decimal(str(amount))),
            }
        )

    # win — under 90% of budget in BOTH of the two prior full months.
    prior_months = {_months_back(today, 2), _months_back(today, 1)}
    spent_prior: dict[str, dict[str, Decimal]] = {}
    for month, category, net in prior_rows:
        if month in prior_months:
            spent_prior.setdefault(category, {})[month] = Decimal(str(net))
    for category, budget in budgets.items():
        by_month = spent_prior.get(category, {})
        if len(by_month) == len(prior_months) and all(
            spent < budget * Decimal("0.9") for spent in by_month.values()
        ):
            candidates.append(
                {
                    "type": "win",
                    "payload": {
                        "k": category,
                        "cat": category,
                        "b": _money(budget),
                        "months": sorted(prior_months),
                    },
                    "score": _score("win", Decimal("0")),
                }
            )

    return candidates
