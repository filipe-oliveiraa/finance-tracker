"""Expenses and what follows from them: saving, balances, who pays whom, repeating expenses. No routes.

Two amounts per expense: `amount` in the currency it was paid in, and `base_amount` in the space's currency. `entries`
holds, per person and in the space's currency, what they paid and what they owe; both columns always add up to
`base_amount`, so balances add up to zero by construction.
"""
import calendar
import json
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import fx
from .core import ex, local_today, now, q, q1, record, tx
from .money import SplitError, allocate, decimals, fmt, settle_plan, split_amounts


class Item(BaseModel):
    name: str = Field("", max_length=80)
    amount: int = Field(ge=0, description="Minor units (cents)")
    members: list[int] = Field([], description="Who had it; empty = everyone in the split")


class Split(BaseModel):
    """How the amount is divided. See `money.split_amounts` for the rules."""
    mode: Literal["equal", "shares", "percent", "exact", "items"] = "equal"
    members: list[int] = Field([], description="People included; empty = every active member")
    values: dict[int, float | None] = Field({}, description="shares: weights; percent: percentages; exact: minor units")
    items: list[Item] = []


class Paid(BaseModel):
    member_id: int
    amount: int | None = Field(None, ge=0, description="Minor units; null for a single payer = everything")


class Repeat(BaseModel):
    unit: Literal["week", "month", "year"] = "month"
    every: int = Field(1, ge=1, le=52)
    end_day: date | None = None


class ExpenseIn(BaseModel):
    kind: Literal["expense", "income", "transfer"] = Field(
        "expense", description="income: money received and shared (a refund); transfer: one person pays another back")
    title: str = Field(min_length=1, max_length=120)
    note: str = Field("", max_length=1000)
    category: str = "other"
    day: date
    amount: int = Field(gt=0, le=10**11, description="Minor units (cents) of `currency`")
    currency: str = Field("", pattern=r"^([A-Z]{3})?$", description="Empty = the space's currency")
    rate: float | None = Field(None, gt=0, description="1 `currency` = rate x space currency. Null = that day's reference rate")
    base_amount: int | None = Field(None, gt=0, description="What the bank really charged, in the space's currency; "
                                                           "wins over `rate`")
    paid: list[Paid] = Field(min_length=1)
    split: Split = Split()
    key: str | None = Field(None, max_length=64, description="Made up by the client; sending it twice saves once")
    repeat: Repeat | None = Field(None, description="Only when creating: repeat from `day` on")


def bad(msg):
    return HTTPException(422, msg)


def money_text(amount, currency):
    return f"{fmt(amount, currency)} {'€' if currency == 'EUR' else currency}"


# ---------- saving ----------
def compute(g, b: ExpenseIn):
    """Checks an expense and works out every stored value. Raises 422 with a message for the person."""
    ids = {m["id"] for m in g["members"]}
    active = [m["id"] for m in g["members"] if m["active"]]
    if not q1("SELECT 1 AS x FROM categories WHERE id = ?", (b.category,)):
        raise bad("Unknown category")
    currency = b.currency or g["currency"]
    split = b.split.model_copy(update={"members": b.split.members or ([] if b.split.mode in ("shares", "percent") else active)})
    used = {*split.members, *split.values, *(p.member_id for p in b.paid), *(m for i in split.items for m in i.members)}
    if used - ids:
        raise bad("Somebody in this expense is not in the space")
    if len({p.member_id for p in b.paid}) != len(b.paid):
        raise bad("Each person can be a payer once")
    if len(b.paid) == 1:
        paid = {b.paid[0].member_id: b.amount}
    else:
        paid = {p.member_id: p.amount or 0 for p in b.paid if p.amount}
        if sum(paid.values()) != b.amount:
            raise bad("What each person paid does not add up to the total")
    try:
        owed = split_amounts(b.amount, split.mode, split.members, split.values, [i.model_dump() for i in split.items])
    except SplitError as e:
        raise bad(str(e)) from None
    if b.kind == "transfer" and (len(paid) != 1 or len(owed) != 1 or paid.keys() == owed.keys()):
        raise bad("A payment goes from one person to another")

    base, rate, typed = b.amount, "1", False
    if currency != g["currency"]:
        scale = Decimal(10) ** (decimals(g["currency"]) - decimals(currency))
        if b.base_amount:
            base, typed = b.base_amount, True
            rate = format(float(Decimal(base) / (Decimal(b.amount) * scale)), ".10g")
        else:
            try:
                rate = format(b.rate, ".10g") if b.rate else fx.rate_for(b.day.isoformat(), currency, g["currency"])[0]
            except fx.NoRate as e:
                raise bad(str(e)) from None
            base = int((Decimal(b.amount) * Decimal(rate) * scale).to_integral_value(ROUND_HALF_UP))
            if base <= 0:
                raise bad("The amount is too small in the space's currency")
    pb = dict(zip(paid, allocate(base, list(paid.values())), strict=True))
    ob = dict(zip(owed, allocate(base, list(owed.values())), strict=True))
    return {
        "row": {"kind": b.kind, "title": b.title.strip(), "note": b.note.strip(), "category": b.category,
                "day": b.day.isoformat(), "amount": b.amount, "currency": currency, "rate": rate, "base_amount": base,
                "base_typed": int(typed), "split": split.model_dump_json(),
                "paid": json.dumps([{"member_id": m, "amount": a} for m, a in paid.items()])},
        "entries": {m: (pb.get(m, 0), ob.get(m, 0)) for m in {**pb, **ob}},
    }


