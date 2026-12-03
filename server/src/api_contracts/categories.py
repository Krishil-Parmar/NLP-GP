"""Canonical category taxonomy and spend classification.

This module is the **single source of truth** for category names and for what
each category means economically. Three places previously carried their own
copy of the taxonomy and drifted:

  - ``services/categorizer/models/enums.py``      (what the classifier may emit)
  - ``services/categorizer/infrastructure/bedrock.py`` (the Tier-4 allow-list)
  - ``packages/db-schema/migrations/.../seed_categories`` (the FK target)

They must all agree: a classifier that emits a name absent from
``app.categories`` raises ``UnknownCategoryError`` on insert, by design. The
first two now derive from here; the migration necessarily hardcodes its own
snapshot (migrations are immutable and must not import moving code), and
``services/categorizer/tests`` asserts the two stay in agreement.

Adding a category is therefore three coordinated steps:
  1. add it here, with a ``SpendClass``
  2. add a Tier-1 regex / Tier-3 keyword so something can actually match it
  3. add a **new** seed migration (never edit a committed one)

## Why SpendClass exists

"How much did I spend this month?" is not the sum of all debits. For an adult
with a mortgage, an offset account and a share portfolio, that sum includes a
$3,200 mortgage payment and a $2,000 investment transfer — neither of which is
spending in any sense the user means. Summing every DEBIT category was correct
enough for a student with rent and groceries and is visibly wrong here.
"""

from __future__ import annotations

from enum import StrEnum


class SpendClass(StrEnum):
    """What a debit category means economically."""

    CONSUMPTION = "CONSUMPTION"
    """Money consumed. This is what "how much did I spend" means."""

    COMMITTED = "COMMITTED"
    """Recurring obligations that cannot be changed this month: housing, tax,
    insurance, debt service. Real outflow, but not discretionary."""

    WEALTH = "WEALTH"
    """Money moved to the user's future self — investments, super, offset.
    Counting this as spending punishes the exact behaviour we want."""

    TRANSFER = "TRANSFER"
    """Movement between the user's own accounts. Not an outflow at all in net
    terms, but indistinguishable from a payment to a third party in the CDR
    feed, so it is tracked separately rather than netted out."""

    FEE = "FEE"
    """Penalties and high-cost credit. Small amounts, outsized signal."""


# --- DEBIT ------------------------------------------------------------------
# Ordered by SpendClass so the economic meaning is visible at a glance.
DEBIT_SPEND_CLASS: dict[str, SpendClass] = {
    # Consumption
    "GROCERIES": SpendClass.CONSUMPTION,
    "EATING_OUT": SpendClass.CONSUMPTION,
    "ENTERTAINMENT": SpendClass.CONSUMPTION,
    "SHOPPING": SpendClass.CONSUMPTION,
    "CLOTHING": SpendClass.CONSUMPTION,
    "GIFTS": SpendClass.CONSUMPTION,
    "SPORTS_FITNESS": SpendClass.CONSUMPTION,
    "TRANSPORT": SpendClass.CONSUMPTION,
    "FUEL": SpendClass.CONSUMPTION,
    "TRAVEL": SpendClass.CONSUMPTION,
    "PETS": SpendClass.CONSUMPTION,
    "HEALTH": SpendClass.CONSUMPTION,
    "EDUCATION": SpendClass.CONSUMPTION,
    "CASH_WITHDRAWAL": SpendClass.CONSUMPTION,
    "GAMBLING": SpendClass.CONSUMPTION,
    "PROFESSIONAL_FEES": SpendClass.CONSUMPTION,  # accountant, adviser, legal
    # Committed — the adult fixed base
    "RENT": SpendClass.COMMITTED,
    "MORTGAGE": SpendClass.COMMITTED,
    "UTILITIES": SpendClass.COMMITTED,
    "CHILDCARE": SpendClass.COMMITTED,
    "INSURANCE": SpendClass.COMMITTED,
    "INSURANCE_HEALTH": SpendClass.COMMITTED,
    "INSURANCE_LIFE": SpendClass.COMMITTED,
    "LOAN_REPAYMENT": SpendClass.COMMITTED,
    "CREDIT_CARD_PAYMENT": SpendClass.COMMITTED,
    "BNPL": SpendClass.COMMITTED,
    "TAX": SpendClass.COMMITTED,
    "HECS_HELP": SpendClass.COMMITTED,
    # Wealth — money to the future self
    "INVESTING": SpendClass.WEALTH,
    "SUPER_CONTRIBUTION": SpendClass.WEALTH,
    "OFFSET_TRANSFER": SpendClass.WEALTH,
    # Transfer
    "TRANSFER_OUT": SpendClass.TRANSFER,
    # Fees
    "DISHONOUR_FEE": SpendClass.FEE,
    "PAYDAY_LOAN": SpendClass.FEE,
    # Catch-all. Deliberately CONSUMPTION: an unknown debit is more likely a
    # purchase than a mortgage, and under-reporting spend is the worse error.
    "UNCATEGORIZED": SpendClass.CONSUMPTION,
}

DEBIT_CATEGORIES: frozenset[str] = frozenset(DEBIT_SPEND_CLASS)

CREDIT_CATEGORIES: frozenset[str] = frozenset(
    {
        "SALARY",
        "GOVERNMENT",
        "INTEREST_DIVIDENDS",
        "REFUND",
        "TRANSFER_IN",
        "SUPERANNUATION",
        "OTHER_INCOME",
        "UNCATEGORIZED",
    }
)

# Categories added for the adult product, on top of the original taxonomy.
# The seed migration that introduces them asserts against this set.
ADULT_ADDITIONS: frozenset[str] = frozenset(
    {
        "HECS_HELP",
        "CREDIT_CARD_PAYMENT",
        "OFFSET_TRANSFER",
        "PROFESSIONAL_FEES",
        "INSURANCE_HEALTH",
        "INSURANCE_LIFE",
    }
)


def spend_class(category: str | None) -> SpendClass:
    """Classify a debit category. Unknown/missing → CONSUMPTION.

    Falls back rather than raising: a category that reaches here without a
    mapping is a taxonomy bug, but silently dropping it from the user's spend
    total would be a worse one.
    """
    if not category:
        return SpendClass.CONSUMPTION
    return DEBIT_SPEND_CLASS.get(category, SpendClass.CONSUMPTION)


def categories_in(*classes: SpendClass) -> frozenset[str]:
    """Every debit category belonging to any of ``classes``."""
    wanted = set(classes)
    return frozenset(c for c, k in DEBIT_SPEND_CLASS.items() if k in wanted)


#: Categories excluded from "discretionary spend". Everything the user cannot
#: change this month, plus money that did not leave their net position.
NON_DISCRETIONARY: frozenset[str] = categories_in(
    SpendClass.COMMITTED, SpendClass.WEALTH, SpendClass.TRANSFER
)
