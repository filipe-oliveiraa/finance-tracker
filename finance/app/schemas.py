"""What the API answers, for the OpenAPI contract. No logic.

The models only document: they are listed under `responses`, so FastAPI does not filter or reject anything at runtime.
The test client in tests/test_api.py checks every answer of the whole suite against them, both ways: a field missing
here or a field missing in the answer fails.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .ledger import Paid, Split

Day = Field(description="YYYY-MM-DD", examples=["2026-12-24"])
Moment = Field(description="UTC, ISO 8601", examples=["2026-12-24T18:43:00+00:00"])
Minor = Field(description="Minor units (cents)", examples=[3250])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- spaces ----------
class MemberInfo(Strict):
    id: int
    name: str
    user: str | None = Field(description="The app user this is; null for people without the app")
    pay_info: str = Field(description="MB WAY number or IBAN")
    active: bool = Field(description="false: left the space, kept for the old expenses")
    position: int


class Member(MemberInfo):
    paid: int = Field(description="Expenses paid, minor units of the space's currency")
    owed: int = Field(description="Their share of all expenses")
    sent: int = Field(description="Paid back to others")
    received: int = Field(description="Received back from others")
    net: int = Field(description="paid - owed + sent - received. Positive: the others owe them")


class Transfer(Strict):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    from_: int = Field(alias="from", description="Member who pays")
    to: int = Field(description="Member who receives")
    amount: int = Minor


class Preset(Strict):
    id: int
    name: str
    split: Split


class SpaceInfo(Strict):
    id: int
    name: str
    emoji: str
    kind: Literal["couple", "personal", "group"]
    currency: str = Field(examples=["EUR"])
    default_split: Split | None = Field(description="Split new expenses start with; null = equally")
    simplify: bool = Field(description="true: `plan` has the fewest payments; false: who owes whom")
    archived_at: str | None
    created_by: str | None
    created_at: str = Moment
    me: int = Field(description="Your member id in this space")


class Space(SpaceInfo):
    members: list[Member]
    plan: list[Transfer] = Field(description="Payments that settle everything")
    presets: list[Preset]
    expenses: int = Field(description="How many entries")
    last_day: str | None
    last_currency: str = Field(description="Currency of the last expense: the one to offer next")


class Template(Strict):
    """What each repetition is created with: an expense without its day."""
    kind: Literal["expense", "income", "transfer"]
    title: str
    note: str
    category: str
    amount: int = Minor
    currency: str = Field(description="Empty = the space's currency")
    rate: float | None = Field(None, description="Only when a fixed rate was typed; otherwise the rate of each day")
    paid: list[Paid]
    split: Split


class Recurring(Strict):
    id: int
    unit: Literal["week", "month", "year"]
    every: int
    start_day: str = Day
    next_day: str = Day
    end_day: str | None
    active: bool
    template: Template


class FixedCost(Recurring):
    group_id: int
    share: int | None = Field(description="Your part of each payment, in euros (cents); null without an exchange rate")
    yearly: int | None = Field(description="Your part of a year, in euros (cents)")
    was: int | None = Field(description="Price before the last change, in the currency of the template")
    was_until: str | None = Field(description="Day the price was changed")
    due: list[str] = Field(description="Days still to come this month")
    paid: int = Field(description="Your part of what it already added this month, in euros (cents)")
    times: int = Field(description="Payments so far")
    spent: int = Field(description="Your part of all of them, in the space's currency")


class Repeating(Strict):
    currency: str
    month: str
    monthly: int = Field(description="Your fixed costs a month, each one spread evenly over the year")
    yearly: int = Minor
    paid: int = Field(description="Already added this month")
    to_come: int = Field(description="Still to come this month")
    unconverted: int = Field(description="Left out of the totals: no exchange rate was found")
    items: list[FixedCost]


class Added(Strict):
    id: int


class Event(Strict):
    id: int
    at: str = Moment
    user: str | None = Field(description="null: a repeating expense added itself")
    expense_id: int | None
    action: Literal["create", "update", "delete", "restore", "space"]
    title: str
    detail: str = Field(description="What changed, in words")
    undone: bool
    can_undo: bool


class Undone(Strict):
    ok: bool
    expense_id: int


# ---------- expenses ----------
class Entry(Strict):
    member_id: int
    paid: int = Field(description="Minor units of the space's currency")
    owed: int


class ReceiptInfo(Strict):
    id: int
    mime: str


class Expense(Strict):
    id: int
    group_id: int
    key: str | None
    kind: Literal["expense", "income", "transfer"]
    title: str
    note: str
    category: str
    day: str = Day
    amount: int = Field(description="Minor units of `currency`, as typed")
    currency: str
    rate: float = Field(description="1 `currency` = rate x space currency")
    base_amount: int = Field(description="The same amount in the space's currency; balances use this one")
    base_typed: bool = Field(description="`base_amount` was typed (what the bank charged), not calculated")
    paid: list[Paid]
    split: Split
    recurring_id: int | None
    created_by: str | None
    created_at: str = Moment
    updated_at: str = Moment
    deleted_at: str | None
    entries: list[Entry] = Field(description="Per person. Both columns add up to `base_amount`")
    receipts: list[ReceiptInfo]


class ExpenseList(Strict):
    total: int = Field(description="Every match, not only this page")
    expenses: list[Expense]


class Title(Strict):
    title: str
    category: str
    n: int = Field(description="Times used")
    last: int = Field(description="Id of the last expense with it")


class Rate(Strict):
    rate: float
    rate_day: str = Day


class Category(Strict):
    id: str
    name: str
    emoji: str
    position: int
    hidden: bool


# ---------- statistics ----------
class CategoryAmount(Strict):
    id: str
    amount: int = Minor


class SpaceAmount(Strict):
    id: int
    amount: int = Minor


class MonthAmount(Strict):
    month: str = Field(examples=["2026-12"])
    amount: int = Minor


class PersonAmount(Strict):
    member_id: int
    paid: int
    owed: int


class SpaceStats(Strict):
    total: int = Minor
    by_category: list[CategoryAmount]
    by_person: list[PersonAmount]
    months: list[MonthAmount] = Field(description="Up to 12 months, ending in the last one with expenses")


class Spending(Strict):
    month: str
    currency: str
    total: int = Minor
    income: int = Field(description="Personal income of the month (salary); not part of `total`")
    previous: int = Field(description="The whole of last month")
    same_point: int = Field(description="Last month up to the same day")
    running: bool = Field(description="The month is not over")
    day: int
    by_category: list[CategoryAmount]
    by_space: list[SpaceAmount]
    months: list[MonthAmount] = Field(description="12 months ending in `month`")
    unconverted: int = Field(description="Expenses left out because no exchange rate was found")


# ---------- export and system ----------
class ExportSpace(SpaceInfo):
    members: list[MemberInfo]
    recurring: list[dict]
    entries: list[Expense]


class Export(Strict):
    exported: str = Day
    user: str
    groups: list[ExportSpace]
    categories: list[dict]


class Config(Strict):
    users: list[str]
    you: str | None = Field(description="Who is calling, when Tailscale or Home Assistant proves it")
    https_url: str | None = Field(description="The add-on's own HTTPS address, when it has a Tailscale login")
    version: str


class Ok(Strict):
    ok: bool


class Issue(BaseModel):
    loc: list[str | int]
    msg: str
    type: str


class Problem(BaseModel):
    detail: str | list[Issue] = Field(description="A sentence to show the person, or the list of invalid fields")


WHY = {400: "Unknown person", 404: "Does not exist, or this person may not see it", 409: "Not possible in the current state",
       413: "Over 12 MB", 415: "Not a photo or PDF", 422: "Invalid value"}


def returns(model, *errors, what="OK"):
    """Keyword arguments for a route: what it answers, and the errors besides 400 (unknown person) and 422."""
    return {"responses": {200: {"model": model, "description": what},
                          **{c: {"model": Problem, "description": WHY[c]} for c in sorted({400, 422, *errors})}}}


def returns_file(*types, what):
    out = returns(None, 404)
    binary = {"schema": {"type": "string", "format": "binary"}}
    out["responses"][200] = {"description": what, "content": {t: binary for t in types}}
    return out
