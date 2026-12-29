import importlib
import json
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from starlette.routing import Match

F, S = {"user": "Alex"}, {"user": "Sam"}
JPG = b"\xff\xd8\xff\xe0" + b"0" * 100


class ContractClient(TestClient):
    """Checks every API answer of the suite against what docs/openapi.json promises (app/schemas.py)."""

    def request(self, method, url, **kw):
        r = super().request(method, url, **kw)
        path = r.request.url.path
        scope = {"type": "http", "method": r.request.method, "path": path, "root_path": "", "headers": []}
        route = next((x for x in api_routes(self.app) if x.matches(scope)[0] == Match.FULL), None)
        if route and path.startswith("/api/") and r.status_code != 403:   # 403 is the network guard, before any route
            assert r.status_code in route.responses, f"{method} {path}: {r.status_code} is not documented"
            model = route.responses[r.status_code].get("model")
            if model:
                TypeAdapter(model).validate_json(r.content)
                seen.add((r.request.method, route.path, r.status_code))
        return r


seen = set()


def api_routes(app):
    from app import expenses, export, groups, repeating, stats, system
    from fastapi.routing import APIRoute
    return [r for m in (expenses, export, groups, repeating, stats, system) for r in m.router.routes if isinstance(r, APIRoute)]


def fresh_app():
    """Import the app from scratch, so module state (database connection) follows this test's env."""
    for name in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        del sys.modules[name]
    return importlib.import_module("app.main")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("FIN_USERS", "Alex,Sam")
    app = fresh_app().app
    from app import fx
    calls = []

    def fetch(url):  # never the network
        calls.append(url)
        if "XXX" in url:
            raise OSError("offline")
        return {"date": "2026-12-18", "base": "USD", "quote": "EUR", "rate": 0.9}
    monkeypatch.setattr(fx, "fetch", fetch)
    c = ContractClient(app)
    c.fx_calls = calls
    return c


def trip(c, *names, **extra):
    members = [{"name": n, "user": n if n == "Sam" else None} for n in names]
    g = c.post("/api/groups", params=F, json={"name": "Trip", "members": members, **extra}).json()
    return g, {m["name"]: m["id"] for m in g["members"]}


def add(c, g, payer, amount, who=F, ok=True, **extra):
    body = {"title": "Dinner", "day": "2026-12-20", "amount": amount, "paid": [{"member_id": payer}], **extra}
    r = c.post(f"/api/groups/{g['id']}/expenses", params=who, json=body)
    assert (r.status_code == 200) == ok, r.text
    return r.json()


def nets(c, g, who=F):
    return {m["name"]: m["net"] for m in c.get(f"/api/groups/{g['id']}", params=who).json()["members"]}


def test_pages(client):
    assert client.get("/healthz").json() == {"ok": True}
    html = client.get("/").text
    assert "static/app.js?v=" in html and "?v=1\"" not in html
    assert client.get("/manifest.webmanifest").status_code == 200
    assert "__VERSION__" not in client.get("/sw.js").text
    assert "immutable" in client.get("/static/app.js").headers["cache-control"]
    assert client.get("/api/config").json()["users"] == ["Alex", "Sam"]


def test_starts_with_a_shared_and_a_personal_space(client):
    mine = client.get("/api/groups", params=F).json()
    assert [(g["name"], g["kind"]) for g in mine] == [("Us", "couple"), ("Personal", "personal")]
    hers = client.get("/api/groups", params=S).json()
    assert mine[0]["id"] == hers[0]["id"] and mine[1]["id"] != hers[1]["id"]


def test_a_person_added_later_gets_a_personal_space(client, monkeypatch):
    client.get("/api/groups", params=F)
    monkeypatch.setenv("FIN_USERS", "Alex,Sam,Rita")
    again = ContractClient(fresh_app().app)
    assert [g["name"] for g in again.get("/api/groups", params={"user": "Rita"}).json()] == ["Personal"]
    assert len(again.get("/api/groups", params=F).json()) == 2
    assert again.get("/api/categories").json()[0]["id"] == "groceries"


