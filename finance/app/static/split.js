"use strict";
// Same rules as finance/app/money.py, for the live preview while typing. The server has the last word when saving.
// tests/test_split_parity.py runs both with the same random cases. Amounts are integers in minor units (cents).

const ZERO_DECIMALS = new Set(["JPY", "KRW", "CLP", "ISK", "VND", "XAF", "XOF", "PYG", "UGX"]);
const decimalsOf = (cur) => (ZERO_DECIMALS.has(cur) ? 0 : 2);

function allocate(total, weights) {
  if (total < 0) return allocate(-total, weights).map((x) => -x);
  const s = weights.reduce((a, b) => a + b, 0);
  if (s <= 0 || weights.some((w) => w < 0)) throw new Error("Nobody to split between");
  const T = BigInt(total), W = weights.map(BigInt), S = BigInt(s), n = weights.length;
  const parts = W.map((w) => Number((T * w) / S));
  const left = total - parts.reduce((a, b) => a + b, 0);
  const turn = Math.floor(total / n), mod = (a) => (((a - turn) % n) + n) % n;
  const order = weights.map((_, i) => i).filter((i) => weights[i] > 0)
    .sort((a, b) => { const ra = (T * W[a]) % S, rb = (T * W[b]) % S; return ra === rb ? mod(a) - mod(b) : ra > rb ? -1 : 1; });
  order.slice(0, left).forEach((i) => { parts[i] += 1; });
  return parts;
}

// values: {id: number}; items: [{amount, members}]. Returns {id: minor units}; throws Error with a message to show.
function splitAmounts(total, { mode, members = [], values = {}, items = [] }) {
  const has = (v) => v !== null && v !== undefined && v !== "";
  const vals = Object.fromEntries(Object.entries(values).filter(([, v]) => has(v)).map(([k, v]) => [k, Number(v)]));
  // Always in id order: the extra cent then goes to the same person here and on the server
  const byId = (a) => [...a].sort((x, y) => x - y);
  const keys = byId(Object.keys(vals).map(Number));
  members = byId(members);
  const sum = (a) => a.reduce((x, y) => x + y, 0);
  let ids, parts;
  if (mode === "equal") { ids = members; parts = allocate(total, ids.map(() => 1)); }
  else if (mode === "shares") {
    ids = keys.filter((k) => Math.round(vals[k] * 1000) > 0);
    parts = allocate(total, ids.map((k) => Math.round(vals[k] * 1000)));
  } else if (mode === "percent") {
    ids = keys;
    const w = ids.map((k) => Math.round(vals[k] * 100));
    if (sum(w) !== 10000) throw new Error(`Percentages add up to ${sum(w) / 100}, not 100`);
    parts = allocate(total, w);
  } else if (mode === "exact") {
    const blank = members.filter((m) => !(m in vals));
    const left = total - sum(Object.values(vals));
    if (left < 0 || (left > 0 && !blank.length)) throw new Error("The amounts do not add up to the total");
    ids = [...keys, ...blank];
    parts = [...keys.map((k) => vals[k]), ...(blank.length ? allocate(left, blank.map(() => 1)) : [])];
  } else {
    const sub = new Map();
    items.forEach((it) => {
      const who = it.members && it.members.length ? byId(it.members) : members;
      allocate(it.amount, who.map(() => 1)).forEach((p, i) => sub.set(who[i], (sub.get(who[i]) || 0) + p));
    });
    const cost = sum([...sub.values()]);
    if (!cost) throw new Error("Add at least one item");
    ids = byId(sub.keys());
    const own = ids.map((k) => sub.get(k));
    const extra = allocate(total - cost, own);
    parts = own.map((v, i) => v + extra[i]);
  }
  return Object.fromEntries(ids.map((k, i) => [k, parts[i]]).filter(([, v]) => v));
}

if (typeof module !== "undefined") module.exports = { allocate, splitAmounts };
