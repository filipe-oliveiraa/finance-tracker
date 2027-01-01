"""End-to-end test: a phone-sized browser adds, splits and settles expenses, including with no connection.

Usage: python tests/e2e.py [--chrome /path/to/chrome] [--shots DIR]
Starts the app on a free port with a throwaway data folder, drives it with Playwright, exits non-zero on failure.
"""
import argparse
import json
import os
import re
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
import zlib
from datetime import date, timedelta
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
AUDIT_JS = (Path(__file__).parent / "ux_audit.js").read_text()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def png(path, w=60, h=90):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    raw = b"".join(b"\0" + bytes([200, 200, 190]) * w for _ in range(h))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def seed(base):
    """A few months of history, so charts and lists have something to show."""
    def call(method, path, body=None, user="Alex"):
        sep = "&" if "?" in path else "?"
        r = urllib.request.Request(f"{base}api/{path}{sep}user={user}", method=method,
                                   data=json.dumps(body).encode() if body else None, headers={"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(r))
    us, me = call("GET", "groups")
    ids = {m["name"]: m["id"] for m in us["members"]}
    today = date.today()
    for back in range(5):
        first = (today.replace(day=1) - timedelta(days=30 * back)).replace(day=1)
        for title, category, amount, who in (("Continente", "groceries", 8640 + 910 * back, "Alex"),
                                             ("Luz EDP", "bills", 5410, "Sam"),
                                             ("Jantar Tasca", "restaurants", 3850 - 300 * back, "Sam")):
            call("POST", f"groups/{us['id']}/expenses", {"title": title, "category": category, "amount": amount,
                                                         "day": first.isoformat(), "paid": [{"member_id": ids[who]}]})
        call("POST", f"groups/{me['id']}/expenses", {"title": "Ginásio", "category": "sport", "amount": 3500,
                                                     "day": first.isoformat(), "paid": [{"member_id": me["me"]}]})


# An iPhone 15 on iOS 26 as measured on a real one: 291 px of keyboard, and a glass bar of 68 px that floats above it
IPHONE = """const has = CSS.supports.bind(CSS); CSS.supports = (...a) => a[0] === "-webkit-touch-callout" || has(...a);
window.keyboard = (open, bounce = 0) => {
  const v = visualViewport, set = (k, get) => Object.defineProperty(v, k, { configurable: true, get });
  delete v.height; delete v.offsetTop;
  if (open) { set("height", () => innerHeight - 291); set("offsetTop", () => bounce); }
  v.dispatchEvent(new Event(bounce ? "scroll" : "resize"));
};"""


def drag(page, x, y, dy):
    """A finger, slowly, so that touchmove runs as on a phone."""
    cdp = page.context.new_cdp_session(page)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    for i in range(1, 11):
        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y + dy * i / 10}]})
        page.wait_for_timeout(16)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    ap.add_argument("--shots")
    args = ap.parse_args()
    port, data = free_port(), tempfile.mkdtemp()
    env = {**os.environ, "DATA_DIR": data, "FIN_USERS": "Alex,Sam"}
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--no-proxy-headers"],
                              cwd=ROOT / "finance", env=env)
    base = f"http://127.0.0.1:{port}/"
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(base + "healthz")
                break
            except OSError:
                time.sleep(0.25)
        seed(base)
        with sync_playwright() as p:
            browser = p.chromium.launch(**({"executable_path": args.chrome} if args.chrome else {}))
            ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, color_scheme="light",
                                      has_touch=True)
            ctx.add_init_script(IPHONE)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            view, sheet, toast = page.locator("#view"), page.locator("#sheet"), page.locator("#toast")

            def shot(name):
                if args.shots:
                    Path(args.shots).mkdir(parents=True, exist_ok=True)
                    page.wait_for_timeout(250)
                    page.screenshot(path=f"{args.shots}/{name}.png")

            problems = []

            def audit(where):
                page.wait_for_timeout(300)
                found = page.evaluate(AUDIT_JS)
                # Month columns are 30 px wide but 142 tall, and the arrows above do the same
                found["small"] = [x for x in found["small"] if not x.startswith("button.col ")]
                bad = {k: v for k, v in found.items() if v}
                if bad:
                    problems.append(f"{where}: {bad}")

            page.goto(base)
            page.get_by_role("button", name="Alex").click()
            expect(view).to_contain_text("Your spending in")
            expect(view).to_contain_text(re.compile(r"(Sam owes you|You owe Sam)"))
            shot("home")

            # The fast path: +, amount, title, Save. The category follows the title
            page.locator("#add").click()
            page.locator("#x-amount").fill("32,50")
            page.locator("#x-title").fill("Farmácia Central")
            expect(page.locator("#x-cat")).to_have_value("health")
            expect(page.locator("#x-result")).to_contain_text("16,25")
            shot("add")

            # With the keyboard open, on 793 px of page: every field and Save stay in sight, and nothing moves while typing
            page.set_viewport_size({"width": 393, "height": 793})
            page.wait_for_timeout(200)
            page.evaluate("keyboard(true)")
            page.locator("#x-title").focus()
            tops = set()
            for text in ("F", "Contin", "Farmácia Central"):
                page.locator("#x-title").fill(text)
                tops.add(round(page.locator("#x-title").bounding_box()["y"]))
            assert len(tops) == 1, f"the title field moves while typing: {tops}"
            head = page.locator(".sheet-head").bounding_box()
            for field in (".sheet-head .gold", "#x-amount", "#x-title", "[data-panel=split]", "#x-result", "#x-cat", "#x-day"):
                box = page.locator(field).bounding_box()
                assert "head" in field or box["y"] >= head["y"] + head["height"] - 1, f"{field} is under the header"
                assert box["y"] >= 0 and box["y"] + box["height"] <= 793 - 291 - 68, f"{field} is under the keyboard or its bar"
            shot("add-keyboard")
            # The page bounces under a finger and reports nonsense: the sheet stays right above the keyboard
            page.evaluate("keyboard(true, -212)")
            page.wait_for_timeout(400)
            box = page.locator(".sheet-body").bounding_box()
            assert abs(box["y"] + box["height"] - (793 - 291)) < 2, f"the sheet left the keyboard: {box}"
            # Dragging it puts the keyboard away and shows everything; a row of chips still slides without that
            page.locator("#x-title").focus()
            drag(page, 200, 420, -60)
            assert page.evaluate("document.activeElement.tagName") != "INPUT", "the keyboard stays open"
            page.evaluate("keyboard(false)")
            page.wait_for_timeout(200)
            assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--kb')") == "0px"
            expect(sheet.get_by_role("button", name="Note, receipt, repeat, income")).to_be_in_viewport(ratio=1)
            shot("add-dragged")
            page.set_viewport_size({"width": 390, "height": 844})
            sheet.locator(".gold").click()
            expect(toast).to_contain_text("Saved")

            # A trip with people who do not use the app
            page.goto(base + "#/")
            page.get_by_role("button", name="New trip or group").click()
            page.locator("#g-name").fill("Algarve")
            sheet.get_by_role("button", name="Sam").click()
            for n in ("Rui", "Ana"):
                page.locator("#g-person").fill(n)
                sheet.get_by_role("button", name="Add", exact=True).click()
            shot("new-group")
            sheet.get_by_role("button", name="Create").click()
            expect(view).to_contain_text("No expenses here yet")
            trip = page.url

            # Your part typed, the rest worked out; then a restaurant bill by items with a tip
            page.locator("#add").click()
            page.locator("#x-amount").fill("100")
            page.locator("#x-title").fill("Supermercado")
            sheet.get_by_role("button", name="equally").click()
            sheet.get_by_role("radio", name="Amount").click()
            page.locator("[data-val]").nth(0).fill("40")
            expect(page.locator("[data-part]")).to_have_text([re.compile("40,00"), *[re.compile("20,00")] * 3])
            shot("split-amounts")
            sheet.locator(".gold").click()
            expect(view).to_contain_text("you lent")
            page.locator("#add").click()
            page.locator("#x-amount").fill("44")
            page.locator("#x-title").fill("Marisqueira")
            sheet.get_by_role("button", name="you", exact=True).click()
            sheet.get_by_role("button", name="Rui").click()
            sheet.locator("[data-panel=split]").click()
            sheet.get_by_role("radio", name="Items").click()
            page.locator("[data-iname='0']").fill("Arroz")
            page.locator("[data-iamount='0']").fill("30")
            sheet.locator("[data-iwho]").nth(2).click()
            sheet.get_by_role("button", name="Add item").click()
            page.locator("[data-iname='1']").fill("Vinho")
            page.locator("[data-iamount='1']").fill("10")
            sheet.locator("[data-iwho]").nth(4).click()
            expect(page.locator("#x-result")).to_contain_text(re.compile("You 11,00.*Rui 33,00"))
            shot("split-items")
            sheet.locator(".gold").click()
            expect(view).to_contain_text("Rui paid 44,00")

            # Percentages saved as a split, another currency with what the bank charged
            page.locator("#add").click()
            page.locator("#x-amount").fill("50")
            page.locator("#x-cur").select_option("USD")
            page.locator("#x-charged").fill("46,20")
            page.locator("#x-title").fill("Loja no aeroporto")
            expect(page.locator("#x-fx")).to_contain_text("1 USD = 0,9240 EUR")
            sheet.locator("[data-panel=split]").click()
            sheet.get_by_role("radio", name="%").click()
            page.locator("[data-val]").nth(0).fill("60")
            expect(page.locator("#x-result")).to_contain_text("60, not 100")
            page.locator("[data-val]").nth(1).fill("40")
            page.once("dialog", lambda d: d.accept("60/40"))
            sheet.get_by_role("button", name="Save this split").click()
            expect(sheet.get_by_role("button", name="60/40")).to_be_visible()
            shot("currency")
            sheet.locator(".gold").click()
            expect(view).to_contain_text("18,48")                    # 40% of the 46,20 euros charged
            shot("trip")

            # No connection: kept on the phone, sent once it is back, saved only once
            page.wait_for_function("navigator.serviceWorker.controller !== null", timeout=15000)
            page.reload()
            expect(view).to_contain_text("Loja no aeroporto")
            ctx.set_offline(True)
            page.locator("#add").click()
            page.locator("#x-cur").select_option("EUR")
            page.locator("#x-amount").fill("12")
            page.locator("#x-title").fill("Portagem")
            sheet.locator(".gold").click()
            expect(view).to_contain_text("Not sent yet")
            expect(page.locator("#note")).to_contain_text("1 expense to send")
            page.reload()                                            # the app itself opens with no connection
            expect(view).to_contain_text("Portagem")
            expect(view).to_contain_text("Marisqueira")
            expect(page.locator("#note")).to_contain_text("Offline")
            shot("offline")
            ctx.set_offline(False)
            page.evaluate("Outbox.flush()")
            expect(view).not_to_contain_text("Not sent yet")
            expect(page.locator(".row-btn", has_text="Portagem")).to_have_count(1)
            expect(page.locator("#note")).to_be_hidden()

            # Details, receipt, edit, delete and undo
            page.locator(".row-btn", has_text="Marisqueira").click()
            expect(sheet).to_contain_text("Arroz")
            png(Path(data) / "r.png")
            page.locator("#d-file").set_input_files(str(Path(data) / "r.png"))
            expect(sheet.locator(".thumbs img")).to_have_count(1)
            shot("details")
            audit("details")
            sheet.get_by_role("button", name="Edit").click()
            page.locator("#x-amount").fill("48")
            sheet.locator(".gold").click()
            expect(view).to_contain_text("Rui paid 48,00")
            page.locator(".row-btn", has_text="Portagem").click()
            sheet.get_by_role("button", name="Delete").click()
            expect(page.locator(".row-btn", has_text="Portagem")).to_have_count(0)
            toast.get_by_role("button", name="Undo").click()
            expect(page.locator(".row-btn", has_text="Portagem")).to_have_count(1)

            # Balances and settling up until nobody owes anything
            view.get_by_role("tab", name="Balances").click()
            expect(view).to_contain_text("To settle up")
            shot("balances")
            audit("balances")
            page.locator("[data-member]").nth(0).click()
            expect(sheet).to_contain_text("Your share of everything")
            shot("member")
            sheet.get_by_role("button", name="Close").click()
            for _ in range(5):
                if not page.locator("[data-pay]").count():
                    break
                page.locator("[data-pay]").first.click()
                sheet.get_by_role("button", name="Record").click()
                expect(toast).to_contain_text("Payment recorded")
                page.wait_for_timeout(500)
            expect(view).to_contain_text("Everybody is settled up")
            view.get_by_role("tab", name="Spending").click()
            expect(view).to_contain_text("By person")
            shot("trip-stats")

            # Undo from the history; the CSV and the PDF come out
            page.goto(trip + "/history")
            expect(view).to_contain_text("You added Supermercado")
            shot("history")
            gid = trip.rsplit("/", 1)[1]
            page.goto(trip + "/settings")
            page.get_by_role("radio", name="Who owes whom").click()
            expect(view).to_contain_text("Straight from the expenses")
            shot("settings")
            for ext in ("csv", "pdf"):
                assert page.request.get(f"{base}api/groups/{gid}/export.{ext}?user=Alex").ok

            # Spending: my share over every space; a category opens its expenses
            page.locator('#tabs a[data-tab="stats"]').click()
            expect(view).to_contain_text("By space")
            shot("spending")
            page.get_by_role("radio", name="The two of you").click()
            expect(view).to_contain_text("whoever paid")
            page.get_by_role("radio", name="Yours").click()
            view.locator(".hb", has_text="Groceries").first.click()
            expect(view).to_contain_text("found")
            shot("search")

            # Subscriptions and bills: added once, counted a month, added to the expenses only on their day
            page.goto(base + "#/stats")
            expect(view.get_by_role("link", name="Subscriptions and bills")).to_be_visible()
            page.goto(base + "#/")
            view.get_by_role("link", name="Subscriptions and bills").click()     # from Home too
            shot("subs-empty")
            today = date.today()

            def subscription(amount, title, space, day, repeat=None, category=None):
                view.get_by_role("button", name="Add subscription or bill").click()
                sheet.get_by_role("radio", name=space).click()
                page.locator("#x-amount").fill(amount)
                page.locator("#x-title").fill(title)
                if repeat:
                    page.locator("#x-rep").select_option(repeat)
                page.locator("#x-day").fill(day.isoformat())
                if category:
                    expect(page.locator("#x-cat")).to_have_value(category)
                shot(f"subs-add-{title.lower()}")
                sheet.get_by_role("button", name="Save").click()
                expect(view).to_contain_text(title)
            subscription("13,98", "Netflix", "Us", today, category="subscriptions")
            subscription("120", "Seguro", "Personal", today + timedelta(days=100), repeat="year", category="bills")
            subscription("650", "Renda", "Us", (today.replace(day=28) + timedelta(days=10)).replace(day=5), category="rent")
            subscription("2,99", "iCloud", "Personal", today + timedelta(days=40))
            expect(view.locator(".figure")).to_have_text(re.compile("344,98"))       # 6,99 + 325 + 2,99 + 10 a month
            expect(view).to_contain_text("Paid in")
            shot("subs")
            view.get_by_role("button", name="Netflix").click()
            shot("subs-one")
            sheet.get_by_role("button", name="Edit").click()
            page.locator("#x-amount").fill("15,98")
            shot("subs-edit")
            sheet.get_by_role("button", name="Save").click()
            expect(view.get_by_role("button", name="Netflix")).to_contain_text(re.compile("now 15,98"))
            view.get_by_role("button", name="iCloud").click()
            sheet.get_by_role("button", name="Stop").click()
            expect(view).to_contain_text("Stopped")
            page.locator("#toast").get_by_role("button", name="Undo").click()
            expect(view.locator("h2", has_text="Stopped")).to_have_count(0)
            subscription("5", "Engano", "Personal", today)
            page.locator("#toast").get_by_role("button", name="Undo").click()
            expect(view.get_by_role("button", name="Engano")).to_have_count(0)
            view.get_by_role("link", name="Spending").click()
            expect(view.locator("a.space", has_text="Subscriptions and bills")).to_contain_text("345,98")
            shot("subs-card")
            page.goto(base + "#/")
            card = view.locator("a.space", has_text="Subscriptions and bills")
            expect(card).to_contain_text(re.compile("Next: (Netflix|Renda)"))     # which is first depends on the day
            shot("subs-home")

            # Sam sees the shared spaces, never Alex's personal one
            page.goto(base + "#/me")
            page.get_by_role("button", name="I am somebody else").click()
            page.get_by_role("button", name="Sam").click()
            page.goto(base + "#/")
            expect(view).to_contain_text("Algarve")
            expect(view).to_contain_text("Only you see this")
            page.goto(base + "#/search")
            page.locator("#q").fill("ginasio")
            expect(view).to_contain_text("Nothing found")

            # The guide, from Me: the split example uses the real rules
            page.goto(base + "#/me")
            page.get_by_role("link", name="How to use").click()
            page.get_by_role("radio", name="Items").click()
            expect(page.locator("#g-result")).to_contain_text(re.compile("24,00.*18,00.*18,00"))
            page.locator("[data-jump=undo]").click()
            page.wait_for_timeout(900)
            shot("guide-jump")
            page.locator("#page").evaluate("(e) => e.scrollTo(0, 0)")

            # iOS 26, back from another app: fixed bars glued to the document. It never scrolls, so they stay at the bottom
            page.add_style_tag(content=".tabs { position: absolute !important }")
            page.mouse.move(195, 300)
            page.mouse.wheel(0, 250)
            page.wait_for_timeout(400)
            assert page.evaluate("document.querySelector('#view').getBoundingClientRect().top") < -50, "the content scrolls"
            assert page.evaluate("Math.round(document.querySelector('#tabs').getBoundingClientRect().bottom - innerHeight)") == 0
            assert page.evaluate("scrollY") == 0
            page.reload()

            # Accessibility floor in light and dark: 44 px targets, readable contrast, names, no sideways scroll
            for scheme in ("light", "dark"):
                page.emulate_media(color_scheme=scheme)
                for route_ in ("#/", "#/stats", "#/stats/fixed", "#/search", "#/me", "#/me/categories", "#/me/deleted",
                               "#/me/guide", f"#/g/{gid}",
                               f"#/g/{gid}/balances", f"#/g/{gid}/stats", f"#/g/{gid}/settings", f"#/g/{gid}/history"):
                    page.goto(base + route_)
                    audit(f"{scheme} {route_}")
                    if route_ in ("#/me", "#/me/guide"):
                        shot(f"{route_[2:].replace('/', '-')}-{scheme}")
                page.goto(base + f"#/g/{gid}")
                page.locator("#add").click()
                sheet.locator("[data-panel=split]").click()
                sheet.get_by_role("button", name="Note, receipt, repeat, income").click()
                audit(f"{scheme} add")
                shot(f"add-{scheme}")
                sheet.get_by_role("button", name="Cancel").click()
                page.goto(base + "#/stats/fixed")
                shot(f"subs-{scheme}")
                view.get_by_role("button", name="Netflix").click()
                audit(f"{scheme} one subscription")
                sheet.get_by_role("button", name="Edit").click()
                audit(f"{scheme} change a subscription")
                sheet.get_by_role("button", name="Cancel").click()
            page.goto(base + "#/")
            shot("home-dark")
            assert not problems, "\n".join(problems)
            assert not errors, errors
            browser.close()
        print("e2e OK")
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
