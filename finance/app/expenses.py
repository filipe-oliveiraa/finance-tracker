"""Expenses: add, change, delete, search, title suggestions, exchange rates and receipts."""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from . import db, fx
from .core import ex, my_group_ids, norm, now, q, q1, space, tx, viewer
from .ledger import ExpenseIn, create, expense_rows, set_deleted, template_of, update
from .schemas import Category, Expense, ExpenseList, Ok, Rate, Title, returns, returns_file

router = APIRouter()
MAX_RECEIPT = 12 * 2**20


def own(eid, user, deleted=False):
    """(space, expense row) if this person may see it."""
    row = q1("SELECT * FROM expenses WHERE id = ?", (eid,))
    if not row or (row["deleted_at"] and not deleted):
        raise HTTPException(404, "Not found")
    return space(row["group_id"], user), row


def one(eid):
    return expense_rows("id = ?", (eid,))[0]


@router.get("/api/expenses", tags=["Expenses"], summary="Expenses of one space, or a search over all of them",
            **returns(ExpenseList, 404))
def list_expenses(user: str = Depends(viewer), group: int | None = None, text: str = "", category: str = "",
                  kind: str = "", since: str = "", until: str = "", deleted: bool = False, limit: int = 100, offset: int = 0):
    """`text` looks in title, note, people and amount, ignoring accents. `total` counts every match."""
    gids = my_group_ids(user)
    if group is not None:
        space(group, user)
        gids = [group]
    if not gids:
        return {"total": 0, "expenses": []}
    where = [f"group_id IN ({','.join('?' * len(gids))})", f"deleted_at IS {'NOT ' if deleted else ''}NULL"]
    args = [*gids]
    for value, sql in ((category, "category = ?"), (kind, "kind = ?"), (since, "day >= ?"), (until, "day <= ?")):
        if value:
            where.append(sql)
            args.append(value)
    rows = expense_rows(" AND ".join(where), args)
    if text.strip():
        marks = ",".join("?" * len(gids))
        names = {m["id"]: m["name"] for m in q(f"SELECT id, name FROM members WHERE group_id IN ({marks})", gids)}
        words = norm(text).split()

        def hay(r):
            amount = f"{r['amount'] / 100:.2f}"
            who = " ".join(names.get(e["member_id"], "") for e in r["entries"] if e["paid"])
            items = " ".join(i["name"] for i in r["split"]["items"])
            return norm(f"{r['title']} {r['note']} {who} {items} {amount} {amount.replace('.', ',')}")
        rows = [r for r in rows if all(w in hay(r) for w in words)]
    return {"total": len(rows), "expenses": rows[offset:offset + min(limit, 1000)]}


@router.post("/api/groups/{gid}/expenses", tags=["Expenses"], summary="Add an expense, income or payment",
             **returns(Expense, 404, 409))
def add_expense(gid: int, body: ExpenseIn, user: str = Depends(viewer)):
    """Amounts are integers in minor units (cents). Send a `key` so a retry never adds it twice."""
    return one(create(space(gid, user), body, user))


@router.get("/api/expenses/{eid}", tags=["Expenses"], summary="One expense",
            **returns(Expense, 404))
def get_expense(eid: int, user: str = Depends(viewer)):
    own(eid, user, deleted=True)
    return one(eid)


@router.put("/api/expenses/{eid}", tags=["Expenses"], summary="Change an expense",
            **returns(Expense, 404))
def put_expense(eid: int, body: ExpenseIn, future: bool = False, user: str = Depends(viewer)):
    """Replaces every field. `future`: a repeating expense also uses the new values from the next time on."""
    g, row = own(eid, user)
    with tx():
        update(g, row, body, user)
        if future and row["recurring_id"]:
            ex("UPDATE recurring SET template = ? WHERE id = ?", (template_of(body), row["recurring_id"]))
    return one(eid)


@router.delete("/api/expenses/{eid}", tags=["Expenses"], summary="Delete an expense (can be restored)",
               **returns(Ok, 404))
def delete_expense(eid: int, user: str = Depends(viewer)):
    g, row = own(eid, user)
    set_deleted(g, row, user)
    return {"ok": True}


@router.post("/api/expenses/{eid}/restore", tags=["Expenses"], summary="Bring back a deleted expense",
             **returns(Expense, 404))
def restore_expense(eid: int, user: str = Depends(viewer)):
    g, row = own(eid, user, deleted=True)
    if row["deleted_at"]:
        set_deleted(g, row, user, deleted=False)
    return one(eid)


@router.get("/api/titles", tags=["Expenses"], summary="Titles used before, most used first, with their category",
            **returns(list[Title]))
