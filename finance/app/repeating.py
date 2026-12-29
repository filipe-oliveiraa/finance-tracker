"""What repeats: subscriptions, rent and bills. One list over every space, with what they cost a person."""
import json
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import fx
from .core import HOME, ex, local_today, my_group_ids, q, q1, record, space, tx, viewer
from .ledger import (
    ExpenseIn,
    add_recurring,
    bad,
    compute,
    money_text,
    next_after,
    run_recurring,
    set_deleted,
    set_template,
)
from .schemas import Added, Ok, Recurring, Repeating, returns

router = APIRouter()
A_YEAR = {"week": 52, "month": 12, "year": 1}


class RecurringPatch(BaseModel):
    active: bool


def rule(gid, rid):
    r = q1("SELECT * FROM recurring WHERE id = ? AND group_id = ? AND deleted_at IS NULL", (rid, gid))
    if not r:
        raise HTTPException(404, "Not found")
    return r


def basics(r):
    """`active` is also false once the last day has passed, even before the task that adds expenses notices."""
    over = r["end_day"] and r["next_day"] > r["end_day"]
    return {**{k: r[k] for k in ("id", "unit", "every", "start_day", "next_day", "end_day")},
            "active": bool(r["active"]) and not over, "template": json.loads(r["template"])}


def recurring_of(gid):
    return [basics(r) for r in q("""SELECT * FROM recurring WHERE group_id = ? AND deleted_at IS NULL
                                    ORDER BY active DESC, next_day""", (gid,))]


def in_home(amount, currency, day):
    return round(amount * float(fx.rate_for(day, currency, HOME)[0]))


