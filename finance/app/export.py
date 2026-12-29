"""Take the data out: spreadsheet, PDF statement and a full JSON copy."""
import csv
import io
import json

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from .core import local_today, my_group_ids, q, space, viewer
from .ledger import balances, expense_rows, money_text, plan
from .money import fmt
from .schemas import Export, returns, returns_file

router = APIRouter()
KIND = {"expense": "Expense", "income": "Income", "transfer": "Payment"}


def safe(text):
    """A cell starting with one of these is run as a formula by Excel and Google Sheets."""
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def filename(g, ext):
    name = "".join(c if c.isalnum() and c.isascii() else "-" for c in g["name"]).strip("-") or "space"
    return {"Content-Disposition": f'attachment; filename="{name}-{local_today()}.{ext}"', "Cache-Control": "no-store"}


def oldest_first(gid):
    return expense_rows("group_id = ? AND deleted_at IS NULL", (gid,))[::-1]


@router.get("/api/groups/{gid}/export.csv", tags=["Export"], summary="Spreadsheet of a space",
            response_class=Response, **returns_file("text/csv", what="CSV file"))
def export_csv(gid: int, style: str = "pt", user: str = Depends(viewer)):
    """`pt`: semicolons and decimal commas (Excel in Portuguese); `en`: commas and decimal points. One column per
    person with the effect on their balance; each column adds up to that person's balance."""
    g = space(gid, user)
    names = {m["id"]: m["name"] for m in g["members"]}
    cats = {c["id"]: c["name"] for c in q("SELECT id, name FROM categories")}
    sep = "," if style == "pt" else "."
    out = io.StringIO()
    w = csv.writer(out, delimiter=";" if style == "pt" else ",")
    w.writerow(["Date", "Title", "Type", "Category", "Paid by", "Amount", "Currency", "Rate", f"Amount in {g['currency']}",
                "Note", *(safe(n) for n in names.values())])
    for r in oldest_first(gid):
        sign = -1 if r["kind"] == "income" else 1
        eff = {e["member_id"]: sign * (e["paid"] - e["owed"]) for e in r["entries"]}
        w.writerow([r["day"], safe(r["title"]), KIND[r["kind"]], "" if r["kind"] == "transfer" else safe(cats[r["category"]]),
                    safe(" + ".join(names[p["member_id"]] for p in r["paid"])), fmt(r["amount"], r["currency"], sep),
                    r["currency"], f"{r['rate']:g}".replace(".", sep), fmt(r["base_amount"], g["currency"], sep), safe(r["note"]),
                    *(fmt(eff.get(m, 0), g["currency"], sep) for m in names)])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8", headers=filename(g, "csv"))


@router.get("/api/groups/{gid}/export.pdf", tags=["Export"], summary="Statement to send to people without the app",
            response_class=Response, **returns_file("application/pdf", what="PDF file"))
def export_pdf(gid: int, user: str = Depends(viewer)):
    from fpdf import FPDF  # loaded only here: it is slow to import on the Pi
    g = space(gid, user)
    cur = g["currency"]
    names = {m["id"]: m["name"] for m in g["members"]}
    cats = {c["id"]: c["name"] for c in q("SELECT id, name FROM categories")}

    def t(s):  # the built-in PDF fonts know Western European letters and €, not emoji
        s = s.replace("→", "to").encode("cp1252", "ignore").decode("cp1252").strip()
        return s.replace("€", "EUR").encode("latin-1", "ignore").decode("latin-1")

    pdf = FPDF()
    pdf.set_auto_page_break(True, 15)
    pdf.add_page()
    pdf.set_title(t(g["name"]) or "Statement")
    pdf.set_font("helvetica", "B", 20)
    pdf.cell(0, 10, t(g["name"]) or "Statement", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)
    rows = oldest_first(gid)
    spent = sum(-r["base_amount"] if r["kind"] == "income" else r["base_amount"] for r in rows if r["kind"] != "transfer")
    pdf.cell(0, 6, t(f"{local_today()}, {len(rows)} entries, total spent {money_text(spent, cur)}"),
             new_x="LMARGIN", new_y="NEXT")

    def heading(s):
        pdf.ln(4)
        pdf.set_font("helvetica", "B", 13)
        pdf.cell(0, 8, s, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", "", 10)

    heading("Balances")
    for m, b in balances(gid).items():
        word = "gets back" if b["net"] > 0 else "owes" if b["net"] < 0 else "settled up"
        line = f"{names[m]}: {word}{f' {money_text(abs(b["net"]), cur)}' if b['net'] else ''}"
        pdf.cell(0, 6, t(line), new_x="LMARGIN", new_y="NEXT")
    steps = plan(g)
    if steps:
        heading("To settle up")
        for a, b, v in steps:
            pdf.cell(0, 6, t(f"{names[a]} pays {names[b]} {money_text(v, cur)}"), new_x="LMARGIN", new_y="NEXT")
    heading("Entries")
    pdf.set_font("helvetica", "", 9)
    with pdf.table(col_widths=(20, 62, 34, 34, 30), text_align=("LEFT", "LEFT", "LEFT", "LEFT", "RIGHT"), line_height=5.5,
                   borders_layout="HORIZONTAL_LINES") as table:
        head = table.row()
        for h in ("Date", "Title", "Category", "Paid by", "Amount"):
            head.cell(h)
        for r in rows:
            line = table.row()
            line.cell(r["day"])
            line.cell(t(r["title"]) or "-")
            line.cell(t("Payment" if r["kind"] == "transfer" else cats[r["category"]]))
            line.cell(t(", ".join(names[p["member_id"]] for p in r["paid"])))
            foreign = f" ({fmt(r['amount'], r['currency'])} {r['currency']})" if r["currency"] != cur else ""
            line.cell(t(f"{'-' if r['kind'] == 'income' else ''}{fmt(r['base_amount'], cur)}{foreign}"))
    return Response(bytes(pdf.output()), media_type="application/pdf", headers=filename(g, "pdf"))


@router.get("/api/export.json", tags=["Export"], summary="Everything a person can see, for scripts and safekeeping",
            **returns(Export))
def export_json(user: str = Depends(viewer)):
    """Receipts are listed but not included (get each one from `/api/receipts/{id}`)."""
    out = {"exported": str(local_today()), "user": user, "groups": [],
           "categories": q("SELECT * FROM categories ORDER BY position")}
    for gid in my_group_ids(user):
        g = space(gid, user)
        g["recurring"] = [{**r, "template": json.loads(r["template"])}
                          for r in q("SELECT * FROM recurring WHERE group_id = ? AND deleted_at IS NULL", (gid,))]
        g["entries"] = oldest_first(gid)
        out["groups"].append(g)
    return Response(json.dumps(out, ensure_ascii=False, indent=1), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="finance-{local_today()}.json"',
                             "Cache-Control": "no-store"})
