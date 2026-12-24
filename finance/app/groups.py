"""Spaces (trips, the couple, personal), their people, balances, saved splits, repeating expenses and history."""
import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .core import ex, my_group_ids, now, q, q1, record, space, tx, users, viewer
from .ledger import ExpenseIn, Split, balances, plan, run_recurring, set_deleted, update
from .schemas import Event, Recurring, Space, Undone, returns

router = APIRouter()
CUR = r"^[A-Z]{3}$"


class MemberIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    user: str | None = Field(None, description="The app user this is; they see the space")


class GroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    emoji: str = Field("👥", max_length=8)
    currency: str = Field("EUR", pattern=CUR)
    members: list[MemberIn] = Field([], description="Besides you, who is always in")


class GroupPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=60)
    emoji: str | None = Field(None, max_length=8)
    currency: str | None = Field(None, pattern=CUR, description="Only while there are no expenses")
    simplify: bool | None = Field(None, description="true: fewest payments; false: who owes whom, expense by expense")
    archived: bool | None = None
    default_split: Split | None = Field(None, description="Split new expenses start with; mode equal clears it")


class MemberPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=40)
    pay_info: str | None = Field(None, max_length=60, description="MB WAY number or IBAN, shown when paying them back")
    active: bool | None = Field(None, description="false: left the space (only when settled up)")


class PresetIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    split: Split


class RecurringPatch(BaseModel):
    active: bool


def full(gid, user):
    g = space(gid, user)
    bal = balances(gid)
    for m in g["members"]:
        m.update(bal[m["id"]])
    g["plan"] = [{"from": a, "to": b, "amount": v} for a, b, v in plan(g)]
    g["presets"] = [{**p, "split": json.loads(p["split"])}
                    for p in q("SELECT id, name, split FROM split_presets WHERE group_id = ? ORDER BY id", (gid,))]
    s = q1("SELECT COUNT(*) AS n, MAX(day) AS last FROM expenses WHERE group_id = ? AND deleted_at IS NULL", (gid,))
    last = q1("""SELECT currency FROM expenses WHERE group_id = ? AND deleted_at IS NULL AND kind != 'transfer'
                 ORDER BY id DESC LIMIT 1""", (gid,))
    g["expenses"], g["last_day"], g["last_currency"] = s["n"], s["last"], last["currency"] if last else g["currency"]
    return g


@router.get("/api/groups", tags=["Spaces"], summary="Spaces of a person, with balances",
            **returns(list[Space]))
def list_groups(user: str = Depends(viewer)):
    """Only spaces this person is in. `net` per member: positive = the others owe them. Shared first, then by use."""
    run_recurring()
    out = [full(i, user) for i in my_group_ids(user)]
    order = {"couple": 0, "personal": 1, "group": 2}
    out.sort(key=lambda g: g["last_day"] or g["created_at"][:10], reverse=True)
    return sorted(out, key=lambda g: (g["archived_at"] is not None, order[g["kind"]]))


@router.post("/api/groups", tags=["Spaces"], summary="New space",
             **returns(Space))
def create_group(body: GroupIn, user: str = Depends(viewer)):
    names = [user.lower(), *(m.name.strip().lower() for m in body.members)]
    if len(set(names)) != len(names):
        raise HTTPException(422, "Two people with the same name")
    for m in body.members:
        if m.user and m.user not in users():
            raise HTTPException(422, f"Unknown user {m.user!r}")
    with tx():
        gid = ex("INSERT INTO groups(name, emoji, currency, created_by, created_at) VALUES (?,?,?,?,?)",
                 (body.name.strip(), body.emoji or "👥", body.currency, user, now()))
        for i, m in enumerate([MemberIn(name=user, user=user), *body.members]):
            ex("INSERT INTO members(group_id, name, user, position) VALUES (?,?,?,?)", (gid, m.name.strip(), m.user, i))
        record(user, gid, "space", "Space created")
    return full(gid, user)


