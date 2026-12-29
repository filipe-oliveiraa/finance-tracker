# Runbook

What to do, step by step. "HA" means Home Assistant on the Pi.

## First install (once)
Needs: GitHub login, HA admin, Tailscale admin.
1. Wait for the first green `release` job in [Actions](https://github.com/filipe-oliveiraa/finance-tracker/actions). It pushes the image.
2. GitHub > your profile > Packages > `finance-tracker-aarch64` > Package settings > Change visibility > Public. The Pi pulls without credentials.
3. HA > Settings > Add-ons > Add-on store > ⋮ > Repositories > add `https://github.com/filipe-oliveiraa/finance-tracker` > Close.
4. Find "Finance Tracker" > Install. Turn on "Start on boot", "Watchdog" and "Show in sidebar". Do not start it yet.
5. Tailscale admin > Settings > Keys > Generate auth key: **one-off**, **pre-approved**. (DNS > HTTPS Certificates must be on; it already is if Gym Tracker has HTTPS.)
6. Add-on > Configuration:
   - `users`: one name per person. Pick them now: data is stored under the name.
   - `tailscale_authkey`: paste the key here, nowhere else.
   - `logins`: one line per person, `Alex=<Tailscale login email>`, `Sam=<Tailscale login email>`.
   - Save, then Start.
7. The Log tab shows `Uvicorn running on http://0.0.0.0:8098` and the Tailscale status. Clear `tailscale_authkey` and save: the login is kept in the add-on's data.
8. Tailscale admin > Machines > `finance` > Disable key expiry.
9. On each phone, with Tailscale on: open `https://finance.<tailnet>.ts.net` in Safari > Share > Add to Home Screen.

**Check it**: Me shows "You are signed in as ...". On the home Wi-Fi with Tailscale **off**, `http://<pi>:8098` says "Not available on the home network". Nobody sees another person's Personal space.

The name `finance.<tailnet>.ts.net` is public in Certificate Transparency logs, like every Tailscale HTTPS name. Only the name: nothing is reachable from outside the tailnet.

### Optional, tighter access
Tag the node and allow only household members on 443. Use a key with that tag in step 5; tagged nodes never expire.
```jsonc
"tagOwners": { "tag:finance": ["autogroup:admin"] },
"grants": [ { "src": ["autogroup:member"], "dst": ["tag:finance"], "ip": ["tcp:443"] } ]
```

## Update to a new version
HA > Settings > Add-ons > Finance Tracker > Update. If it does not appear: Add-on store > ⋮ > Check for updates. Data is kept; migrations run on start.

## Roll back a bad version
The Supervisor cannot install an older image directly.
1. In the app: Me > Download everything, so what was added since is not lost.
2. HA > Settings > System > Backups > the one from just before the update > Restore only "Finance Tracker". That brings back the previous version and its data.
3. Fix forward in the repo (`fix:`).

## Problems
| Symptom | Check |
|---|---|
| The app does not open | Tailscale on in the phone? Add-on running? Errors in its Log tab? |
| `https://finance...` does not load | Log: "Tailscale login failed" (new key, step 5) or "serve failed" (HTTPS Certificates off). The HA panel works meanwhile |
| "Not available on the home network" | That is the plain address. Use the HTTPS one with Tailscale on, or the HA panel |
| The app asks who you are | `logins` is empty or has another email: use the one in Tailscale admin > Users. Restart after changing |
| "expenses to send" stays | The phone does not reach the Pi. They are kept on the phone; do not clear Safari's data |
| An expense was refused | It stays in the space's page with the reason; open it, fix it, save |
| "No USD to EUR rate" | No internet on the Pi and no rate nearby: type the rate or what the bank charged |
| Install fails with "denied" | The GHCR package is still private (step 2) |
| Old screens after an update | Close the app and open it again |

## Restore the data
Restore the add-on from an HA backup. The same backup has `finance-snapshot.db`, a consistent copy taken right before it, in case `finance.db` is damaged. Putting it back needs access to the add-on's `/data`.

## Add a person
Add-on > Configuration > `users` > add the name (and their `logins` line) > Save > Restart. They get a Personal space. Add them to other spaces in the app. Do not rename somebody who has data: it is stored under the name.

## Force a release
Actions > CI > Run workflow > branch `main` > bump. Normally not needed.
