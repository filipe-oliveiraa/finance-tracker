"use strict";
// Subscriptions and bills: everything that repeats, in every space, and what it costs you a month. Adding and changing
// use the expense form (expense.js) with {repeats: true}.

const fixedCard = (r) => {
  const on = r.items.some((i) => i.active), next = r.items.find((i) => i.active);   // sorted by date
  return `<div class="rows"><a class="space" href="#/stats/fixed"><span class="emoji" aria-hidden="true">🔁</span><span class="grow"><b>Subscriptions and bills</b>
    <span class="dim">${on ? `Next: ${esc(next.template.title)}, ${dayLabel(next.next_day)}` : "Add Netflix, rent, the gym"}</span></span>
    ${on ? `<span class="num">${money(r.monthly)}<small class="dim">a month</small></span>` : ""}</a></div>`;
};
const every = (r) => repeatText(r).toLowerCase();
// A new price is worth showing for a while: what it was, or on one already paid, what it will be
const recent = (i) => i.was && (asDate(isoDay()) - asDate(i.was_until)) / 864e5 < 60;
const wasText = (i) => (recent(i) ? `, was ${money(i.was, i.template.currency)}` : "");
const nowText = (i) => (recent(i) ? `, now ${money(i.template.amount, i.template.currency)}` : "");

async function viewFixed() {
  const r = await api("recurring");
  const month = asDate(`${r.month}-01`).toLocaleDateString("en-GB", { month: "long" });
  const on = r.items.filter((i) => i.active);
  const sum = (xs) => Math.round(xs.reduce((t, i) => t + (i.yearly || 0), 0) / 12);
  const subs = on.filter((i) => i.template.category === "subscriptions"), rest = on.filter((i) => !subs.includes(i));
  const row = (i, sub, amount) => {
    const t = i.template, c = cat(t.category), g = groupById(i.group_id);
    const part = amount !== null && amount === i.share && (t.currency !== "EUR" || i.share !== t.amount);
    return `<button class="row-btn" data-item="${i.id}"><span class="emoji sm" aria-hidden="true">${esc(c.emoji)}</span>
      <span class="grow"><b>${esc(t.title)}</b><span class="dim">${esc(sub)}</span></span>
      <span class="num">${amount === null ? money(t.amount, t.currency) : money(amount)}${part ? `<small class="dim">${g?.kind !== "personal" ? "of " : ""}${money(t.amount, t.currency)}</small>` : ""}</span></button>`;
  };
  const block = (title, total, items, sub, amount = (i) => i.share) => (items.length ? `<h2 class="h-sum"><span>${title}</span>${total === null ? "" : `<span class="num">${money(total)}</span>`}</h2>
    <div class="rows">${items.map((i) => row(i, sub(i), amount(i))).join("")}</div>` : "");
  const due = on.filter((i) => i.due.length), paid = r.items.filter((i) => i.paid);
  const later = on.filter((i) => !i.due.length && !i.paid), stopped = r.items.filter((i) => !i.active);
  view.innerHTML = `<div class="top"><a class="link" href="#/stats">‹ Spending</a></div><h1>Subscriptions and bills</h1>
    ${on.length ? `<p class="figure">${money(r.monthly)}</p><p class="dim center">a month, ${money(r.yearly)} a year</p>
      ${subs.length && rest.length ? leader("Subscriptions", money(sum(subs))) + leader("Rent, bills and the rest", money(sum(rest))) : ""}`
      : `<div class="empty"><p>Netflix, rent, the gym, insurance: put them here once. They add themselves on the day, and you see what every month already costs.</p></div>`}
    <button class="btn wide${on.length ? "" : " gold"}" data-a="add">Add subscription or bill</button>
    ${block(`Still to come in ${month}`, r.to_come, due, (i) => (i.due.length > 1 ? `${i.due.length} more, next ${dayLabel(i.due[0])}` : `${dayLabel(i.due[0])}, ${every(i)}`) + wasText(i), (i) => (i.share === null ? null : i.share * i.due.length))}
    ${block(`Paid in ${month}`, r.paid, paid, (i) => (i.active ? `Next ${dayLabel(i.next_day)}${nowText(i)}` : "Stopped"), (i) => i.paid)}
    ${block("Later", null, later, (i) => `${dayLabel(i.next_day)}, ${every(i)}${wasText(i)}`)}
    ${block("Stopped", null, stopped, (i) => every(i).replace("every", "Was every"))}
    ${r.unconverted ? `<p class="dim">${r.unconverted} in another currency left out of the totals: no exchange rate right now.</p>` : ""}
    ${on.length ? `<p class="dim">Your share only. What you pay once a year counts one twelfth each month here, and in full in Spending on the day it is paid.</p>` : ""}`;
  view.onclick = (ev) => {
    const b = ev.target.closest("button");
    if (b?.dataset.a === "add") expenseSheet({ repeats: true });
    if (b?.dataset.item) fixedSheet(r.items.find((i) => i.id === Number(b.dataset.item)));
  };
}

function fixedSheet(i) {
  const t = i.template, g = groupById(i.group_id), path = `groups/${i.group_id}/recurring/${i.id}`;
  const turn = (active) => api(path, { method: "PATCH", body: { active } }).then(() => route());
  const personal = g.kind === "personal", payers = t.paid.map((p) => nameOf(g, p.member_id));
  Sheet.open(`${sheetHead(t.title, `<button class="link" data-a="edit">Edit</button>`)}
    <p class="figure">${money(t.amount, t.currency)}</p>
    <p class="dim center">${repeatText(i)}${i.active ? `, next ${dayLabel(i.next_day)}` : ", stopped"}${i.active && i.end_day ? `, until ${dayLabel(i.end_day)}` : ""}</p>
    ${t.note ? `<p>${esc(t.note)}</p>` : ""}
    ${leader("Space", esc(g.name))}
    ${personal ? "" : leader("Paid by", esc(list(payers))) + leader("Split", esc(splitText(g, t.split)))}
    ${i.share !== null && (!personal || t.currency !== "EUR") ? leader(personal ? "In euros" : "Your share", money(i.share)) : ""}
    ${i.yearly !== null && !(i.unit === "month" && i.every === 1) ? leader("You, a month", money(Math.round(i.yearly / 12))) : ""}
    ${i.yearly !== null && !(i.unit === "year" && i.every === 1) ? leader("You, a year", money(i.yearly)) : ""}
    ${i.was ? leader("Price before", `${money(i.was, t.currency)}, until ${dayLabel(i.was_until)}`) : ""}
    ${i.times ? leader(`You so far, ${i.times} payment${i.times > 1 ? "s" : ""}`, money(i.spent, g.currency)) : ""}
    ${i.active ? `<button class="btn wide" data-a="stop">Stop</button><p class="dim small">It is no longer added here. Cancelling with the company is up to you.</p>`
      : `<button class="btn wide" data-a="resume">Resume</button><button class="btn wide danger" data-a="remove">Remove from the list</button><p class="dim small">What was already paid stays in your expenses.</p>`}`, async (b) => {
    const a = b.dataset.a;
    try {
      if (a === "edit") { Sheet.close(); return expenseSheet({ repeats: true, rule: i }); }
      if (a === "stop") { await turn(false); Sheet.close(); toast("Stopped", { label: "Undo", run: () => turn(true).catch(fail) }); }
      if (a === "resume") { await turn(true); Sheet.close(); toast("Repeats again"); }
      if (a === "remove") { await api(path, { method: "DELETE" }); Sheet.close(); toast("Removed"); route(); }
    } catch (e) { fail(e); }
  });
}