def described(g, r, today):
    """A rule with what it costs the person `g['me']`, in euros. `share` is null when no exchange rate was found."""
    out = {**basics(r), "group_id": g["id"], "share": None, "yearly": None, "was": r["prev_amount"],
           "was_until": r["price_day"], "due": [], "paid": 0}
    t = out["template"]
    t["currency"] = t["currency"] or g["currency"]
    try:
        c = compute(g, ExpenseIn(**t, day=today))
        mine = c["entries"].get(g["me"], (0, 0))[1]
        rate = float(fx.rate_for(today.isoformat(), g["currency"], HOME)[0])
        out["share"], out["yearly"] = round(mine * rate), round(mine * rate * A_YEAR[r["unit"]] / r["every"])
    except (HTTPException, fx.NoRate):
        pass
    month = today.isoformat()[:7]
    if out["active"]:
        last = (today.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        last = min(last, date.fromisoformat(r["end_day"])) if r["end_day"] else last
        day, start = date.fromisoformat(r["next_day"]), date.fromisoformat(r["start_day"])
        while day <= last:
            out["due"].append(day.isoformat())
            day = next_after(start, r["unit"], r["every"], day)
    past = q("""SELECT x.day, e.owed FROM expenses x JOIN entries e ON e.expense_id = x.id AND e.member_id = ?
                WHERE x.recurring_id = ? AND x.deleted_at IS NULL""", (g["me"], r["id"]))
    out["times"], out["spent"] = len(past), sum(p["owed"] for p in past)
    for p in past:
        if p["day"][:7] == month:
            try:
                out["paid"] += in_home(p["owed"], g["currency"], p["day"])
            except fx.NoRate:
                pass
    return out


@router.get("/api/recurring", tags=["Repeating"], summary="Subscriptions, rent and bills: a person's fixed costs",
            **returns(Repeating))
def fixed_costs(user: str = Depends(viewer)):
    """Every repeating expense of the spaces you are in, with your share in euros. `monthly` spreads each one evenly:
    120 € a year count 10 € a month. `paid` and `to_come` are what this month really has. Repeating income and archived
    spaces are left out."""
    run_recurring()
    today, items = local_today(), []
    for gid in my_group_ids(user):
        g = space(gid, user)
        if g["archived_at"]:
            continue
        for r in q("SELECT * FROM recurring WHERE group_id = ? AND deleted_at IS NULL", (gid,)):
            if json.loads(r["template"])["kind"] == "expense":
                items.append(described(g, r, today))
    items.sort(key=lambda i: (not i["active"], i["next_day"], i["id"]))
    on = [i for i in items if i["active"]]
    yearly = sum(i["yearly"] or 0 for i in on)
    return {"currency": HOME, "month": today.isoformat()[:7], "monthly": round(yearly / 12), "yearly": yearly,
            "paid": sum(i["paid"] for i in items), "to_come": sum((i["share"] or 0) * len(i["due"]) for i in on),
            "unconverted": sum(i["share"] is None for i in on), "items": items}


@router.get("/api/groups/{gid}/recurring", tags=["Repeating"], summary="Repeating expenses of a space",
            **returns(list[Recurring], 404))
def list_recurring(gid: int, user: str = Depends(viewer)):
    space(gid, user)
    return recurring_of(gid)


@router.post("/api/groups/{gid}/recurring", tags=["Repeating"], summary="Add a subscription or bill",
             **returns(Added, 404))
def add_rule(gid: int, body: ExpenseIn, user: str = Depends(viewer)):
    """An expense with `repeat`; `day` is the next payment. Unlike an expense with `repeat`, nothing is added before
    that day comes. With a day in the past, the payments since then are added too."""
    g = space(gid, user)
    if not body.repeat:
        raise bad("Say how often it repeats")
    dup = body.key and q1("SELECT id, group_id FROM recurring WHERE key = ?", (body.key,))
    if dup:  # sent again because the first answer got lost
        if dup["group_id"] != gid:
            raise HTTPException(409, "Key already used")
        return {"id": dup["id"]}
    compute(g, body)
    with tx():
        rid = add_recurring(g, body, user, first=True)
        record(user, gid, "create", body.title.strip(), f"repeats, {money_text(body.amount, body.currency or g['currency'])}")
    run_recurring()
    return {"id": rid}


@router.put("/api/groups/{gid}/recurring/{rid}", tags=["Repeating"], summary="Change a subscription or bill",
            **returns(Ok, 404))
def put_rule(gid: int, rid: int, body: ExpenseIn, user: str = Depends(viewer)):
    """Replaces every field, from the next payment on: what was already added stays. `day` is the next payment."""
    g, r = space(gid, user), rule(gid, rid)
    if not body.repeat:
        raise bad("Say how often it repeats")
    day, end = body.day.isoformat(), body.repeat.end_day.isoformat() if body.repeat.end_day else None
    moved = (day, body.repeat.unit, body.repeat.every) != (r["next_day"], r["unit"], r["every"])
    if moved and body.day < local_today():
        raise bad("The next payment cannot be in the past")
    if end and end < day:
        raise bad("The last day is before the next payment")
    compute(g, body)
    old = json.loads(r["template"])
    with tx():
        set_template(g, r, body)
        # The start day stays when the dates did not change: it remembers the 31st through the shorter months
        ex("UPDATE recurring SET unit = ?, every = ?, next_day = ?, end_day = ?, start_day = ? WHERE id = ?",
           (body.repeat.unit, body.repeat.every, day, end, day if moved else r["start_day"], rid))
        was = money_text(old["amount"], old["currency"] or g["currency"])
        new = money_text(body.amount, body.currency or g["currency"])
        record(user, gid, "update", body.title.strip(), f"repeats, {was} → {new}" if was != new else "repeats")
    run_recurring()
    return {"ok": True}


@router.patch("/api/groups/{gid}/recurring/{rid}", tags=["Repeating"], summary="Stop or resume",
              **returns(list[Recurring], 404))
def patch_recurring(gid: int, rid: int, body: RecurringPatch, user: str = Depends(viewer)):
    """What was already added stays. Resuming goes on from the next date: what fell in between was not paid."""
    space(gid, user)
    r, today = rule(gid, rid), local_today()
    with tx():
        ex("UPDATE recurring SET active = ? WHERE id = ?", (int(body.active), rid))
        if body.active and not basics(r)["active"]:
            nxt = date.fromisoformat(r["next_day"])
            if nxt < today:
                nxt = next_after(date.fromisoformat(r["start_day"]), r["unit"], r["every"], today - timedelta(days=1))
            end = r["end_day"] if r["end_day"] and r["end_day"] >= nxt.isoformat() else None
            ex("UPDATE recurring SET next_day = ?, end_day = ? WHERE id = ?", (nxt.isoformat(), end, rid))
        if bool(r["active"]) != body.active:
            title = json.loads(r["template"])["title"]
            record(user, gid, "update", title, "repeats again" if body.active else "stopped repeating")
    run_recurring()
    return recurring_of(gid)


@router.delete("/api/groups/{gid}/recurring/{rid}", tags=["Repeating"], summary="Remove from the list",
               **returns(Ok, 404))
def delete_rule(gid: int, rid: int, payments: bool = False, user: str = Depends(viewer)):
    """The expenses it added stay, unless `payments` is true: then they are deleted too (Undo right after adding)."""
    g, r = space(gid, user), rule(gid, rid)
    with tx():
        ex("UPDATE recurring SET active = 0, deleted_at = ? WHERE id = ?", (local_today().isoformat(), rid))
        record(user, gid, "delete", json.loads(r["template"])["title"], "no longer repeats")
        if payments:
            for row in q("SELECT * FROM expenses WHERE recurring_id = ? AND deleted_at IS NULL", (rid,)):
                set_deleted(g, row, user)
    return {"ok": True}
