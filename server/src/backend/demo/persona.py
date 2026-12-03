"""The synthetic demo persona: Sam, Sydney, mortgage + offset, fortnightly pay.

Pure Python, no database. :func:`build_persona` returns every row the seed
inserts, generated deterministically from ``today`` (same day in, same data
out), so the figures Jeff quotes are reproducible between runs.

Shape of the finances, per month on average:

    income      ~$8,500   fortnightly salary + quarterly ETF distributions
    committed   ~$3,500   mortgage, utilities, insurance, council rates, water
    wealth      ~$1,100   offset sweeps each payday + a monthly ETF buy
    consumption ~$3,000   groceries, eating out, fuel, shopping, subscriptions...

Two things are planted on purpose so the demo has something to talk about:
a concert ticket early in the current month that tips ENTERTAINMENT over
budget, and a Spotify price rise two months ago (``sub_creep``). Everything
else is ordinary noise, and none of it is real: every merchant amount and
date is generated here.
"""

from __future__ import annotations

import calendar
import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from api_contracts.categories import CREDIT_CATEGORIES, DEBIT_CATEGORIES

# Anchor for the fortnightly payday (a Thursday). Paydays are every 14 days
# from here in both directions.
_PAY_ANCHOR = date(2026, 1, 8)
SALARY = Decimal("3920.00")
OFFSET_SWEEP = Decimal("300.00")

BUDGETS: dict[str, Decimal] = {
    "GROCERIES": Decimal("800.00"),
    "EATING_OUT": Decimal("550.00"),
    "SHOPPING": Decimal("350.00"),
    "ENTERTAINMENT": Decimal("150.00"),
    "FUEL": Decimal("220.00"),
    "TRANSPORT": Decimal("150.00"),
    "CLOTHING": Decimal("150.00"),
}


@dataclass(frozen=True)
class Txn:
    day: date
    amount: Decimal  # signed: negative = debit
    merchant: str
    description: str
    category: str
    at: time | None = None


@dataclass(frozen=True)
class BillSpec:
    payee: str
    category: str
    amount: Decimal
    recurrence_days: int
    confidence: Decimal
    next_due: date


