# Architecture

## Context and goals
One place for shared, couple and personal expenses, without a commercial app that charges for the useful half or holds the data. Constraints: it runs on a Raspberry Pi 5 with Home Assistant OS, nothing is reachable from the internet (remote access is Tailscale), and nobody should have to maintain it. Same stack as `gym-tracker`, on purpose: one way of doing things.

Goals, in order: adding an expense is quick and simple, sums are always right, private things stay private, zero maintenance.

```
iPhone (home-screen web app)                Home Assistant OS on the Pi 5
  Safari, Tailscale on ──https:443──▶ tailscale serve ─┐  Add-on "Finance Tracker" (container from ghcr.io)
  HA app / browser     ──ingress───▶ 172.30.32.2 ──────┴▶   uvicorn + FastAPI ─ SQLite /data/finance.db (WAL)
                                                             ├ /data/receipts
                                                             └ static/ (vanilla JS web app)
GitHub: filipe-oliveiraa/finance-tracker ── CI ──▶ ghcr.io/filipe-oliveiraa/finance-tracker-aarch64:<version>
```

## Pieces
| Path | What |
|---|---|
| `repository.yaml` | Makes the repo an HA add-on repository |
| `finance/config.yaml` | Add-on definition: version, image, ingress, port 8098, options, backup hooks |
| `finance/Dockerfile`, `finance/run.sh` | `python:3.12-alpine` with tailscale; entrypoint: optional Tailscale node + HTTPS, then uvicorn |
| `finance/app/money.py` | Arithmetic only, no imports from the app: allocate cents, split rules, fewest payments |
| `finance/app/db.py` | Connection, schema, seed categories, versioned migrations (`PRAGMA user_version`) |
| `finance/app/core.py` | Queries and transactions (`q`, `q1`, `ex`, `tx`), options, who is calling (`identity`, `viewer`), access to a space (`space`), history (`record`), `API_VERSION` |
| `finance/app/fx.py` | Exchange rates: Frankfurter, cached for good |
| `finance/app/ledger.py` | Expenses: check, compute, save, delete, balances, settle plans, repeating |
| `finance/app/schemas.py` | What the API answers, for the OpenAPI contract |
| `finance/app/groups.py` | Router: spaces, people, saved splits, history and undo |
| `finance/app/expenses.py` | Router: expenses, search, titles, rates, categories, receipts |
| `finance/app/repeating.py` | Router: subscriptions, rent and bills, what they cost a person a month |
| `finance/app/stats.py` | Router: spending of a space and of a person |
| `finance/app/export.py` | Router: CSV, PDF, JSON |
| `finance/app/system.py` | Router: `/api/config`, `/healthz` |
| `finance/app/main.py` | Wires it: network guard, cache headers, pages with the version stamped in, Swagger UI, hourly task for repeating expenses |
| `finance/app/backup.py` | Consistent copy before every HA backup |
| `finance/app/static/` | The frontend, scripts loaded in order sharing one scope: `split.js` (same rules as `money.py`, for the preview), `core.js` (API client, money text, outbox, sheets), `spaces.js`, `expense.js`, `stats.js`, `subs.js` (subscriptions and bills), `guide.js` ("How to use"), `app.js` (router, start). `sw.js` is the service worker |
| `tools/` | `release.py` (versions from commits), `gen_openapi.py`, `icon/draw_icon.py` |
| `tests/` | `test_api.py`, `test_money.py`, `test_split_parity.py` (Python against JS), `test_release.py`, `e2e.py` with `ux_audit.js` |

## Data model
`groups` (a space; `kind` couple, personal or group) · `members` (`user` links to a person of the app, null for others) · `expenses` · `entries` (per expense and member: `paid`, `owed`) · `split_presets` · `recurring` · `receipts` (files in `/data/receipts`) · `fx_rates` · `events` (history; `before` holds what undo needs) · `categories` · `user_settings`.

- **Amounts are integers** in minor units. An expense has `amount` in the currency it was paid in and `base_amount` in the space's currency. `rate` is text, so it is never rounded by accident.
- **`entries` is the ledger.** In the space's currency, both columns add up to `base_amount`. Balance = paid - owed (reversed for income) + payments. It adds up to zero by construction, and tests check it on random data.
- `expenses.split` and `paid` keep what was typed, so editing shows the form as it was.
- A payment between two people is an expense of `kind` `transfer`; it never counts as spending.
- Deleting sets `deleted_at`. Nothing is erased, except a receipt that is removed.
- A person is their name in the add-on options, stored as text. Renaming one there would orphan their spaces.

