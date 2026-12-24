"""Money arithmetic. Plain functions, no database: every amount is an integer in minor units (cents).

`static/split.js` holds the same rules for the live preview; tests/test_split_parity.py checks both agree.
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# Currencies without cents; everything else has 2 decimals
ZERO_DECIMALS = {"JPY", "KRW", "CLP", "ISK", "VND", "XAF", "XOF", "PYG", "UGX"}


class SplitError(ValueError):
    """The split does not add up; the message is shown to the person."""


def decimals(currency):
    return 0 if currency in ZERO_DECIMALS else 2


def fmt(amount, currency="EUR", sep=","):
    """1234 -> "12,34" (for texts and exports)."""
    d = decimals(currency)
    sign, n = ("-" if amount < 0 else ""), abs(amount)
    return f"{sign}{n}" if d == 0 else f"{sign}{n // 100}{sep}{n % 100:02d}"


def allocate(total, weights):
    """Split `total` by integer weights so the parts always add up to it exactly (largest remainder).

    Left-over cents go to the largest remainders; ties start at a different person depending on the amount, so
    the same person does not always pay the extra cent.
    """
    if total < 0:
        return [-x for x in allocate(-total, weights)]
    s = sum(weights)
    if s <= 0 or any(w < 0 for w in weights):
        raise SplitError("Nobody to split between")
    n = len(weights)
    parts = [total * w // s for w in weights]
    left = total - sum(parts)
    order = sorted((i for i in range(n) if weights[i] > 0),
                   key=lambda i: (-(total * weights[i] % s), (i - total // n) % n))
    for i in order[:left]:
        parts[i] += 1
    return parts


def scaled(value, factor):
    """Typed number ("1,5", 33.33) as an integer times `factor`."""
    try:
        d = Decimal(str(value).replace(",", "."))
    except InvalidOperation:
        raise SplitError(f"Not a number: {value}") from None
    if not d.is_finite() or d < 0:
        raise SplitError(f"Not a valid number: {value}")
    return int((d * factor).to_integral_value(ROUND_HALF_UP))


def split_amounts(total, mode, members, values=None, items=None):
    """What each member owes of `total`: {member_id: minor units}, members that owe nothing left out.

    equal    between `members`
    shares   by weight (`values`, decimals allowed: 1, 2, 0.5)
    percent  `values` add up to 100
    exact    amounts typed in `values`; `members` without one share what is left equally
    items    `items` = [{"amount", "members"}]; what the items do not cover (tip, tax, delivery, or a discount when
             negative) is spread in proportion to what each person had
    """
    # Always in id order: the extra cent then goes to the same person here and in the preview
    values = {int(k): v for k, v in sorted((values or {}).items(), key=lambda t: int(t[0])) if v is not None and v != ""}
    members = sorted(members)
    if mode == "equal":
        ids = members
        parts = allocate(total, [1] * len(ids))
    elif mode == "shares":
        ids = [m for m in values if scaled(values[m], 1000) > 0]
        parts = allocate(total, [scaled(values[m], 1000) for m in ids])
    elif mode == "percent":
        ids = list(values)
        w = [scaled(values[m], 100) for m in ids]
        if sum(w) != 10000:
            raise SplitError(f"Percentages add up to {sum(w) / 100:g}, not 100")
        parts = allocate(total, w)
    elif mode == "exact":
        typed = {m: int(values[m]) for m in values}
        if any(v < 0 for v in typed.values()):
            raise SplitError("Amounts cannot be negative")
        blank = [m for m in members if m not in typed]
        left = total - sum(typed.values())
        if left < 0 or (left > 0 and not blank):
            raise SplitError("The amounts do not add up to the total")
        ids = [*typed, *blank]
        parts = [*typed.values(), *(allocate(left, [1] * len(blank)) if blank else [])]
    elif mode == "items":
        sub = {}
        for it in items or []:
            who = sorted(it.get("members") or members)
            for m, part in zip(who, allocate(int(it["amount"]), [1] * len(who)), strict=True):
                sub[m] = sub.get(m, 0) + part
        if not any(sub.values()):
            raise SplitError("Add at least one item")
        sub = dict(sorted(sub.items()))
        ids = list(sub)
        extra = allocate(total - sum(sub.values()), list(sub.values()))
        parts = [a + b for a, b in zip(sub.values(), extra, strict=True)]
    else:
        raise SplitError(f"Unknown split {mode!r}")
    return {m: p for m, p in zip(ids, parts, strict=True) if p}


def settle_plan(nets):
    """Fewest payments that bring every balance to zero: [(from, to, amount)].

    Up to 12 people with a balance the answer is the real minimum: people are cut into as many groups that cancel out
    as possible, and a group of n needs n - 1 payments. Above that, largest debtor pays largest creditor.
    """
    people = sorted((m for m in nets if nets[m]), key=lambda m: (nets[m], m))
    if not people:
        return []
    groups = [people]
    n = len(people)
    if n <= 12:
        size = 1 << n
        total = [0] * size
        best = [0] * size
        prev = [0] * size
        for mask in range(1, size):
            low = mask & -mask
            total[mask] = total[mask ^ low] + nets[people[low.bit_length() - 1]]
            b, frm, x = -1, 0, mask
            while x:
                bit = x & -x
                if best[mask ^ bit] > b:
                    b, frm = best[mask ^ bit], bit
                x ^= bit
            best[mask] = b + (total[mask] == 0)
            prev[mask] = frm
        groups, cur, mask = [], [], size - 1
        while mask:
            if total[mask] == 0 and cur:
                groups.append(cur)
                cur = []
            cur.append(people[prev[mask].bit_length() - 1])
            mask ^= prev[mask]
        groups.append(cur)
    out = []
    for g in groups:
        bal = {m: nets[m] for m in g}
        while True:
            debtor = min(bal, key=lambda m: (bal[m], m))
            creditor = max(bal, key=lambda m: (bal[m], -m))
            amount = min(-bal[debtor], bal[creditor])
            if amount <= 0:
                break
            out.append((debtor, creditor, amount))
            bal[debtor] += amount
            bal[creditor] -= amount
    return sorted(out, key=lambda t: -t[2])
