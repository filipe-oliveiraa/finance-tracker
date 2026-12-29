# Agent playbook: finance-tracker

Expenses web app for two people, shipped as a Home Assistant add-on on a Raspberry Pi 5. Read `docs/architecture.md` and `docs/decisions.md` before changing anything; `docs/features.md` is the user-facing truth. Sister project with the same stack and rules: `gym-tracker`.

## 1. Assume this
- **Owner**: technical. Chat in European Portuguese, direct and honest. No em dashes anywhere (docs, UI, commits).
- **Users**: two people on iPhones, often one hand, at a till or a restaurant table. **Simplicity and usability come first**: a feature that makes adding an expense slower does not go in. UI text in English, sentence case, plain verbs.
- **Data is real and private**: the SQLite file on the Pi holds their finances. There is no staging copy.
- **This repo is public.** Never commit people's names, where they live, train or shop, health details, home or Tailscale addresses, device names, access rules of the house, data (`*.db`, CSV, PDF, JSON exports, receipts), screenshots with real data, emails (`logins`), tokens or the tailnet name. In docs, tests and examples the people are Alex and Sam, and a decision says why, not who asked. Private context belongs in the owner's private Home Assistant repo.
- **You probably run in a Claude cloud session**: you can push to this repo and read Actions runs and logs through the GitHub API. You cannot install or update the add-on, change package visibility or read secrets.
- The Home Assistant side (ports, Tailscale, backups) lives in the owner's private `ha-config` repo, `docs/architecture.md`, "Finance Tracker". Update it when install, port or data location changes.

## 2. Procedure: change something
1. Read the relevant doc and code. Ask the owner only if intent is unclear; otherwise act.
2. Edit. Code map: `docs/architecture.md` "Pieces" and "Code layout rules". Keep the frontend vanilla (no framework, CDN or build step) and URLs relative (ingress serves the app under a sub-path).
3. **Money rule change**: change `finance/app/money.py` and `finance/app/static/split.js` together. `tests/test_split_parity.py` compares them on thousands of random splits.
4. API change: test in `tests/test_api.py`; give new endpoints a tag, a summary and `**returns(Model, ...)` from `schemas.py` (the test client checks every answer against it); run `python tools/gen_openapi.py` and commit `docs/openapi.json`; bump `API_VERSION` in `core.py` (minor additive, major breaking); update `docs/api.md`.
5. Schema change: append a `(version, sql)` to `MIGRATIONS` in `finance/app/db.py`. Additive only (new tables, columns with defaults, indexes). Never rewrite or drop data. Test it with a DB created by the previous version.
6. Run all checks:
   ```
   ruff check finance tests tools && for f in finance/app/static/*.js; do node --check $f; done && pytest -q && python tests/e2e.py
   ```
   (In the cloud session add `--chrome /usr/bin/google-chrome` to e2e if Playwright's browser is missing.)
7. Look at the result: `tests/e2e.py --shots DIR` takes 390x844 screenshots. Check them, light and dark. Do not ship blind.
8. Update docs in the same commit: `guide.js` ("How to use" in the app) when a main flow or a button name changes; `features.md` for anything a user notices, `decisions.md` for a choice made or reversed, `backlog.md` (add ideas, remove done ones), `architecture.md` for structure, data or CI, `runbook.md` for anything to do by hand.
9. Commit with Conventional Commits, because CI derives the version from them: `feat:` (minor), `fix:`/`perf:` (patch), `feat!:` or `BREAKING CHANGE:` in the body (major; minor while 0.x). `docs:`, `test:`, `ci:`, `chore:`, `refactor:`, `style:` do not release. Write the subject for the changelog reader (HA shows it). Never edit `version` in `finance/config.yaml` or `finance/CHANGELOG.md` by hand.
10. Push to `main` (small, safe) or a branch + PR (risky: schema, money rules, access). Watch CI until green: `test`, `e2e`, `container`, `release`. Pull before your next change: the release bot commits to `main`. Red means read the log, fix, push again.
11. Tell the owner what changed, the new version, that HA will show "Update", and what to try on the phone.

## 3. Rules
- **Cents are integers** in minor units, everywhere. Never floats for amounts. Rates are the only decimals.
- **Every expense adds up**: `entries.paid` and `entries.owed` each sum to `base_amount`, so balances sum to zero. Tests check it; do not write entries anywhere but `ledger.py`.
- **Access**: every endpoint that touches a space goes through `space(gid, user)` (404 for outsiders) and takes `user` from `Depends(viewer)`. A proven identity (Tailscale, HA ingress) always beats the `user` parameter. Test new endpoints in `test_only_members_see_a_space`.
- **Never trust forwarded headers**: uvicorn runs with `--no-proxy-headers`; identity headers count only from 127.0.0.1 and 172.30.32.2. Do not change this without reading "Security" in `docs/architecture.md`.
- The add sheet stays: amount, what for, Save. Everything else has a sensible default and is one tap away. No confirmation dialogs: save and offer Undo.
- Deleting is soft and every change writes one event with what undo needs. Keep new writes that way.
- Creating an expense must be safe to repeat (the outbox re-sends): keep `key` unique.
- Bulk writes (a future import): dry run by default, snapshot first, marked with a batch, undoable.
- The add sheet fits above the iPhone keyboard and the glass bar iOS 26 floats over the page (`--kb`, `--glass`), and nothing moves while typing: `tests/e2e.py` checks it with sizes measured on a real iPhone. New fields go behind "Note, receipt, repeat, income". In a sheet with fields, the main button goes in the header (`sheetHead(title, button)`), never at the bottom.
- Touch targets at least 44 px, `inputmode="decimal"` for amounts, "," and "." both accepted. Colours only from the tokens in `style.css`; green and red only for "you get" and "you owe". The e2e accessibility floor fails otherwise.
- No new outbound calls, accounts or cloud services without asking. Today the only one is exchange rates.
- Tests never touch the network (`fx.fetch` is replaced in the `client` fixture).

## 4. Gotchas
- The page scrolls in `#page`, not in the document: use `scroller` (`core.js`) instead of `window.scrollTo` and `window.scrollY`, and put fixed bars outside `#page` (iOS 26 bug, see decisions).
- `location.hash` set to the current hash does not fire `hashchange`: call `route()`. Routes are queued so an older page never lands over a newer one.
- Frontend files share one global scope and load in order: `split.js`, `core.js`, `spaces.js`, `expense.js`, `stats.js`, `subs.js`, `guide.js`, `app.js`. A new file also goes in `index.html` and in the `sw.js` install list.
- HTTPS only exists when the add-on has its own Tailscale node (`run.sh`). The service worker (offline opening) needs it; under HA ingress there is only the outbox.
- `lan_access` is off by default. In Docker outside HA (CI, a laptop) the caller is Docker's gateway, so requests get 403 unless `lan_access` is true.
- 172.30.32.1 (Docker's gateway) is not trusted: IPv6 devices on the home network appear as it.
- GHCR packages are created private on first push: make it public once.
- Supervisor caches images by version: a changed image under the same version does nothing. Releases always bump.
- `docs/openapi.json` depends on the exact FastAPI/Pydantic versions pinned in `finance/requirements.txt`.
- Swagger UI is vendored (`static/vendor/swagger-ui/`, version in `VERSION`). Bump its `?v=` in `main.py` when updating it.
- The PDF uses built-in fonts: Western European letters only, no emoji (they are dropped).
- Frankfurter publishes nothing on weekends and holidays: `rate_day` is the last working day.