**Extra cents.** `allocate` gives every member the floor and hands the leftover cents to the largest remainders; ties start at a member that depends on the amount, so it rotates. Members are always sorted by id, so the phone's preview and the server agree.

**Fewest payments.** Up to 12 people with a balance, an exact search (subsets that cancel out) gives the true minimum. Above that, largest debtor pays largest creditor.

## Security
The app holds finances and a home Wi-Fi can have guests, so the rules are tighter than in gym-tracker.

| Layer | Rule |
|---|---|
| Internet | Nothing reachable: no Funnel, no public port |
| Network | `guard` in `main.py` answers 403 unless the real peer address is loopback (tailscale serve, healthcheck), the Supervisor network 172.30.32.0/23 or a Tailscale address. `lan_access: true` turns this off |
| Docker gateway | 172.30.32.1 is **not** trusted: Docker's port proxy makes IPv6 devices of the home network look like it |
| Who is calling | `Tailscale-User-Login` believed only from 127.0.0.1 and mapped by the `logins` option; `X-Remote-User-*` only from the ingress proxy 172.30.32.2. A proven person always beats the `user` parameter |
| Forged headers | uvicorn runs with `--no-proxy-headers`, so `X-Forwarded-For` changes nothing |
| Spaces | `space()` returns the same 404 for "not yours" and "does not exist" |
| Writes from other sites | `Sec-Fetch-Site: cross-site` is refused |
| Receipts | Type taken from the first bytes, 12 MB, random names, `nosniff` |
| CSV | Cells that would run as formulas are escaped |

What is left, knowingly: without `logins`, a tailnet member is taken at their word on who they are; other add-ons on the Pi can reach the port; the database is not encrypted at rest (HA backups are, with the backup key).

## Runtime facts
- Data: `/data/finance.db` and `/data/receipts` inside the add-on, on the HA OS data partition.
- Times are stored in UTC. "Today" is the Pi's local day.
- One uvicorn worker, one SQLite connection behind a lock.
- Repeating expenses are added when somebody opens the app and by an hourly task, never twice.
- Stop: `run.sh` stops uvicorn, then tailscaled, and exits 0. CI checks it.

## Offline
- **Outbox** (`core.js`): a new expense that cannot reach the Pi stays in localStorage with a unique `key` and is sent later. The server saves a key once.
- **Service worker** (`sw.js`, HTTPS only): the app shell and the last answer of every GET. Network first with an 8 s limit, then the copy, marked `X-Offline`. Receipts and exports are never cached.

## Outbound internet
Only `api.frankfurter.dev` (central bank reference rates, no key), when an expense in another currency is added or converted. It sees a date and two currencies, never an amount.

## Backups
`backup_pre` runs `python -m app.backup`: WAL checkpoint, then `finance-snapshot.db` through the SQLite backup API. WAL files are excluded. Receipts are plain files in the same backup.

## CI/CD
`.github/workflows/ci.yaml`, on every push and PR:
1. `test`: ruff (pinned), `node --check`, pytest, HA add-on linter, warning for commit subjects that are not Conventional.
2. `e2e`: a phone-sized Chromium adds, splits, goes offline, edits, settles and exports, then the accessibility floor on every screen in light and dark. Screenshots uploaded.
3. `container`: builds the image and checks that it starts, blocks the home network by default even with forged headers, stops cleanly and survives a bad Tailscale key.
4. `release` (main only, after the others): `tools/release.py` picks the bump from the commits since the last tag, builds and pushes linux/arm64, commits `chore(release): vX.Y.Z [skip ci]` with version and changelog, tags, and creates the GitHub release. It also runs by hand with a forced bump.

## Code layout rules
- Imports only point down: `main` > routers > `schemas` > `ledger` > `fx` > `core` > `db`, `money`. Routers do not import each other. A test enforces it.
- A new area gets its own router, listed in `main.py`, in the layer test and in the table above.
- Answers are documented with `**returns(Model, 404, ...)`. The models do not filter at runtime; the test client checks every answer of the suite against them.
- Tests import the app from scratch each time (`fresh_app()`), because modules hold the connection.