def _write_entries(eid, entries):
    ex("DELETE FROM entries WHERE expense_id = ?", (eid,))
    for m, (p, o) in entries.items():
        ex("INSERT INTO entries(expense_id, member_id, paid, owed) VALUES (?,?,?,?)", (eid, m, p, o))


def create(g, b: ExpenseIn, user, recurring_id=None, quiet=False):
    if b.key:
        dup = q1("SELECT id, group_id FROM expenses WHERE key = ?", (b.key,))
        if dup:  # the phone sent it again because the first answer got lost
            if dup["group_id"] != g["id"]:
                raise HTTPException(409, "Key already used")
            return dup["id"]
    c = compute(g, b)
    r = c["row"]
    with tx():
        if b.repeat and recurring_id is None:
            recurring_id = add_recurring(g, b, user)
        eid = ex(f"""INSERT INTO expenses(group_id, key, recurring_id, created_by, created_at, updated_at, {", ".join(r)})
                     VALUES (?,?,?,?,?,?,{",".join("?" * len(r))})""",
                 (g["id"], b.key, recurring_id, user, now(), now(), *r.values()))
        _write_entries(eid, c["entries"])
        title = event_title(g, {**r, "id": eid})
        record(None if quiet else user, g["id"], "create", title, money_text(r["amount"], r["currency"]), eid)
    return eid


def as_input(row) -> ExpenseIn:
    """The stored expense as it was typed: what undo and the edit form need."""
    rate = None if row["rate"] == "1" or row["base_typed"] else float(row["rate"])
    return ExpenseIn(kind=row["kind"], title=row["title"], note=row["note"], category=row["category"], day=row["day"],
                     amount=row["amount"], currency=row["currency"], rate=rate,
                     base_amount=row["base_amount"] if row["base_typed"] else None,
                     paid=json.loads(row["paid"]), split=json.loads(row["split"]))


def event_title(g, row):
    """How the history names it. Payments all have the same title, so they go by who paid whom."""
    if row["kind"] != "transfer":
        return row["title"]
    names = {m["id"]: m["name"] for m in g["members"]}
    e = {x["member_id"]: x for x in q("SELECT member_id, paid, owed FROM entries WHERE expense_id = ?", (row["id"],))}
    payer, to = (next((names.get(m, "?") for m, x in e.items() if x[k]), "?") for k in ("paid", "owed"))
    return f"the payment from {payer} to {to}"


def changes(g, old, new):
    """Short text of what an edit changed, for the history."""
    names = {m["id"]: m["name"] for m in g["members"]}
    out = []
    if (old["amount"], old["currency"]) != (new["amount"], new["currency"]):
        out.append(f"{money_text(old['amount'], old['currency'])} → {money_text(new['amount'], new['currency'])}")
    if old["title"] != new["title"]:
        out.append(f"was “{old['title']}”")
    if old["day"] != new["day"]:
        out.append(f"{old['day']} → {new['day']}")
    if json.loads(old["paid"]) != json.loads(new["paid"]):
        out.append("paid by " + ", ".join(names.get(p["member_id"], "?") for p in json.loads(new["paid"])))
    for field, label in (("split", "split"), ("category", "category"), ("note", "note"), ("kind", "type")):
        if old[field] != new[field]:
            out.append(f"{label} changed")
    if old["amount"] == new["amount"] and old["base_amount"] != new["base_amount"]:
        out.append("exchange rate changed")
    return ", ".join(out)