def test_people_come_from_the_database_without_the_users_option(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("FIN_USERS", raising=False)
    monkeypatch.setenv("FIN_USERS", "Rui,Rita")
    ContractClient(fresh_app().app).get("/api/groups", params={"user": "Rui"})
    monkeypatch.delenv("FIN_USERS")
    c = ContractClient(fresh_app().app)
    assert c.get("/api/config").json()["users"] == ["Rui", "Rita"]
    assert [g["name"] for g in c.get("/api/groups", params={"user": "Rita"}).json()] == ["Us", "Personal"]


def test_a_new_install_starts_with_example_names(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("FIN_USERS", raising=False)
    assert ContractClient(fresh_app().app).get("/api/config").json()["users"] == ["Alex", "Sam"]


def test_only_members_see_a_space(client):
    g, m = trip(client, "Rui")
    e = add(client, g, m["Alex"], 1000)
    rid = client.post(f"/api/expenses/{e['id']}/receipts", params=F, content=JPG).json()["receipts"][0]["id"]
    for method, url in (("get", f"/api/groups/{g['id']}"), ("get", f"/api/expenses/{e['id']}"),
                        ("delete", f"/api/expenses/{e['id']}"),
                        ("get", f"/api/groups/{g['id']}/stats"), ("get", f"/api/groups/{g['id']}/events"),
                        ("get", f"/api/groups/{g['id']}/export.csv"), ("get", f"/api/groups/{g['id']}/export.pdf"),
                        ("get", f"/api/receipts/{rid}"), ("get", f"/api/expenses?group={g['id']}")):
        assert getattr(client, method)(url, params={**S, **({"group": g["id"]} if "?" in url else {})}).status_code == 404, url
    assert client.get("/api/expenses", params=S).json()["total"] == 0
    assert "Trip" not in client.get("/api/export.json", params=S).text
    assert client.get("/api/titles", params=S).json() == []
    assert client.get("/api/groups", params={"user": "Mallory"}).status_code == 400
    assert client.get("/api/groups").status_code == 422


def test_proven_identity_wins(client, monkeypatch):
    """Tailscale's proxy (localhost) and HA ingress say who is calling; the same headers from elsewhere are ignored."""
    from app import core
    monkeypatch.setenv("FIN_LOGINS", "Alex=f@example.com,Sam=s@example.com")

    def who(peer, headers, claim="Alex"):
        from starlette.requests import Request
        raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
        return core.viewer(Request({"type": "http", "client": (peer, 1), "headers": raw}), claim)
    assert who("127.0.0.1", {"Tailscale-User-Login": "S@example.com"}) == "Sam"
    assert who("172.30.32.2", {"X-Remote-User-Name": "sam"}) == "Sam"
    assert who("100.64.1.1", {"Tailscale-User-Login": "s@example.com"}) == "Alex"   # forged: ignored
    assert who("172.30.33.5", {"X-Remote-User-Name": "sam"}) == "Alex"
    assert who("127.0.0.1", {"Tailscale-User-Login": "x@example.com"}) == "Alex"


def test_home_network_is_blocked_by_default(client, monkeypatch):
    app = client.app
    assert TestClient(app, client=("192.168.1.50", 1)).get("/healthz").status_code == 403
    forged = {"X-Forwarded-For": "127.0.0.1", "Tailscale-User-Login": "f@example.com"}
    assert TestClient(app, client=("192.168.1.50", 1)).get("/api/config", headers=forged).status_code == 403
    assert TestClient(app, client=("172.30.32.1", 1)).get("/healthz").status_code == 403   # IPv6 callers hide behind it
    for ok in ("127.0.0.1", "172.30.32.2", "100.100.1.2"):
        assert TestClient(app, client=(ok, 1)).get("/healthz").status_code == 200
    monkeypatch.setenv("FIN_LAN_ACCESS", "true")
    assert TestClient(app, client=("192.168.1.50", 1)).get("/healthz").status_code == 200
    r = client.post("/api/groups", params=F, json={"name": "x"}, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


def test_balances_and_settling(client):
    g, m = trip(client, "Sam", "Rui")
    e = add(client, g, m["Alex"], 10000)
    assert sorted(x["owed"] for x in e["entries"]) == [3333, 3333, 3334]
    add(client, g, m["Rui"], 3000, split={"mode": "equal", "members": [m["Sam"], m["Rui"]]})
    n = nets(client, g)
    assert sum(n.values()) == 0 and n["Alex"] in (6666, 6667)
    full = client.get(f"/api/groups/{g['id']}", params=F).json()
    for p in full["plan"]:
        add(client, g, p["from"], p["amount"], kind="transfer", title="Payment", split={"mode": "equal", "members": [p["to"]]})
    assert set(nets(client, g).values()) == {0}
    full = client.get(f"/api/groups/{g['id']}", params=S).json()
    assert full["plan"] == [] and full["me"] == m["Sam"]
    add(client, g, m["Rui"], 100, kind="transfer", split={"mode": "equal", "members": [m["Rui"]]}, ok=False)


def test_direct_plan_is_traceable(client):
    g, m = trip(client, "Rui", "Ana")
    a, b, c = m["Alex"], m["Rui"], m["Ana"]
    add(client, g, a, 1000, split={"mode": "equal", "members": [b]})     # Rui owes Alex
    add(client, g, b, 1000, split={"mode": "equal", "members": [c]})     # Ana owes Rui
    assert client.get(f"/api/groups/{g['id']}", params=F).json()["plan"] == [{"from": c, "to": a, "amount": 1000}]
    full = client.patch(f"/api/groups/{g['id']}", params=F, json={"simplify": False}).json()
    assert {(p["from"], p["to"], p["amount"]) for p in full["plan"]} == {(b, a, 1000), (c, b, 1000)}


def test_several_payers_and_shared_income(client):
    g, m = trip(client, "Sam")
    both = [{"member_id": m["Alex"], "amount": 3000}, {"member_id": m["Sam"], "amount": 2000}]
    add(client, g, m["Alex"], 5000, paid=both)
    assert nets(client, g) == {"Alex": 500, "Sam": -500}
    add(client, g, m["Alex"], 5001, paid=both, ok=False)
    # The deposit comes back to Alex's account: half of it is Sam's
    add(client, g, m["Alex"], 2000, kind="income", title="Deposit back")
    assert nets(client, g) == {"Alex": -500, "Sam": 500}
    s = client.get(f"/api/groups/{g['id']}/stats", params=F).json()
    assert s["total"] == 3000


def test_retry_with_the_same_key_saves_once(client):
    g, m = trip(client, "Sam")
    a = add(client, g, m["Alex"], 1000, key="k1")
    assert add(client, g, m["Alex"], 1000, key="k1")["id"] == a["id"]
    assert client.get("/api/expenses", params={**F, "group": g["id"]}).json()["total"] == 1
    other, om = trip(client, "Rui")
    add(client, other, om["Alex"], 1000, key="k1", ok=False)


def test_bad_input(client):
    g, m = trip(client, "Sam")
    _, om = trip(client, "Rui")
    add(client, g, om["Rui"], 1000, ok=False)                                             # not in this space
    add(client, g, m["Alex"], 1000, category="nope", ok=False)
    add(client, g, m["Alex"], 0, ok=False)
    add(client, g, m["Alex"], 1000, split={"mode": "percent", "values": {str(m["Alex"]): 90}}, ok=False)
    assert client.get("/api/expenses", params={**F, "group": g["id"]}).json()["total"] == 0


def test_foreign_currency(client):
    g, m = trip(client, "Sam")
    e = add(client, g, m["Alex"], 10001, currency="USD")
    assert e["base_amount"] == 9001 and e["rate"] == 0.9 and sum(x["owed"] for x in e["entries"]) == 9001
    add(client, g, m["Alex"], 500, currency="USD")
    assert len(client.fx_calls) == 1                                                      # cached per day
    e = add(client, g, m["Alex"], 10000, currency="USD", base_amount=9350)              # what the bank charged
    assert e["base_amount"] == 9350 and e["base_typed"] and e["rate"] == 0.935
    e = add(client, g, m["Alex"], 1000, currency="JPY", rate=0.006)                     # yen has no cents
    assert e["base_amount"] == 600
    r = client.post(f"/api/groups/{g['id']}/expenses", params=F, json={
        "title": "x", "day": "2026-12-20", "amount": 100, "currency": "XXX", "paid": [{"member_id": m["Alex"]}]})
    assert r.status_code == 422 and "Type the rate" in r.json()["detail"]
    assert client.get("/api/fx", params={"day": "2026-12-20", "base": "USD", "quote": "EUR"}).json()["rate_day"] == "2026-12-18"
    assert client.patch(f"/api/groups/{g['id']}", params=F, json={"currency": "USD"}).status_code == 409


def test_offline_uses_a_rate_from_a_nearby_day(client, monkeypatch):
    from app import fx
    fx.rate_for("2026-12-10", "USD", "EUR")

    def down(_url):
        raise OSError("offline")
    monkeypatch.setattr(fx, "fetch", down)
    assert fx.rate_for("2026-12-14", "USD", "EUR")[0] == "0.9"
    with pytest.raises(fx.NoRate):
        fx.rate_for("2026-11-01", "USD", "EUR")


def test_edit_history_and_undo(client):
    g, m = trip(client, "Sam")
    e = add(client, g, m["Alex"], 1000)
    body = {"title": "Lunch", "day": "2026-12-21", "amount": 2000, "paid": [{"member_id": m["Sam"]}]}
    assert client.put(f"/api/expenses/{e['id']}", params=S, json=body).json()["amount"] == 2000
    assert client.put(f"/api/expenses/{e['id']}", params=S, json=body).status_code == 200         # nothing changed: no event
    ev = client.get(f"/api/groups/{g['id']}/events", params=F).json()
    assert [x["action"] for x in ev] == ["update", "create", "space"]
    assert ev[0]["user"] == "Sam" and "10,00 € → 20,00 €" in ev[0]["detail"] and "Dinner" in ev[0]["detail"]
    assert ev[0]["can_undo"] and not ev[1]["can_undo"]
    url = f"/api/groups/{g['id']}/events"
    assert client.post(f"{url}/{ev[1]['id']}/undo", params=F).status_code == 409
    client.post(f"{url}/{ev[0]['id']}/undo", params=F)
    back = client.get(f"/api/expenses/{e['id']}", params=F).json()
    assert back["title"] == "Dinner" and back["amount"] == 1000 and nets(client, g) == {"Alex": 500, "Sam": -500}
    client.delete(f"/api/expenses/{e['id']}", params=S)
    assert set(nets(client, g).values()) == {0}
    assert client.get("/api/expenses", params={**F, "deleted": True}).json()["total"] == 1
    gone = client.get(url, params=F).json()[0]
    client.post(f"{url}/{gone['id']}/undo", params=F)
    assert nets(client, g) == {"Alex": 500, "Sam": -500}
    client.delete(f"/api/expenses/{e['id']}", params=F)
    assert client.post(f"/api/expenses/{e['id']}/restore", params=S).json()["deleted_at"] is None


def test_repeating(client):
    from app.ledger import next_after, occurrence, run_recurring
    jan31 = date(2026, 1, 31)
    assert [occurrence(jan31, "month", 1, k).isoformat() for k in (1, 2, 3)] == ["2026-02-28", "2026-03-31", "2026-04-30"]
    assert next_after(jan31, "month", 1, date(2026, 2, 28)) == date(2026, 3, 31)
    g, m = trip(client, "Sam")
    e = add(client, g, m["Alex"], 1000, day="2030-01-31", title="Rent", repeat={"unit": "month", "end_day": "2030-04-15"})
    assert run_recurring(date(2030, 1, 31)) == 0
    assert run_recurring(date(2030, 6, 1)) == 2 and run_recurring(date(2030, 6, 1)) == 0
    days = [x["day"] for x in client.get("/api/expenses", params={**F, "group": g["id"]}).json()["expenses"]]
    assert days == ["2030-03-31", "2030-02-28", "2030-01-31"]
    assert client.get(f"/api/groups/{g['id']}/recurring", params=F).json()[0]["active"] is False
    # Changing one and the next ones
    e = add(client, g, m["Alex"], 1000, day="2031-01-05", title="Gym", repeat={"unit": "week", "every": 2})
    new = {"title": "Gym", "day": "2031-01-05", "amount": 1500, "paid": [{"member_id": m["Sam"]}]}
    client.put(f"/api/expenses/{e['id']}", params={**F, "future": True}, json=new)
    assert run_recurring(date(2031, 1, 19)) == 1
    last = client.get("/api/expenses", params={**F, "group": g["id"]}).json()["expenses"][0]
    assert last["day"] == "2031-01-19" and last["amount"] == 1500 and last["recurring_id"] == e["recurring_id"]
    rid = e["recurring_id"]
    client.patch(f"/api/groups/{g['id']}/recurring/{rid}", params=F, json={"active": False})
    assert run_recurring(date(2031, 3, 1)) == 0


def on_day(monkeypatch, day):
    from app import ledger, repeating
    for m in (ledger, repeating):
        monkeypatch.setattr(m, "local_today", lambda: date.fromisoformat(day))


def sub(c, gid, title, amount, day, unit="month", every=1, who=F, status=200, rid=None, **extra):
    me = c.get(f"/api/groups/{gid}", params=who).json()["me"]
    body = {"title": title, "category": "subscriptions", "amount": amount, "day": day, "paid": [{"member_id": me}],
            "repeat": {"unit": unit, "every": every, "end_day": extra.pop("end_day", None)}, **extra}
    url = f"/api/groups/{gid}/recurring"
    r = c.put(f"{url}/{rid}", params=who, json=body) if rid else c.post(url, params=who, json=body)
    assert r.status_code == status, r.text
    return r.json().get("id")


def fixed(c, who=F):
    r = c.get("/api/recurring", params=who).json()
    return r, {i["template"]["title"]: i for i in r["items"]}


def test_fixed_costs(client, monkeypatch):
    on_day(monkeypatch, "2030-06-10")
    us, me = (g["id"] for g in client.get("/api/groups", params=F).json())
    sub(client, us, "Netflix", 1400, "2030-06-20", key="n1")
    assert sub(client, us, "Netflix", 1400, "2030-06-20", key="n1")          # sent twice, there once
    sub(client, me, "Insurance", 12000, "2030-09-01", unit="year")
    sub(client, me, "Gym", 3500, "2030-06-10")
    r, by = fixed(client)
    assert len(r["items"]) == 3
    assert (by["Netflix"]["share"], by["Insurance"]["yearly"], by["Gym"]["paid"]) == (700, 12000, 3500)
    assert (r["monthly"], r["yearly"]) == (700 + 1000 + 3500, 8400 + 12000 + 42000)
    assert (r["paid"], r["to_come"]) == (3500, 700)                          # the yearly one is not due this month
    # Nothing is an expense before its day: the balance did not move
    assert {m["net"] for m in client.get(f"/api/groups/{us}", params=F).json()["members"]} == {0}
    assert client.get("/api/spending", params={**F, "month": "2030-06"}).json()["total"] == 3500
    # Sam sees the shared one, with her own share, and nothing of Alex's personal space
    r, by_s = fixed(client, S)
    assert list(by_s) == ["Netflix"] and r["monthly"] == 700
    assert client.patch(f"/api/groups/{me}/recurring/{by['Gym']['id']}", params=S, json={"active": False}).status_code == 404
    assert client.delete(f"/api/groups/{me}/recurring/{by['Gym']['id']}", params=S).status_code == 404
    assert client.delete(f"/api/groups/{us}/recurring/{by['Gym']['id']}", params=F).status_code == 404
    on_day(monkeypatch, "2030-06-21")
    r, by = fixed(client)
    assert (r["paid"], r["to_come"], by["Netflix"]["next_day"], by["Netflix"]["times"]) == (4200, 0, "2030-07-20", 1)


def test_fixed_cost_changes_price_and_dates(client, monkeypatch):
    on_day(monkeypatch, "2030-01-31")
    me = client.get("/api/groups", params=F).json()[1]["id"]
    rid = sub(client, me, "Cloud", 299, "2030-01-31")
    on_day(monkeypatch, "2030-02-28")
    assert fixed(client)[1]["Cloud"]["next_day"] == "2030-03-31"
    sub(client, me, "Cloud", 399, "2030-03-31", rid=rid)
    i = fixed(client)[1]["Cloud"]
    assert (i["share"], i["was"], i["was_until"], i["spent"], i["start_day"]) == (399, 299, "2030-02-28", 598, "2030-01-31")
    on_day(monkeypatch, "2030-04-30")                                        # the 31st survives the edit and the short month
    i = fixed(client)[1]["Cloud"]
    assert (i["next_day"], i["spent"]) == ("2030-05-31", 598 + 2 * 399)
    sub(client, me, "Cloud", 399, "2030-04-01", rid=rid, status=422)         # not in the past
    sub(client, me, "Cloud", 399, "2030-06-05", rid=rid, end_day="2030-06-01", status=422)
    sub(client, me, "Cloud", 3990, "2030-06-05", unit="year", rid=rid)
    i = fixed(client)[1]["Cloud"]
    assert (i["next_day"], i["unit"], i["yearly"]) == ("2030-06-05", "year", 3990)
    assert client.get(f"/api/groups/{me}/events", params=F).json()[0]["detail"] == "repeats, 3,99 € → 39,90 €"
    # Changing an expense "and the next ones" keeps the old price too
    e = client.get("/api/expenses", params={**F, "group": me}).json()["expenses"][0]
    client.put(f"/api/expenses/{e['id']}", params={**F, "future": True},
               json={"title": "Cloud", "day": e["day"], "amount": 4500, "paid": [{"member_id": e["paid"][0]["member_id"]}]})
    assert fixed(client)[1]["Cloud"]["was"] == 3990


def test_stopping_and_resuming_skips_what_was_not_paid(client, monkeypatch):
    on_day(monkeypatch, "2030-01-05")
    me = client.get("/api/groups", params=F).json()[1]["id"]
    rid = sub(client, me, "Music", 1000, "2030-01-05")
    url = f"/api/groups/{me}/recurring/{rid}"
    client.patch(url, params=F, json={"active": False})
    assert client.patch(url, params=F, json={"active": True}).json()[0]["next_day"] == "2030-02-05"   # Undo changes nothing
    client.patch(url, params=F, json={"active": False})
    on_day(monkeypatch, "2030-05-20")
    r, by = fixed(client)
    assert (r["monthly"], by["Music"]["active"], by["Music"]["times"]) == (0, False, 1)
    client.patch(url, params=F, json={"active": True})
    assert (fixed(client)[1]["Music"]["next_day"], fixed(client)[1]["Music"]["times"]) == ("2030-06-05", 1)
    # Its last day: it counts until then, and resuming afterwards takes the end away
    sub(client, me, "Music", 1000, "2030-06-05", rid=rid, end_day="2030-06-30")
    on_day(monkeypatch, "2030-07-10")
    assert fixed(client)[1]["Music"]["active"] is False
    client.patch(url, params=F, json={"active": True})
    i = fixed(client)[1]["Music"]
    assert (i["active"], i["end_day"], i["next_day"]) == (True, None, "2030-08-05")
    # Removing keeps the expenses; Undo right after adding takes them too
    assert client.delete(url, params=F).status_code == 200 and fixed(client)[0]["items"] == []
    assert client.get("/api/expenses", params={**F, "group": me}).json()["total"] == 2
    rid = sub(client, me, "Oops", 500, "2030-05-10")                         # in the past: adds what was missed
    assert client.get("/api/expenses", params={**F, "group": me}).json()["total"] == 5
    client.delete(f"/api/groups/{me}/recurring/{rid}", params={**F, "payments": True})
    assert client.get("/api/expenses", params={**F, "group": me}).json()["total"] == 2


def test_fixed_costs_weekly_and_foreign(client, monkeypatch):
    on_day(monkeypatch, "2030-06-10")
    g, m = trip(client, "Sam", currency="USD")
    me = client.get("/api/groups", params=F).json()[0]["id"]
    sub(client, g["id"], "Cleaner", 2000, "2030-06-12", unit="week")
    r, by = fixed(client)
    assert (by["Cleaner"]["share"], len(by["Cleaner"]["due"]), r["to_come"]) == (900, 3, 2700)        # 1 USD = 0.9 EUR
    assert r["yearly"] == 900 * 52
    sub(client, me, "Lost", 1000, "2030-07-01", currency="XXX", status=422)
    assert client.post(f"/api/groups/{me}/recurring", params=F, json={"title": "No", "day": "2030-07-01", "amount": 100,
                       "paid": [{"member_id": 1}]}).status_code == 422
    client.patch(f"/api/groups/{g['id']}", params=F, json={"archived": True})
    assert fixed(client)[0]["items"] == []


def test_people(client):
    g, m = trip(client, "Sam", "Rui")
    add(client, g, m["Alex"], 900)
    url = f"/api/groups/{g['id']}/members"
    assert client.patch(f"{url}/{m['Rui']}", params=F, json={"active": False}).status_code == 409   # owes money
    add(client, g, m["Rui"], 300, kind="transfer", split={"mode": "equal", "members": [m["Alex"]]})
    assert client.patch(f"{url}/{m['Rui']}", params=F, json={"active": False}).status_code == 200
    e = add(client, g, m["Alex"], 1000)
    assert {x["member_id"] for x in e["entries"]} == {m["Alex"], m["Sam"]}
    assert client.post(url, params=F, json={"name": "sam"}).status_code == 409
    full = client.post(url, params=F, json={"name": "Zé"}).json()
    ze = full["members"][-1]["id"]
    full = client.patch(f"{url}/{ze}", params=F, json={"pay_info": "912 345 678"}).json()
    assert full["members"][-1]["pay_info"] == "912 345 678"
    assert len(client.patch(f"{url}/{ze}", params=F, json={"active": False}).json()["members"]) == 3     # never used: gone
    assert client.patch(f"{url}/{m['Alex']}", params=F, json={"active": False}).status_code == 409
    mine = client.get("/api/groups", params=F).json()
    personal = next(x for x in mine if x["kind"] == "personal")
    assert client.post(f"/api/groups/{personal['id']}/members", params=F, json={"name": "Rui"}).status_code == 409
    assert client.patch(f"/api/groups/{personal['id']}", params=F, json={"archived": True}).status_code == 409


def test_saved_and_default_splits(client):
    g, m = trip(client, "Sam")
    split = {"mode": "percent", "values": {str(m["Alex"]): 60, str(m["Sam"]): 40}}
    full = client.post(f"/api/groups/{g['id']}/presets", params=F, json={"name": "By income", "split": split}).json()
    assert full["presets"][0]["name"] == "By income"
    full = client.patch(f"/api/groups/{g['id']}", params=F, json={"default_split": split}).json()
    assert full["default_split"]["mode"] == "percent"
    full = client.patch(f"/api/groups/{g['id']}", params=F, json={"default_split": {"mode": "equal"}}).json()
    assert full["default_split"] is None
    bad = {"name": "x", "split": {"mode": "exact", "values": {str(m["Alex"]): 100}}}
    assert client.post(f"/api/groups/{g['id']}/presets", params=F, json=bad).status_code == 422
    assert client.delete(f"/api/groups/{g['id']}/presets/{full['presets'][0]['id']}", params=F).json()["presets"] == []


def test_search(client):
    g, m = trip(client, "Rui")
    add(client, g, m["Alex"], 1234, title="Café da Manhã", category="drinks")
    add(client, g, m["Rui"], 5000, title="Hotel", category="stay", day="2026-11-02")

    def found(**p):
        return [e["title"] for e in client.get("/api/expenses", params={**F, **p}).json()["expenses"]]
    assert found(text="cafe manha") == ["Café da Manhã"] and found(text="12,34") == found(text="12.34") == ["Café da Manhã"]
    assert found(text="rui") == ["Hotel"] and found(category="stay") == ["Hotel"]
    assert found(since="2026-12-01") == ["Café da Manhã"]
    assert client.get("/api/expenses", params={**F, "limit": 1}).json()["total"] == 2
    assert client.get("/api/titles", params=F).json()[0]["title"] in ("Hotel", "Café da Manhã")


def test_spending_is_my_share_everywhere(client):
    spaces = client.get("/api/groups", params=F).json()
    us, personal = spaces[0], spaces[1]
    ids = {x["name"]: x["id"] for x in us["members"]}
    today = date.today().isoformat()
    add(client, us, ids["Alex"], 10000, day=today, category="groceries")
    add(client, us, ids["Sam"], 10000, kind="transfer", day=today, split={"mode": "equal", "members": [ids["Alex"]]})
    add(client, personal, personal["me"], 3000, day=today, category="sport")
    add(client, personal, personal["me"], 200000, day=today, kind="income", category="salary")
    s = client.get("/api/spending", params=F).json()
    assert s["total"] == 8000 and s["income"] == 200000 and s["months"][-1]["amount"] == 8000
    assert [(c["id"], c["amount"]) for c in s["by_category"]] == [("groceries", 5000), ("sport", 3000)]
    assert client.get("/api/spending", params=S).json()["total"] == 5000
    assert client.get("/api/spending", params={**S, "scope": "shared"}).json()["total"] == 10000
    assert client.get("/api/spending", params={**F, "month": "2026-13"}).status_code == 422


def test_exports(client):
    g, m = trip(client, "Rui", name="Viagem à Índia 🐘")
    add(client, g, m["Alex"], 1001, title="=HYPERLINK(1)", note="çã")
    add(client, g, m["Alex"], 1000, currency="USD", title="Táxi 🚕")
    text = client.get(f"/api/groups/{g['id']}/export.csv", params=F).content.decode("utf-8-sig")
    rows = [line.split(";") for line in text.splitlines()]
    assert rows[1][1] == "'=HYPERLINK(1)" and rows[1][5] == "10,01" and rows[0][-1] == "Rui"
    col = sum(round(float(r[-1].replace(",", ".")) * 100) for r in rows[1:])
    assert col == nets(client, g)["Rui"]
    pdf = client.get(f"/api/groups/{g['id']}/export.pdf", params=F)
    assert pdf.content[:5] == b"%PDF-" and "filename=" in pdf.headers["content-disposition"]
    data = json.loads(client.get("/api/export.json", params=F).text)
    assert any(len(x["entries"]) == 2 for x in data["groups"])


def test_receipts(client, tmp_path):
    g, m = trip(client, "Rui")
    e = add(client, g, m["Alex"], 1000)
    url = f"/api/expenses/{e['id']}/receipts"
    r = client.post(url, params=F, content=JPG).json()["receipts"][0]
    got = client.get(f"/api/receipts/{r['id']}", params=F)
    assert got.content == JPG and got.headers["content-type"] == "image/jpeg"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert client.post(url, params=F, content=b"<html><script>").status_code == 415
    assert client.post(url, params=F, content=JPG + b"0" * (12 * 2**20)).status_code == 413
    assert client.delete(f"/api/receipts/{r['id']}", params=F).json()["receipts"] == []
    assert list((tmp_path / "receipts").iterdir()) == []


def test_categories(client):
    cs = client.post("/api/categories", params=F, json={"name": "Dog", "emoji": "🐕"}).json()
    cid = cs[-1]["id"]
    assert cs[-1]["name"] == "Dog"
    assert client.patch(f"/api/categories/{cid}", params=F, json={"hidden": True}).json()[-1]["hidden"] is True
    assert client.patch("/api/categories/other", params=F, json={"hidden": True}).status_code == 409


def test_backup_snapshot(client, tmp_path):
    import sqlite3

    from app import backup
    g, m = trip(client, "Rui")
    add(client, g, m["Alex"], 1000)
    assert backup.main() == 0
    assert sqlite3.connect(tmp_path / "finance-snapshot.db").execute("SELECT COUNT(*) FROM expenses").fetchone()[0] == 1


def test_openapi_schema_is_committed(client):
    """docs/openapi.json must match the code. Regenerate with: python tools/gen_openapi.py"""
    committed = json.loads((Path(__file__).parent.parent / "docs" / "openapi.json").read_text())
    assert client.get("/api/openapi.json").json() == committed, "Run python tools/gen_openapi.py and commit docs/openapi.json"


def test_module_dependencies_point_down():
    """main > routers > schemas > ledger > fx > core > db, money. Keeps the modules from turning into one tangle."""
    import ast
    layer = {"money": 0, "db": 0, "core": 1, "fx": 2, "ledger": 3, "schemas": 4, "main": 6}
    routers = {"groups", "expenses", "stats", "repeating", "export", "system"}
    for path in (Path(__file__).resolve().parent.parent / "finance" / "app").glob("*.py"):
        if path.stem in ("__init__", "backup"):
            continue
        level = layer.get(path.stem, 5 if path.stem in routers else None)
        assert level is not None, f"place {path.stem}.py in a layer here and in docs/architecture.md"
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                for t in [node.module] if node.module else [a.name for a in node.names]:
                    assert layer.get(t, 5) < level, f"{path.stem} imports {t}"


def test_history_names_payments(client):
    g, m = trip(client, "Sam")
    add(client, g, m["Sam"], 1000, kind="transfer", title="Payment", split={"mode": "equal", "members": [m["Alex"]]})
    assert client.get(f"/api/groups/{g['id']}/events", params=F).json()[0]["title"] == "the payment from Sam to Alex"


def test_every_endpoint_documents_its_answer(client):
    for path, methods in client.get("/api/openapi.json").json()["paths"].items():
        for method, op in methods.items():
            where = f"{method} {path}"
            assert op["tags"] and op["summary"] and op["summary"][0].isupper(), where
            for kind, body in op["responses"]["200"]["content"].items():
                assert body["schema"], f"{where}: no model for {kind}"
