# Finance Tracker

Expenses for the people in this home: split trips and dinners, track the couple's spending and your own. Everything is stored in this add-on and included in Home Assistant backups.

## Use on a phone
Open `https://finance.<tailnet>.ts.net` with Tailscale on (see `tailscale_authkey`), then Share > Add to Home Screen. Or use the "Finance" panel in Home Assistant.

## Options
- `users`: the people using the app. With exactly two, the first start creates a shared space, "Us". Do not rename somebody after they have data.
- `logins`: who is who on Tailscale, one `Name=email` per line. With it the app knows who is calling and nobody can open another person's personal space over Tailscale. Without it the app asks once and takes your word for it.
- `tailscale_authkey`: a one-off key, to give the add-on its own HTTPS address. Clear it after the first start: the login is kept.
- `tailscale_hostname`: the name in that address (default `finance`).
- `lan_access`: off by default. On, any device on the home network can open port 8098, guests included.

## Backups
Before each backup the add-on writes a consistent copy of the database (`finance-snapshot.db`) next to the live one. Receipts are in the backup too.

Full instructions: https://github.com/filipe-oliveiraa/finance-tracker/blob/main/docs/runbook.md