def update(g, row, b: ExpenseIn, user):
    c = compute(g, b)
    r = c["row"]
    detail = changes(g, row, r)
    if not detail:
        return
    with tx():
        ex(f"UPDATE expenses SET updated_at = ?, {', '.join(f'{k} = ?' for k in r)} WHERE id = ?",
           (now(), *r.values(), row["id"]))
        _write_entries(row["id"], c["entries"])
        title = event_title(g, {**r, "id": row["id"]})
        record(user, g["id"], "update", title, detail, row["id"], as_input(row).model_dump(mode="json"))


def set_deleted(g, row, user, deleted=True):
    with tx():
        ex("UPDATE expenses SET deleted_at = ?, updated_at = ? WHERE id = ?", (now() if deleted else None, now(), row["id"]))
        record(user, g["id"], "delete" if deleted else "restore", event_title(g, row),
               money_text(row["amount"], row["currency"]), row["id"])


# ---------- reading ----------
def expense_rows(where, args):
    """Expense rows for the API, newest first, with per-person entries and receipts."""
    rows = q(f"SELECT * FROM expenses WHERE {where} ORDER BY day DESC, id DESC", args)
    ids = [r["id"] for r in rows]
    ent, rec = {}, {}
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        marks = ",".join("?" * len(part))
        for e in q(f"SELECT * FROM entries WHERE expense_id IN ({marks}) ORDER BY member_id", part):
            ent.setdefault(e["expense_id"], []).append({k: e[k] for k in ("member_id", "paid", "owed")})
        for e in q(f"SELECT id, expense_id, mime FROM receipts WHERE expense_id IN ({marks}) ORDER BY id", part):
            rec.setdefault(e["expense_id"], []).append({"id": e["id"], "mime": e["mime"]})
    for r in rows:
        r["paid"], r["split"] = json.loads(r["paid"]), json.loads(r["split"])
        r["rate"], r["base_typed"] = float(r["rate"]), bool(r["base_typed"])
        r["entries"], r["receipts"] = ent.get(r["id"], []), rec.get(r["id"], [])
    return rows


SIGN = "(CASE WHEN x.kind = 'income' THEN -1 ELSE 1 END)"


def balances(gid):
    """{member_id: {paid, owed, sent, received, net}} in the space's currency. net > 0: the others owe this person."""
    out = {m["id"]: {"paid": 0, "owed": 0, "sent": 0, "received": 0, "net": 0}
           for m in q("SELECT id FROM members WHERE group_id = ?", (gid,))}
    for r in q(f"""SELECT e.member_id AS m, x.kind = 'transfer' AS t, SUM({SIGN} * e.paid) AS paid, SUM({SIGN} * e.owed) AS owed
                   FROM entries e JOIN expenses x ON x.id = e.expense_id
                   WHERE x.group_id = ? AND x.deleted_at IS NULL GROUP BY e.member_id, t""", (gid,)):
        b = out[r["m"]]
        if r["t"]:
            b["sent"], b["received"] = r["paid"], r["owed"]
        else:
            b["paid"], b["owed"] = r["paid"], r["owed"]
        b["net"] += r["paid"] - r["owed"]
    return out


def direct_plan(gid):
    """Who owes whom expense by expense, netted per pair: more payments, but each one is easy to trace."""
    pair = {}
    by_exp = {}
    for r in q("""SELECT e.*, x.kind FROM entries e JOIN expenses x ON x.id = e.expense_id
                  WHERE x.group_id = ? AND x.deleted_at IS NULL""", (gid,)):
        by_exp.setdefault(r["expense_id"], []).append(r)
    for rows in by_exp.values():
        payers = [r for r in rows if r["paid"]]
        for r in rows:
            if not r["owed"]:
                continue
            for p, part in zip(payers, allocate(r["owed"], [p["paid"] for p in payers]), strict=True):
                a, b = (p["member_id"], r["member_id"]) if r["kind"] == "income" else (r["member_id"], p["member_id"])
                if a != b:
                    pair[a, b] = pair.get((a, b), 0) + part
    out = []
    for (a, b), v in pair.items():
        net = v - pair.get((b, a), 0)
        if net > 0:
            out.append((a, b, net))
    return sorted(out, key=lambda t: -t[2])


