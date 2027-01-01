# Decisions

Newest first within each section. Add a line when a choice is made or reversed, with the reason.

## Product
- **Dragging a sheet puts the keyboard away** (2026-12-29), as in iPhone apps: options below the keyboard come into view without typing first. A drag with nothing to scroll is stopped, because iOS then moves the page behind the sheet and reports offsets below zero, which shrank the sheet to a strip. Offsets below zero are ignored too, and the size is checked again while somebody types.
- **Subscriptions and bills has a card on Home too** (2026-12-29): behind Spending alone it was hard to find. Not a tab: it is opened a few times a month, and the four tabs are used daily.
- **Subscriptions are typed, not read from the bank** (2026-12-29). They are few, change little and take a minute each. Reading them from the bank needs a licensed company in between that sees every transaction. Budget apps that do it (Monarch, Rocket Money) inspired the page: still to come, paid, and a price that changed.
- **Yearly costs count one twelfth in the monthly figure, and in full in Spending** (2026-12-29). The first answers "what does my life cost a month", the second matches the bank statement.
- **Rent and bills sit with the subscriptions** (2026-12-29): the useful number is what is already spoken for. No calendar and no catalogue of logos: with a dozen lines, a list by date reads better on a phone.
- **A subscription is not an expense until its day comes** (2026-12-29), so balances never include the future. An expense marked as repeating is still saved right away.
- **Resuming skips what was missed** (2026-12-29, reverses adding it). A paused subscription was not paid meanwhile.
- **The main button of a sheet is in its header** (2026-12-26, reverses the Save strip of 0.3.0 the same day). iOS 26 floats a glass bar (arrows and tick) over the page above the keyboard, and `visualViewport` does not count it: it covered Save on a real iPhone. The header is the one place no keyboard reaches, and Save is always in the same spot. Measured on it: 793 px of page, 291 of keyboard, 68 of glass bar (`--glass`).
- **Calmer sizes, whole form above the keyboard** (2026-12-26): things were too big. Main figures 32 px instead of 48, the typed amount 30 instead of 40, text 16 (the iOS minimum without zoom). The add sheet must fit above an open keyboard. Buttons look smaller but keep 44 px for the finger (a transparent border, `background-clip: padding-box`). Category, date and "What for" lost their labels: the content says what they are, and screen readers still get a name.
- **Simplicity decides** (2026-12-24). Adding is amount, what for, Save. Options sit behind one tap. No dialogs: Undo instead.
- **One app for shared, couple and personal** (2026-12-24). "What did I really spend" needs all three: only your share of a dinner is your spending.
- **What other apps charge for is simply here** (2026-12-24): exports, statistics, saved splits, currencies, receipts, item splits, search, no daily limit.
- **Type what the bank charged.** Reference rates never match a card statement; the typed amount wins over any rate.
- **People without the app are only names.** No invitations or accounts. They get a text summary or a PDF.
- **Fewest payments by default**, "Who owes whom" as a setting of the space, not on the balances page: it is chosen once.
- **Personal income is not negative spending.** A salary shows apart; a shared refund does lower the spending.
- **UI in English**, like gym-tracker. Titles are whatever people type, and the category guess knows Portuguese words.

## Money
- **Integers in minor units, entries that add up to the total** (2026-12-24). Balances are zero-sum by construction instead of by care.
- **The extra cent rotates.** Always giving it to the first person is unfair over a year.
- **The rules exist twice**, `money.py` and `split.js`, so the preview works offline and is instant. A test compares them on random splits. Alternative: ask the server while typing; slower, and dead on a plane.
- **True minimum of payments up to 12 people.** The usual greedy method sometimes gives one payment too many.

## Technology
- **Same stack as gym-tracker** (2026-12-24): FastAPI, SQLite, vanilla JS, HA add-on, releases from commits. One thing to know, and backups and updates come free.
- **Own app instead of an existing one**: Actual Budget (already on the Pi) does budgets, not splits and debts; Spliit and similar do splits, not personal spending, and add another stack to keep.
- **Service worker**, unlike gym-tracker: abroad there is often no connection at all, and here HTTPS is part of the normal install.
- **Response models only document and test** (`schemas.py`). Enforcing them at runtime could turn a harmless extra field into an error on the phone.
- **Frankfurter for rates**: central bank data, free, no key.

- **Only the content scrolls, never the page** (2026-12-29). iOS 26 can come back from another app with fixed elements glued to the document (WebKit bug 297779), so the tabs scrolled away with the page. The document no longer scrolls at all: `#page` does, in `style.css`. The bars have nothing to move with, whatever iOS does. A script that nudges the scroll on return was the smaller change, but it repairs the bug after it shows. The e2e test glues the bars to the document on purpose and checks that they stay at the bottom. The page is still as tall as the screen on the Home Screen: when it is shorter, iOS 26 makes the whole app one status bar too short and leaves a strip at the bottom (WebKit 301108).

## Security
- **The home Wi-Fi is blocked by default** (2026-12-24). Guests may use it. Access is Tailscale or the HA login.
- **Identity from the network, no passwords.** Tailscale and HA already know who is calling. Their headers count only from their own proxies.
- **Docker's gateway is not trusted** (2026-12-24): IPv6 devices on the LAN reach the port through it and would pass for the Supervisor network. Cost: the plain `http://<pi>:8098` may not work over the HA Tailscale add-on either; the HTTPS address is the way in.
- **Public repo, private data**: code and docs only. No names, emails, addresses, tailnet name, exports or screenshots with real data. The repo is public, so the add-on options start empty instead of listing the people of one home. Without the option `users` the app uses the people already in its database, so an update never hides somebody's data; a new install shows Alex and Sam until names are set.