@router.get("/api/groups/{gid}", tags=["Spaces"], summary="One space: people, balances, payments to settle up",
            **returns(Space, 404))
def get_group(gid: int, user: str = Depends(viewer)):
    run_recurring()
    return full(gid, user)


@router.patch("/api/groups/{gid}", tags=["Spaces"], summary="Change a space",
              **returns(Space, 404, 409))
def patch_group(gid: int, body: GroupPatch, user: str = Depends(viewer)):
    g = space(gid, user)
    d = body.model_dump(exclude_unset=True)
    if "currency" in d and d["currency"] != g["currency"] and q1("SELECT 1 AS x FROM expenses WHERE group_id = ?", (gid,)):
        raise HTTPException(409, "The currency is fixed once there are expenses")
    if d.get("archived") and g["kind"] != "group":
        raise HTTPException(409, "This space is always there")
    if body.default_split and {*body.default_split.members, *body.default_split.values} - {m["id"] for m in g["members"]}:
        raise HTTPException(422, "Somebody in this split is not in the space")
    with tx():
        for k in ("name", "emoji", "currency", "simplify"):
            if d.get(k) is not None:
                ex(f"UPDATE groups SET {k} = ? WHERE id = ?", (d[k], gid))
        if "archived" in d:
            ex("UPDATE groups SET archived_at = ? WHERE id = ?", (now() if d["archived"] else None, gid))
        if "default_split" in d:
            plain = body.default_split is None or body.default_split.mode == "equal"
            ex("UPDATE groups SET default_split = ? WHERE id = ?", (None if plain else body.default_split.model_dump_json(), gid))
    return full(gid, user)


# ---------- people ----------
@router.post("/api/groups/{gid}/members", tags=["Spaces"], summary="Add a person",
             **returns(Space, 404, 409))
def add_member(gid: int, body: MemberIn, user: str = Depends(viewer)):
    g = space(gid, user)
    if g["kind"] == "personal":
        raise HTTPException(409, "The personal space is only yours")
    if body.user and body.user not in users():
        raise HTTPException(422, f"Unknown user {body.user!r}")
    if any(m["name"].lower() == body.name.strip().lower() for m in g["members"]):
        raise HTTPException(409, "There is already somebody with that name")
    ex("INSERT INTO members(group_id, name, user, position) VALUES (?,?,?,?)",
       (gid, body.name.strip(), body.user, len(g["members"])))
    return full(gid, user)


@router.patch("/api/groups/{gid}/members/{mid}", tags=["Spaces"], summary="Rename, payment details, leave or return",
              **returns(Space, 404, 409))
def patch_member(gid: int, mid: int, body: MemberPatch, user: str = Depends(viewer)):
    g = space(gid, user)
    m = next((m for m in g["members"] if m["id"] == mid), None)
    if not m:
        raise HTTPException(404, "Not found")
    if body.active is False:
        if mid == g["me"]:
            raise HTTPException(409, "You cannot remove yourself")
        if balances(gid)[mid]["net"]:
            raise HTTPException(409, f"Settle up with {m['name']} first")
        if not q1("SELECT 1 AS x FROM entries WHERE member_id = ?", (mid,)):
            ex("DELETE FROM members WHERE id = ?", (mid,))  # never used: no trace needed
            return full(gid, user)
    for k, v in body.model_dump(exclude_none=True).items():
        ex(f"UPDATE members SET {k} = ? WHERE id = ?", (v.strip() if isinstance(v, str) else int(v), mid))
    return full(gid, user)


# ---------- saved splits ----------
@router.post("/api/groups/{gid}/presets", tags=["Spaces"], summary="Save a split to use again",
             **returns(Space, 404))