def plan(g):
    if g["simplify"]:
        return settle_plan({m: b["net"] for m, b in balances(g["id"]).items()})
    return direct_plan(g["id"])


# ---------- repeating ----------
def occurrence(start: date, unit, every, k):
    """k-th date after `start`. Months keep the day of the month and use the last day when it is too short."""
    if unit == "week":
        return start + timedelta(weeks=every * k)
    months = every * k * (12 if unit == "year" else 1)
    y, m = divmod(start.year * 12 + start.month - 1 + months, 12)
    return date(y, m + 1, min(start.day, calendar.monthrange(y, m + 1)[1]))


def next_after(start: date, unit, every, day: date):
    k = 1
    while occurrence(start, unit, every, k) <= day:
        k += 1
    return occurrence(start, unit, every, k)


def template_of(b: ExpenseIn):
    keep = b.model_dump(mode="json", exclude={"day", "key", "repeat", "rate", "base_amount"})
    if b.rate and b.currency:
        keep["rate"] = b.rate
    return json.dumps(keep)


def set_template(g, r, b: ExpenseIn):
    """New values from the next time on. A new price keeps the old one, to show what it was."""
    old = json.loads(r["template"])
    if old["amount"] != b.amount and (old["currency"] or g["currency"]) == (b.currency or g["currency"]):
        ex("UPDATE recurring SET prev_amount = ?, price_day = ? WHERE id = ?",
           (old["amount"], local_today().isoformat(), r["id"]))
    elif old["amount"] != b.amount:
        ex("UPDATE recurring SET prev_amount = NULL, price_day = NULL WHERE id = ?", (r["id"],))
    ex("UPDATE recurring SET template = ? WHERE id = ?", (template_of(b), r["id"]))


def add_recurring(g, b: ExpenseIn, user, first=False):
    """`first`: the one on `b.day` is still to be added; otherwise it is the expense being saved."""
    r = b.repeat
    if r.end_day and r.end_day < b.day:
        raise bad("The last day is before the first one")
    return ex("""INSERT INTO recurring(group_id, template, unit, every, start_day, next_day, end_day, created_by, key)
                 VALUES (?,?,?,?,?,?,?,?,?)""",
              (g["id"], template_of(b), r.unit, r.every, b.day.isoformat(),
               occurrence(b.day, r.unit, r.every, 0 if first else 1).isoformat(),
               r.end_day.isoformat() if r.end_day else None, user, b.key if first else None))


def run_recurring(today: date | None = None):
    """Adds every repeating expense that is due. Safe to run any number of times: each one has a fixed key."""
    today = today or local_today()
    made = 0
    for r in q("SELECT * FROM recurring WHERE active = 1 AND next_day <= ?", (today.isoformat(),)):
        g = q1("SELECT * FROM groups WHERE id = ?", (r["group_id"],))
        g["members"] = q("SELECT * FROM members WHERE group_id = ?", (g["id"],))
        day, start = date.fromisoformat(r["next_day"]), date.fromisoformat(r["start_day"])
        while day <= today and not g["archived_at"]:
            if r["end_day"] and day.isoformat() > r["end_day"]:
                ex("UPDATE recurring SET active = 0 WHERE id = ?", (r["id"],))
                break
            nxt = next_after(start, r["unit"], r["every"], day)
            try:
                with tx():
                    create(g, ExpenseIn(**json.loads(r["template"]), day=day, key=f"rec-{r['id']}-{day}"),
                           r["created_by"], recurring_id=r["id"], quiet=True)
                    ex("UPDATE recurring SET next_day = ? WHERE id = ?", (nxt.isoformat(), r["id"]))
            except HTTPException as e:  # no exchange rate right now: tried again within the hour
                print(f"repeating expense {r['id']} for {day} not added: {e.detail}")
                break
            made += 1
            day = nxt
    return made
