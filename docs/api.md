# API

The browser app uses this API, and so can scripts. The exact contract, with every field, is [`openapi.json`](openapi.json) (OpenAPI 3.1, generated from the code; a test fails if it is stale, and every answer in the test suite is checked against it). The running app serves it at `/api/openapi.json`, with a Swagger UI at **`/api/docs`** that works without internet and inside the HA panel.

| | |
|---|---|
| Base URL | `https://finance.<tailnet>.ts.net` with Tailscale, or the HA ingress prefix |
| Format | JSON in and out, except exports and receipts |
| Amounts | **Integers in minor units**: `3250` is 32,50 €. Currencies without cents (JPY) are whole units |
| Days, times | `YYYY-MM-DD`; moments in UTC, ISO 8601 |
| Versioning | `info.version` (now 1.0.0): minor for additive changes, major for breaking ones. Independent of the add-on version |

## Who is calling
Every request but `/healthz`, `/api/config`, `GET /api/categories` and `/api/fx` takes `?user=<name>`, one of `users` in `/api/config`. When the network proves who is calling (Tailscale login mapped in `logins`, or the HA session under ingress), that person is used and `user` is ignored; `/api/config` then returns them as `you`.

You only see spaces you are in. Anything else is a 404, the same as something that does not exist.

## Errors
| Status | When |
|---|---|
| 400 | Unknown person |
| 403 | Blocked by the network guard (home Wi-Fi), or a write from another site. Plain text |
| 404 | Does not exist, or is not yours |
| 409 | Not possible now: settle up before leaving, currency fixed once there are expenses, changed again since (undo) |
| 413, 415 | Receipt over 12 MB, or not a photo or PDF |
| 422 | Invalid value |

`detail` is a sentence that can be shown to the person, or for malformed input FastAPI's list of `{loc, msg, type}`.

## Expenses
`POST /api/groups/{gid}/expenses`:
```json
{
  "title": "Jantar", "day": "2026-12-24", "amount": 6000, "currency": "EUR", "category": "restaurants",
  "paid": [{"member_id": 1}],
  "split": {"mode": "percent", "values": {"1": 60, "2": 40}},
  "key": "5f0c0b0e"
}
```
- `kind`: `expense`, `income` (received and shared; `paid` is who received it) or `transfer` (a payment: one payer, `split.members` with the one receiver).
- `paid`: one person without `amount` paid everything; with several, the amounts add up to the total.
- `key`: made up by the client. Sending the same one again returns the expense already saved.
- `repeat`: `{"unit": "week|month|year", "every": 1, "end_day": null}`, only when creating.
- Another currency: leave `rate` out for the reference rate of the day, or send `rate`, or send `base_amount` (what the bank charged, in the space's currency), which wins.

| `split.mode` | Uses |
|---|---|
| `equal` | `members`; empty means everybody active |
| `exact` | `values` in minor units; `members` without a value share the rest |
| `percent` | `values` adding up to 100 |
| `shares` | `values` as weights: 2, 1, 0.5 |
| `items` | `items`: `[{"name", "amount", "members"}]`; what they do not cover is spread in proportion |

The answer has `entries`: per person `paid` and `owed`, in the space's currency, both adding up to `base_amount`.

## Endpoints
| Method and path | Does |
|---|---|
| `GET /api/groups` | Your spaces with members, balances and payments to settle up |
| `POST /api/groups` | New trip or group: `name`, `emoji`, `currency`, `members` (besides you) |
| `GET`, `PATCH /api/groups/{gid}` | One space; rename, icon, `simplify`, `archived`, `default_split` |
| `POST /api/groups/{gid}/members`, `PATCH .../{mid}` | Add; rename, `pay_info`, `active: false` to leave |
| `POST /api/groups/{gid}/presets`, `DELETE .../{pid}` | Saved splits |
| `GET /api/recurring` | Your fixed costs over every space: per month and year, paid and still to come this month |
| `GET`, `POST /api/groups/{gid}/recurring` | Repeating expenses of a space; add one (an expense with `repeat`, `day` = next payment, `key` against repeats) |
| `PUT`, `PATCH`, `DELETE .../{rid}` | Change from the next payment on; stop or resume; remove (`payments=true` also deletes what it added) |
| `GET /api/groups/{gid}/events`, `POST .../{eid}/undo` | History; undo the last change of an expense |
| `GET /api/groups/{gid}/stats?month=` | Spending of a space |
| `GET /api/groups/{gid}/export.csv?style=pt`, `export.pdf` | Spreadsheet (`pt` or `en` numbers), statement |
| `POST /api/groups/{gid}/expenses` | Add |
| `GET /api/expenses` | One space (`group`) or all, with `text`, `category`, `kind`, `since`, `until`, `deleted`, `limit` (max 1000), `offset`. `total` counts every match |
| `GET`, `PUT`, `DELETE /api/expenses/{eid}` | Read, replace (`future=true` also changes the next repetitions), delete |
| `POST /api/expenses/{eid}/restore` | Bring back |
| `POST /api/expenses/{eid}/receipts` | Attach: the body is the file itself |
| `GET`, `DELETE /api/receipts/{rid}` | The file; remove it |
| `GET /api/titles` | Titles used, with their category |
| `GET`, `POST /api/categories`, `PATCH .../{cid}` | Categories, shared by everybody |
| `GET /api/fx?day=&base=&quote=` | Reference rate of a day |
| `GET /api/spending?month=&scope=mine` | What a person spent (`mine`), or the couple (`shared`) |
| `GET /api/export.json` | Everything you can see |
| `GET /api/config`, `GET /healthz` | People, who is calling, version; health |

## Examples
```bash
B=https://finance.<tailnet>.ts.net
curl -s "$B/api/groups?user=Alex" | jq '.[] | {id, name, plan}'
curl -s "$B/api/spending?user=Alex&month=2026-12" | jq '.total / 100'
curl -s -X POST "$B/api/groups/1/expenses?user=Alex" -H 'Content-Type: application/json' \
  -d '{"title":"Continente","day":"2026-12-24","amount":4210,"category":"groceries","paid":[{"member_id":1}]}'
curl -s -X POST "$B/api/expenses/1/receipts?user=Alex" --data-binary @receipt.jpg
```
