"""What was spent: in one space, and by one person over every space they are in."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException

from . import fx
from .core import local_today, my_group_ids, q, space, viewer
from .schemas import SpaceStats, Spending, returns

router = APIRouter()
HOME = "EUR"  # currency of the personal overview


def month_add(month: str, k: int) -> str:
    y, m = divmod(int(month[:4]) * 12 + int(month[5:7]) - 1 + k, 12)
    return f"{y:04d}-{m + 1:02d}"


def check_month(month):
    try:
        date.fromisoformat(f"{month}-01")
    except ValueError:
        raise HTTPException(422, "Month as YYYY-MM") from None
    return month


def ranked(d):
    return [{"id": k, "amount": v} for k, v in sorted(d.items(), key=lambda t: -t[1]) if v]


@router.get("/api/groups/{gid}/stats", tags=["Statistics"], summary="Spending of a space",
            **returns(SpaceStats, 404))
def group_stats(gid: int, month: str = "", user: str = Depends(viewer)):
    """Everything, or one month (YYYY-MM). Payments between people are not spending; shared income lowers it."""
    space(gid, user)
    if month:
        check_month(month)
    rows = q("""SELECT x.id, x.day, x.kind, x.category, x.base_amount, e.member_id, e.paid, e.owed
                FROM expenses x JOIN entries e ON e.expense_id = x.id
                WHERE x.group_id = ? AND x.deleted_at IS NULL AND x.kind != 'transfer'""", (gid,))
    total, seen, cats, months, people = 0, set(), {}, {}, {}
    for r in rows:
        sign = -1 if r["kind"] == "income" else 1
        m = r["day"][:7]
        inside = not month or m == month
        if r["id"] not in seen:
            seen.add(r["id"])
            months[m] = months.get(m, 0) + sign * r["base_amount"]
            if inside:
                total += sign * r["base_amount"]
                cats[r["category"]] = cats.get(r["category"], 0) + sign * r["base_amount"]
        if inside:
            p = people.setdefault(r["member_id"], {"member_id": r["member_id"], "paid": 0, "owed": 0})
            p["paid"] += sign * r["paid"]
            p["owed"] += sign * r["owed"]
    span = []
    if months:
        m, last = max(min(months), month_add(max(months), -11)), max(months)
        while m <= last:
            span.append({"month": m, "amount": months.get(m, 0)})
            m = month_add(m, 1)
    return {"total": total, "by_category": ranked(cats), "by_person": sorted(people.values(), key=lambda p: -p["owed"]),
            "months": span}


@router.get("/api/spending", tags=["Statistics"], summary="What a person really spent: their share, over every space",
            **returns(Spending))
def spending(month: str = "", scope: str = "mine", user: str = Depends(viewer)):
    """`mine`: your share of shared expenses plus your personal ones. `shared`: the whole of what the couple's space
    spent. In euros; other currencies use the reference rate of the day. `same_point` is last month up to the same day,
    a fair comparison while the month is still running."""
    today = local_today()
    month = check_month(month or today.isoformat()[:7])
    first = month_add(month, -11)
    gids = my_group_ids(user)
    if scope == "shared":
        gids = [r["id"] for r in q("SELECT id FROM groups WHERE kind = 'couple'") if r["id"] in gids]
    marks = ",".join("?" * len(gids)) or "NULL"
    value = "e.owed" if scope == "mine" else "SUM(e.owed)"
    tail = "AND e.member_id IN (SELECT id FROM members WHERE user = ?)" if scope == "mine" else "GROUP BY x.id"
    rows = q(f"""SELECT x.id, x.group_id, x.day, x.kind, x.category, g.currency, g.kind AS space, {value} AS v
                 FROM expenses x JOIN entries e ON e.expense_id = x.id JOIN groups g ON g.id = x.group_id
                 WHERE x.group_id IN ({marks}) AND x.deleted_at IS NULL AND x.kind != 'transfer'
                   AND x.day >= ? AND x.day < ? {tail}""",
             (*gids, f"{first}-01", f"{month_add(month, 1)}-01", *([user] if scope == "mine" else [])))
    months, cats, spaces = {}, {}, {}
    income, same_point, unconverted = 0, 0, 0
    prev = month_add(month, -1)
    running = month == today.isoformat()[:7]
    for r in rows:
        v = r["v"]
        if r["currency"] != HOME:
            try:
                v = round(v * float(fx.rate_for(r["day"], r["currency"], HOME)[0]))
            except fx.NoRate:
                unconverted += 1
                continue
        m = r["day"][:7]
        if r["kind"] == "income" and r["space"] == "personal":
            income += v if m == month else 0   # salary is income, not negative spending
            continue
        v = -v if r["kind"] == "income" else v  # a shared refund gives part of the spending back
        months[m] = months.get(m, 0) + v
        if m == prev and (not running or int(r["day"][8:]) <= today.day):
            same_point += v
        if m == month:
            cats[r["category"]] = cats.get(r["category"], 0) + v
            spaces[r["group_id"]] = spaces.get(r["group_id"], 0) + v
    span = [month_add(first, i) for i in range(12)]
    days = (date.fromisoformat(f"{month_add(month, 1)}-01") - timedelta(days=1)).day
    return {"month": month, "currency": HOME, "total": months.get(month, 0), "income": income,
            "previous": months.get(prev, 0), "same_point": same_point, "running": running,
            "day": today.day if running else days, "by_category": ranked(cats), "by_space": ranked(spaces),
            "months": [{"month": m, "amount": months.get(m, 0)} for m in span], "unconverted": unconverted}