def add_preset(gid: int, body: PresetIn, user: str = Depends(viewer)):
    g = space(gid, user)
    if {*body.split.members, *body.split.values} - {m["id"] for m in g["members"]}:
        raise HTTPException(422, "Somebody in this split is not in the space")
    if body.split.mode in ("exact", "items"):
        raise HTTPException(422, "Only splits that work for any amount can be saved")
    ex("INSERT INTO split_presets(group_id, name, split) VALUES (?,?,?)", (gid, body.name.strip(), body.split.model_dump_json()))
    return full(gid, user)


@router.delete("/api/groups/{gid}/presets/{pid}", tags=["Spaces"], summary="Forget a saved split",
               **returns(Space, 404))
def delete_preset(gid: int, pid: int, user: str = Depends(viewer)):
    space(gid, user)
    ex("DELETE FROM split_presets WHERE id = ? AND group_id = ?", (pid, gid))
    return full(gid, user)


# ---------- repeating ----------
def recurring_of(gid):
    return [{**{k: r[k] for k in ("id", "unit", "every", "start_day", "next_day", "end_day")}, "active": bool(r["active"]),
             "template": json.loads(r["template"])}
            for r in q("SELECT * FROM recurring WHERE group_id = ? ORDER BY active DESC, next_day", (gid,))]


@router.get("/api/groups/{gid}/recurring", tags=["Spaces"], summary="Repeating expenses",
            **returns(list[Recurring], 404))
def list_recurring(gid: int, user: str = Depends(viewer)):
    space(gid, user)
    return recurring_of(gid)


@router.patch("/api/groups/{gid}/recurring/{rid}", tags=["Spaces"], summary="Stop or resume a repeating expense",
              **returns(list[Recurring], 404))
def patch_recurring(gid: int, rid: int, body: RecurringPatch, user: str = Depends(viewer)):
    """What was already added stays. Resuming adds the ones missed meanwhile."""
    space(gid, user)
    ex("UPDATE recurring SET active = ? WHERE id = ? AND group_id = ?", (int(body.active), rid, gid))
    run_recurring()
    return recurring_of(gid)


# ---------- history ----------
@router.get("/api/groups/{gid}/events", tags=["Spaces"], summary="History: who did what, newest first",
            **returns(list[Event], 404))
def list_events(gid: int, expense_id: int | None = None, limit: int = 100, user: str = Depends(viewer)):
    """`can_undo` is true for the last change of each expense."""
    space(gid, user)
    rows = q("""SELECT e.id, e.at, e.user, e.expense_id, e.action, e.title, e.detail, e.undone,
                       e.id = (SELECT MAX(id) FROM events l WHERE l.expense_id = e.expense_id) AS last
                FROM events e WHERE e.group_id = ? AND (? IS NULL OR e.expense_id = ?) ORDER BY e.id DESC LIMIT ?""",
             (gid, expense_id, expense_id, min(limit, 500)))
    for r in rows:
        r["can_undo"] = bool(r.pop("last")) and r["action"] in ("create", "update", "delete") and not r["undone"]
        r["undone"] = bool(r["undone"])
    return rows


@router.post("/api/groups/{gid}/events/{eid}/undo", tags=["Spaces"], summary="Undo a change",
             **returns(Undone, 404, 409))
def undo(gid: int, eid: int, user: str = Depends(viewer)):
    """Adding is undone by deleting, deleting by restoring, an edit by putting the old values back."""
    g = space(gid, user)
    e = next((x for x in list_events(gid, limit=500, user=user) if x["id"] == eid), None)
    if not e or not e["can_undo"]:
        raise HTTPException(409, "It was changed again since then")
    row = q1("SELECT * FROM expenses WHERE id = ?", (e["expense_id"],))
    with tx():
        if e["action"] == "update":
            before = json.loads(q1("SELECT before FROM events WHERE id = ?", (eid,))["before"])
            update(g, row, ExpenseIn(**before), user)
        else:
            set_deleted(g, row, user, deleted=e["action"] == "create")
        ex("UPDATE events SET undone = 1 WHERE id = ?", (eid,))
    return {"ok": True, "expense_id": row["id"]}

