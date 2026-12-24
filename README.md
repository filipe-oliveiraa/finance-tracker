# Finance Tracker

Expenses for two people and their trips, self-hosted on the home Raspberry Pi as a Home Assistant add-on. Split a dinner with friends, keep the couple's spending together, keep your own to yourself, and see where the money goes. No cloud, no accounts, no ads, no limits.

![Home, adding an expense, balances, spending](docs/img/screens.png)

(Demo data.)

## What it does
- **Add in seconds.** Amount, what for, Save. The category is guessed, the last split is remembered.
- **Split any way.** Equally, by amount, percent, shares or item by item with tip and tax spread fairly. To the cent, always.
- **Settle up.** The fewest payments that bring everybody to zero.
- **Yours, both, or a trip.** A personal space each, one for the couple, one per trip or group.
- **See the spending.** By month, category and person. Your real spending counts only your share.
- **On the road.** Works without a connection, handles other currencies, or takes what the bank charged.
- **Nothing gets lost.** Every change is in the history, with undo.
- **Take it out.** CSV, PDF statement, JSON, and an API with Swagger UI at `/api/docs`.

Full list: [docs/features.md](docs/features.md).

## Quick start
**On the phone** (add-on already installed): turn Tailscale on, open `https://finance.<tailnet>.ts.net` in Safari, Share > Add to Home Screen.

**Install the add-on** (once): [docs/runbook.md](docs/runbook.md#first-install-once).

**Run it locally** (5 minutes):
```bash
git clone https://github.com/filipe-oliveiraa/finance-tracker && cd finance-tracker
python -m venv .venv && . .venv/bin/activate
pip install -r finance/requirements.txt pytest httpx ruff==0.16.9 playwright
cd finance && DATA_DIR=/tmp/finance python -m uvicorn app.main:app --reload --port 8098
# open http://127.0.0.1:8098 and http://127.0.0.1:8098/api/docs
```

## Where to open it
| From | URL |
|---|---|
| Phone, anywhere (Tailscale on) | `https://finance.<tailnet>.ts.net` |
| Home Assistant sidebar or app | "Finance" panel (uses your HA login) |
| Home Wi-Fi without Tailscale | Blocked on purpose (guests share it). See [docs/decisions.md](docs/decisions.md) |
| API docs | `/api/docs` on any of the above |

## How it fits together
```
iPhone (home-screen web app) ──Tailscale, HTTPS──▶ Pi 5, Home Assistant OS
                                                    └─ add-on container: FastAPI + SQLite (/data) + static web app
GitHub (this repo) ── CI: tests, e2e, release ──▶ ghcr.io image ──▶ HA shows "Update"
```
Details: [docs/architecture.md](docs/architecture.md).

## Releases
Automatic, from [Conventional Commits](https://www.conventionalcommits.org): `feat:` gives a minor version, `fix:`/`perf:` a patch, `feat!:` or `BREAKING CHANGE` a major (minor while 0.x). `docs:`, `test:`, `ci:`, `chore:` do not release. After every check passes on `main`, CI builds the arm64 image, updates `finance/config.yaml` and the changelog, tags `vX.Y.Z` and creates a GitHub release. Home Assistant then shows "Update".

## Working on it
```bash
ruff check finance tests tools && for f in finance/app/static/*.js; do node --check $f; done && pytest -q && python tests/e2e.py
```
- Rules for changes (and for Claude): [CLAUDE.md](CLAUDE.md).
- API change: regenerate the contract with `python tools/gen_openapi.py`.
- Schema change: append a migration in `finance/app/db.py`, additive only.
- This repo is public. Never commit real expenses, databases, exports, receipts, emails or keys.

## Docs
| File | For |
|---|---|
| [docs/features.md](docs/features.md) | What the app does, from the user's side |
| [docs/architecture.md](docs/architecture.md) | How it is built: container, data, security, backups, CI/CD |
| [docs/api.md](docs/api.md) | How to use the API: people, amounts, splits, errors, endpoints, examples |
| [docs/openapi.json](docs/openapi.json) | Machine-readable API contract |
| [docs/runbook.md](docs/runbook.md) | Install, update, roll back, troubleshoot, restore |
| [docs/decisions.md](docs/decisions.md) | Why it is built this way |
| [docs/backlog.md](docs/backlog.md) | What is next |
| [finance/CHANGELOG.md](finance/CHANGELOG.md) | Release notes (generated, shown in HA) |
| [CLAUDE.md](CLAUDE.md) | Playbook for changing and releasing it |

The Home Assistant side (Tailscale, backups, the rest of the house) is in the `ha-config` repo.