@dataclass(frozen=True)
class SubSpec:
    merchant_id: str
    merchant: str
    amount: Decimal
    cadence: str
    cadence_days: float
    status: str
    first_seen: date
    last_seen: date
    next_expected: date
    price_history: list[dict[str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class GoalSpec:
    title: str
    target: Decimal
    saved: Decimal
    icon: str
    target_date: date | None
    forecast_eta: date | None


@dataclass(frozen=True)
class Persona:
    display_name: str
    tone: str
    next_pay: date
    transactions: list[Txn]
    bills: list[BillSpec]
    subscriptions: list[SubSpec]
    goals: list[GoalSpec]
    budgets: dict[str, Decimal]
    salary: Decimal
    pay_interval_days: int
    dividend_avg: Decimal

    @property
    def categories(self) -> list[str]:
        return sorted(DEBIT_CATEGORIES | CREDIT_CATEGORIES)


def _money(value: float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


def _add_months(day: date, months: int) -> date:
    month_index = day.month - 1 + months
    year, month = day.year + month_index // 12, month_index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _on(month_start: date, dom: int) -> date:
    """``dom`` of the month, clamped to its length."""
    last = calendar.monthrange(month_start.year, month_start.month)[1]
    return month_start.replace(day=min(dom, last))


def _paydays(start: date, end: date) -> list[date]:
    offset = (start - _PAY_ANCHOR).days % 14
    first = start + timedelta(days=(14 - offset) % 14)
    return [first + timedelta(days=14 * i) for i in range(((end - first).days // 14) + 1)]


class _Gen:
    def __init__(self, today: date, months: int, seed: int) -> None:
        self.today = today
        self.start = _add_months(today.replace(day=1), -months)
        self.rng = random.Random(seed)
        self.txns: list[Txn] = []

    # -- helpers ---------------------------------------------------------------
    def add(
        self,
        day: date,
        amount: float | Decimal,
        merchant: str,
        category: str,
        *,
        description: str | None = None,
        at: time | None = None,
    ) -> None:
        if self.start <= day <= self.today:
            self.txns.append(
                Txn(
                    day=day,
                    amount=_money(float(amount)),
                    merchant=merchant,
                    description=description or merchant.upper(),
                    category=category,
                    at=at,
                )
            )

    def days(self) -> list[date]:
        return [
            self.start + timedelta(days=i) for i in range((self.today - self.start).days + 1)
        ]

    def months(self) -> list[date]:
        out, cursor = [], self.start
        while cursor <= self.today:
            out.append(cursor)
            cursor = _add_months(cursor, 1)
        return out

    def clock(self, lo: int, hi: int) -> time:
        return time(self.rng.randint(lo, hi), self.rng.choice([0, 7, 12, 18, 24, 33, 41, 52]))

    def amount(self, lo: float, hi: float) -> float:
        return round(self.rng.uniform(lo, hi), 2)

    # -- the household ---------------------------------------------------------
    def income_and_wealth(self) -> None:
        for payday in _paydays(self.start, self.today):
            self.add(
                payday, SALARY, "Harbourline Analytics", "SALARY",
                description="SALARY HARBOURLINE ANALYTICS PTY LTD",
            )
            self.add(
                payday, -OFFSET_SWEEP, "Offset account", "OFFSET_TRANSFER",
                description="TRANSFER TO HOME LOAN OFFSET",
            )
        for month in self.months():
            self.add(_on(month, 15), -500, "Vanguard Personal Investor", "INVESTING",
                     description="VANGUARD PERSONAL INVESTOR BPAY")
            if month.month in (1, 4, 7, 10):
                self.add(_on(month, 16), self.amount(84, 112), "Vanguard distribution",
                         "INTEREST_DIVIDENDS", description="VAS DISTRIBUTION")

    def commitments(self) -> None:
        for month in self.months():
            self.add(_on(month, 1), -2650, "Westpac Home Loan", "MORTGAGE",
                     description="HOME LOAN REPAYMENT")
            self.add(_on(month, 3), -186.40, "Bupa", "INSURANCE_HEALTH",
                     description="BUPA HEALTH INSURANCE DD")
            self.add(_on(month, 5), -89, "Aussie Broadband", "UTILITIES")
            self.add(_on(month, 9), -112.50, "NRMA Insurance", "INSURANCE",
                     description="NRMA CAR INSURANCE DD")
            winter = month.month in (6, 7, 8)
            self.add(_on(month, 12), -(self.amount(175, 205) if winter else self.amount(118, 152)),
                     "AGL Energy", "UTILITIES", description="AGL ELECTRICITY")
            self.add(_on(month, 20), -(self.amount(88, 104) if winter else self.amount(52, 70)),
                     "Origin Gas", "UTILITIES", description="ORIGIN ENERGY GAS")
            self.add(_on(month, 22), -65, "Telstra", "UTILITIES", description="TELSTRA MOBILE")
            if month.month in (2, 5, 8, 11):
                self.add(_on(month, 28), -482, "Inner West Council", "UTILITIES",
                         description="COUNCIL RATES BPAY")
            if month.month in (1, 4, 7, 10):
                self.add(_on(month, 18), -96.20, "Sydney Water", "UTILITIES",
                         description="SYDNEY WATER BPAY")

    def subscriptions(self) -> None:
        spotify_rise = _add_months(self.today.replace(day=1), -2)
        for month in self.months():
            self.add(_on(month, 2), -4.49, "Apple iCloud", "ENTERTAINMENT",
                     description="APPLE.COM/BILL ICLOUD")
            self.add(_on(month, 7), -18.99, "Netflix", "ENTERTAINMENT")
            self.add(_on(month, 11), -(15.99 if month >= spotify_rise else 13.99), "Spotify",
                     "ENTERTAINMENT", description="SPOTIFY P2F4A9")
            self.add(_on(month, 24), -15.99, "Disney Plus", "ENTERTAINMENT")
        gym = self.start + timedelta(days=(0 - self.start.weekday()) % 7)  # first Monday
        while gym <= self.today:
            self.add(gym, -32.95, "Anytime Fitness", "SPORTS_FITNESS",
                     description="ANYTIME FITNESS DD")
            gym += timedelta(days=14)

    def everyday(self) -> None:
        rng = self.rng
        grocers = ["Woolworths", "Coles", "Aldi", "Harris Farm Markets"]
        cafes = ["Bluebird Cafe", "Single O", "Bourke Street Bakery", "Gelato Messina"]
        restaurants = ["Chin Chin", "Mr Wong", "Fratelli Fresh", "Thai Pothong", "Bistro Moncur"]
        shops = ["Kmart", "JB Hi-Fi", "Amazon AU", "Bunnings Warehouse", "IKEA Tempe"]
        for day in self.days():
            weekend = day.weekday() >= 5
            if rng.random() < (0.45 if weekend else 0.22):
                self.add(day, -self.amount(30, 140), rng.choice(grocers), "GROCERIES",
                         at=self.clock(9, 19))
            if rng.random() < (0.35 if weekend else 0.45):
                self.add(day, -self.amount(4.8, 21), rng.choice(cafes), "EATING_OUT",
                         at=self.clock(7, 10))
            if rng.random() < (0.17 if weekend else 0.04):
                self.add(day, -self.amount(48, 142), rng.choice(restaurants), "EATING_OUT",
                         at=self.clock(18, 21))
            if day.weekday() in (2, 4) and rng.random() < 0.25:
                self.add(day, -self.amount(27, 56), "Uber Eats", "EATING_OUT",
                         description="UBER *EATS", at=self.clock(19, 21))
            if day.weekday() < 5 and rng.random() < 0.12:
                self.add(day, -50, "Opal", "TRANSPORT", description="TRANSPORT FOR NSW OPAL",
                         at=self.clock(7, 9))
            if rng.random() < 0.05:
                self.add(day, -self.amount(16, 38), "Uber", "TRANSPORT",
                         description="UBER *TRIP", at=self.clock(20, 23))
            if rng.random() < 0.085:
                self.add(day, -self.amount(62, 96), rng.choice(["Ampol", "BP", "7-Eleven Fuel"]),
                         "FUEL", at=self.clock(7, 19))
            if rng.random() < 0.15:
                self.add(day, -self.amount(14, 165), rng.choice(shops), "SHOPPING",
                         at=self.clock(10, 20))
            if rng.random() < 0.05:
                self.add(day, -self.amount(39, 149),
                         rng.choice(["Uniqlo", "Country Road", "Rebel Sport"]), "CLOTHING",
                         at=self.clock(11, 18))
            if rng.random() < 0.06:
                self.add(day, -self.amount(9, 46), "Chemist Warehouse", "HEALTH",
                         at=self.clock(9, 19))
            if rng.random() < 0.035:
                self.add(day, -self.amount(42, 88), "Petbarn", "PETS", at=self.clock(10, 17))
            if weekend and rng.random() < 0.08:
                self.add(day, -self.amount(22, 46), "Event Cinemas", "ENTERTAINMENT",
                         at=self.clock(18, 21))

    def one_offs(self) -> None:
        """Lumpy months make better questions than smooth ones."""
        trip = _add_months(self.today.replace(day=1), -3)
        self.add(_on(trip, 6), -389.00, "Qantas", "TRAVEL", description="QANTAS AIRWAYS",
                 at=time(21, 14))
        self.add(_on(trip, 19), -612.40, "Booking.com", "TRAVEL",
                 description="BOOKING.COM HOTEL MELBOURNE", at=time(22, 3))
        physio = _add_months(self.today.replace(day=1), -2)
        self.add(_on(physio, 8), -95.00, "Balmain Physio", "HEALTH", at=time(8, 30))
        self.add(_on(physio, 14), -95.00, "Balmain Physio", "HEALTH", at=time(8, 30))
        vet = _add_months(self.today.replace(day=1), -4)
        self.add(_on(vet, 10), -184.50, "Inner West Vet", "PETS", at=time(16, 45))
        gift = _add_months(self.today.replace(day=1), -1)
        self.add(_on(gift, 17), -129.00, "David Jones", "GIFTS", at=time(13, 22))
        refund = _add_months(self.today.replace(day=1), -1)
        self.add(_on(refund, 21), 49.95, "Amazon AU", "REFUND", description="AMAZON AU REFUND")
        for months_back in (1, 3, 5):
            m = _add_months(self.today.replace(day=1), -months_back)
            self.add(_on(m, 13), -100, "ATM", "CASH_WITHDRAWAL",
                     description="ATM WITHDRAWAL KING ST NEWTOWN", at=time(17, 2))

    def this_month(self) -> None:
        """Planted: a concert on the 1st tips ENTERTAINMENT over its $150 cap
        whatever day of the month the demo runs, which gives the insight
        strip an 'over' card and Jeff something to explain."""
        first = self.today.replace(day=1)
        self.add(first, -189.90, "Ticketek", "ENTERTAINMENT",
                 description="TICKETEK ENMORE THEATRE", at=time(12, 4))
        self.add(first, -118.60, "Mr Wong", "EATING_OUT", at=time(20, 11))


def _next_on_or_after(today: date, dom: int, every_months: int = 1, months: set[int] | None = None) -> date:
    cursor = today.replace(day=1)
    for _ in range(24):
        candidate = _on(cursor, dom)
        if candidate >= today and (months is None or cursor.month in months):
            return candidate
        cursor = _add_months(cursor, every_months)
    raise ValueError("no occurrence found")


def build_persona(today: date | None = None, *, months: int = 6, seed: int = 7) -> Persona:
    today = today or datetime.now(UTC).date()
    gen = _Gen(today, months, seed)
    gen.income_and_wealth()
    gen.commitments()
    gen.subscriptions()
    gen.everyday()
    gen.one_offs()
    gen.this_month()
    txns = sorted(gen.txns, key=lambda t: (t.day, t.at or time(0)))

    next_pay = _paydays(today + timedelta(days=1), today + timedelta(days=15))[0]
    bills = [
        BillSpec("Westpac Home Loan", "MORTGAGE", Decimal("2650.00"), 30, Decimal("0.97"),
                 _next_on_or_after(today, 1)),
        BillSpec("Bupa", "INSURANCE_HEALTH", Decimal("186.40"), 30, Decimal("0.95"),
                 _next_on_or_after(today, 3)),
        BillSpec("Aussie Broadband", "UTILITIES", Decimal("89.00"), 30, Decimal("0.95"),
                 _next_on_or_after(today, 5)),
        BillSpec("NRMA Insurance", "INSURANCE", Decimal("112.50"), 30, Decimal("0.93"),
                 _next_on_or_after(today, 9)),
        BillSpec("AGL Energy", "UTILITIES", Decimal("148.00"), 30, Decimal("0.88"),
                 _next_on_or_after(today, 12)),
        BillSpec("Origin Gas", "UTILITIES", Decimal("68.00"), 30, Decimal("0.86"),
                 _next_on_or_after(today, 20)),
        BillSpec("Telstra", "UTILITIES", Decimal("65.00"), 30, Decimal("0.95"),
                 _next_on_or_after(today, 22)),
        BillSpec("Inner West Council", "UTILITIES", Decimal("482.00"), 91, Decimal("0.90"),
                 _next_on_or_after(today, 28, months={2, 5, 8, 11})),
        BillSpec("Sydney Water", "UTILITIES", Decimal("96.20"), 91, Decimal("0.90"),
                 _next_on_or_after(today, 18, months={1, 4, 7, 10})),
    ]

    first_seen = gen.start
    spotify_rise = _add_months(today.replace(day=1), -2)
    subs = [
        SubSpec("netflix", "Netflix", Decimal("18.99"), "monthly", 30.0, "ACTIVE",
                first_seen, _prev_on(today, 7), _next_on_or_after(today + timedelta(days=1), 7)),
        SubSpec("spotify", "Spotify", Decimal("15.99"), "monthly", 30.0, "PRICE_CHANGED",
                first_seen, _prev_on(today, 11), _next_on_or_after(today + timedelta(days=1), 11),
                price_history=[
                    {"amount": "13.99", "date": first_seen.isoformat()},
                    {"amount": "15.99", "date": _on(spotify_rise, 11).isoformat()},
                ]),
        SubSpec("disney_plus", "Disney Plus", Decimal("15.99"), "monthly", 30.0, "ACTIVE",
                first_seen, _prev_on(today, 24), _next_on_or_after(today + timedelta(days=1), 24)),
        SubSpec("apple_icloud", "Apple iCloud", Decimal("4.49"), "monthly", 30.0, "ACTIVE",
                first_seen, _prev_on(today, 2), _next_on_or_after(today + timedelta(days=1), 2)),
        SubSpec("anytime_fitness", "Anytime Fitness", Decimal("32.95"), "fortnightly", 14.0,
                "ACTIVE", first_seen, today, today + timedelta(days=14)),
    ]

    goals = [
        GoalSpec("Japan trip", Decimal("6000.00"), Decimal("3450.00"), "plane",
                 _add_months(today, 9), _add_months(today, 8)),
        GoalSpec("Emergency fund", Decimal("15000.00"), Decimal("11200.00"), "shield",
                 None, _add_months(today, 6)),
        GoalSpec("Car replacement", Decimal("12000.00"), Decimal("2100.00"), "car",
                 _add_months(today, 24), _add_months(today, 27)),
    ]

    return Persona(
        display_name="Sam",
        tone="casual",
        next_pay=next_pay,
        transactions=txns,
        bills=bills,
        subscriptions=subs,
        goals=goals,
        budgets=dict(BUDGETS),
        salary=SALARY,
        pay_interval_days=14,
        dividend_avg=Decimal("98.00"),
    )


def _prev_on(today: date, dom: int) -> date:
    candidate = _on(today.replace(day=1), dom)
    return candidate if candidate <= today else _on(_add_months(today.replace(day=1), -1), dom)