def titles(user: str = Depends(viewer), limit: int = 200):
    gids = my_group_ids(user)
    if not gids:
        return []
    return q(f"""SELECT title, category, COUNT(*) AS n, MAX(id) AS last FROM expenses
                 WHERE group_id IN ({",".join("?" * len(gids))}) AND deleted_at IS NULL AND kind != 'transfer'
                 GROUP BY title COLLATE NOCASE ORDER BY n DESC, last DESC LIMIT ?""", (*gids, min(limit, 500)))


@router.get("/api/fx", tags=["Expenses"], summary="Reference exchange rate of a day",
            **returns(Rate, 404))
def get_rate(day: str, base: str, quote: str):
    """`rate_day` is earlier than `day` on weekends and holidays, when central banks publish nothing."""
    if not (len(base) == len(quote) == 3 and (base + quote).isalpha() and len(day) == 10):
        raise HTTPException(422, "Bad currency or day")
    try:
        rate, rate_day = fx.rate_for(day, base.upper(), quote.upper())
    except fx.NoRate as e:
        raise HTTPException(404, str(e)) from None
    return {"rate": float(rate), "rate_day": rate_day}


# ---------- categories ----------
class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=30)
    emoji: str = Field("💶", max_length=8)


class CategoryPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=30)
    emoji: str | None = Field(None, min_length=1, max_length=8)
    hidden: bool | None = None


@router.get("/api/categories", tags=["Expenses"], summary="Categories",
            **returns(list[Category]))
def categories():
    return [{**c, "hidden": bool(c["hidden"])} for c in q("SELECT * FROM categories ORDER BY position, id")]


@router.post("/api/categories", tags=["Expenses"], summary="New category",
             **returns(list[Category]))
def add_category(body: CategoryIn, user: str = Depends(viewer)):
    cid = "c-" + secrets.token_hex(4)
    ex("INSERT INTO categories(id, name, emoji, position) SELECT ?, ?, ?, COALESCE(MAX(position), 0) + 1 FROM categories",
       (cid, body.name.strip(), body.emoji))
    return categories()


@router.patch("/api/categories/{cid}", tags=["Expenses"], summary="Rename or hide a category",
              **returns(list[Category], 409))
def patch_category(cid: str, body: CategoryPatch, user: str = Depends(viewer)):
    if body.hidden and cid == "other":
        raise HTTPException(409, "“Other” is always there")
    for k, v in body.model_dump(exclude_none=True).items():
        ex(f"UPDATE categories SET {k} = ? WHERE id = ?", (int(v) if isinstance(v, bool) else v.strip(), cid))
    return categories()


# ---------- receipts ----------
def sniff(data: bytes):
    """File type from its first bytes: the name and Content-Type sent along are not trusted."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg", "jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png", "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    if data[:5] == b"%PDF-":
        return "application/pdf", "pdf"
    return None


@router.post("/api/expenses/{eid}/receipts", tags=["Receipts"], summary="Attach a photo or PDF",
             **returns(Expense, 404, 413, 415))
async def add_receipt(eid: int, request: Request, user: str = Depends(viewer)):
    """The body is the file itself (JPEG, PNG, WebP or PDF, up to 12 MB)."""
    own(eid, user)
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_RECEIPT:
            raise HTTPException(413, "The file is over 12 MB")
    kind = sniff(data)
    if not kind:
        raise HTTPException(415, "Only photos (JPEG, PNG, WebP) and PDF")
    folder = db.DATA_DIR / "receipts"
    folder.mkdir(exist_ok=True)
    name = f"{eid}-{secrets.token_hex(8)}.{kind[1]}"
    (folder / name).write_bytes(data)
    ex("INSERT INTO receipts(expense_id, file, mime, bytes, created_at) VALUES (?,?,?,?,?)",
       (eid, name, kind[0], len(data), now()))
    return one(eid)


def receipt(rid, user):
    r = q1("SELECT * FROM receipts WHERE id = ?", (rid,))
    if not r:
        raise HTTPException(404, "Not found")
    own(r["expense_id"], user, deleted=True)
    return r


@router.get("/api/receipts/{rid}", tags=["Receipts"], summary="The file",
            response_class=Response, **returns_file("image/jpeg", "image/png", "image/webp", "application/pdf", what="The file"))
def get_receipt(rid: int, user: str = Depends(viewer)):
    r = receipt(rid, user)
    return FileResponse(db.DATA_DIR / "receipts" / r["file"], media_type=r["mime"], content_disposition_type="inline",
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=86400"})


@router.delete("/api/receipts/{rid}", tags=["Receipts"], summary="Remove a receipt",
               **returns(Expense, 404))
def delete_receipt(rid: int, user: str = Depends(viewer)):
    r = receipt(rid, user)
    ex("DELETE FROM receipts WHERE id = ?", (rid,))
    (db.DATA_DIR / "receipts" / r["file"]).unlink(missing_ok=True)
    return one(r["expense_id"])

