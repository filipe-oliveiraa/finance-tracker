"""Exchange rates: Frankfurter (central bank reference rates, no key), cached for good in `fx_rates`."""
import json
import urllib.request
from datetime import date, timedelta

from .core import ex, local_today, q, q1

URL = "https://api.frankfurter.dev/v2/rate/{base}/{quote}?date={day}"
NEARBY_DAYS = 10  # without internet, a rate this close is better than none


class NoRate(Exception):
    pass


def fetch(url):
    """GET JSON. Tests replace this: never hit the network in tests."""
    req = urllib.request.Request(url, headers={"User-Agent": "finance-tracker (home use)", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=6) as r:
        return json.load(r)


def rate_for(day: str, base: str, quote: str):
    """(rate as text, day the rate is from): 1 `base` = rate `quote`. Future days use today's rate."""
    if base == quote:
        return "1", day
    day = min(day, local_today().isoformat())
    hit = q1("SELECT rate, rate_day FROM fx_rates WHERE day = ? AND base = ? AND quote = ?", (day, base, quote))
    if hit:
        return hit["rate"], hit["rate_day"]
    try:
        d = fetch(URL.format(base=base, quote=quote, day=day))
        rate, rate_day = float(d["rate"]), str(d["date"])
        if not rate > 0:
            raise ValueError("bad rate")
    except Exception:  # noqa: BLE001  offline, unknown currency or a changed API all end the same way
        lo, hi = ((date.fromisoformat(day) + timedelta(days=s * NEARBY_DAYS)).isoformat() for s in (-1, 1))
        near = q("""SELECT rate, rate_day, day FROM fx_rates WHERE base = ? AND quote = ? AND day BETWEEN ? AND ?""",
                 (base, quote, lo, hi))
        if not near:
            raise NoRate(f"No {base} to {quote} rate for {day}. Type the rate or the amount charged.") from None
        best = min(near, key=lambda r: abs((date.fromisoformat(r["day"]) - date.fromisoformat(day)).days))
        return best["rate"], best["rate_day"]
    text = format(rate, ".10g")
    if day < local_today().isoformat():  # today's rate can still change
        ex("INSERT OR REPLACE INTO fx_rates(day, base, quote, rate, rate_day) VALUES (?,?,?,?,?)",
           (day, base, quote, text, rate_day))
    return text, rate_day
