"use strict";
// Home (every space with where you stand), one space (expenses, balances, spending, settings, history), settling up.

const EMOJIS = ["👥", "✈️", "🏖️", "🏔️", "🏠", "🎉", "🍽️", "🚗", "⛺", "🎁", "💼", "🏋️"];
const CURRENCIES = ["EUR", "USD", "GBP", "BRL", "CHF", "SEK", "NOK", "DKK", "PLN", "CZK", "HUF", "RON", "TRY", "MAD", "JPY",
  "CAD", "AUD", "NZD", "INR", "THB", "IDR", "VND", "KRW", "SGD", "HKD", "CNY", "MXN", "ZAR", "AED", "ILS", "ISK"];
const currencyOptions = (on) => [...new Set([on, ...CURRENCIES])].map((c) => `<option ${c === on ? "selected" : ""}>${c}</option>`).join("");

function spaceRow(g, month) {
  const st = g.kind === "personal" ? { text: month ? `${money(month)} this month` : "Only you see this", cls: "dim" }
    : g.expenses ? standing(g) : { text: list(activeOf(g).filter((m) => m.id !== g.me).map((m) => m.name)) || "Only you", cls: "dim" };
  return `<a class="space" href="#/g/${g.id}"><span class="emoji" aria-hidden="true">${esc(g.emoji)}</span>
    <span class="grow"><b>${esc(g.name)}</b><span class="${st.cls}">${esc(st.text)}</span></span></a>`;
}
function pendingRows(gid) {
  const items = Outbox.all().filter((x) => x.user === S.user && (!gid || x.gid === gid));
  if (!items.length) return "";
  return `<h2>Not sent yet</h2><div class="rows">${items.map((x) => `<button class="row-btn" data-pending="${x.body.key}">
    <span class="grow"><b>${esc(x.body.title)}</b><span class="${x.error ? "neg" : "dim"}">${x.error ? esc(x.error) : "Waiting for a connection"}</span></span>
    <span class="num">${money(x.body.amount, x.body.currency)}</span></button>`).join("")}</div>`;
}

async function viewHome() {
  const [gs, sp, last] = await Promise.all([loadGroups(), api("spending").catch(() => null), api("expenses?limit=5").catch(() => ({ expenses: [] }))]);
  const spent = (g) => sp?.by_space.find((x) => x.id === g.id)?.amount;
  const live = gs.filter((g) => !g.archived_at), old = gs.filter((g) => g.archived_at);
  const diff = sp ? sp.total - sp.same_point : 0;
  view.innerHTML = `<h1>${esc(S.user)}</h1>
    ${sp ? `<a class="hero" href="#/stats"><span>Your spending in ${asDate(`${sp.month}-01`).toLocaleDateString("en-GB", { month: "long" })}</span>
      <strong>${money(sp.total)}</strong>
      ${sp.same_point ? `<span>${diff === 0 ? "Same as" : `${money(Math.abs(diff))} ${diff > 0 ? "more" : "less"} than`} last month by day ${sp.day}</span>` : ""}</a>` : ""}
    ${pendingRows()}
    <h2>Spaces</h2>
    <div class="rows">${live.map((g) => spaceRow(g, spent(g))).join("")}</div>
    <button class="btn wide" data-new>New trip or group</button>
    ${last.expenses.length ? `<h2>Latest</h2><div class="rows">${last.expenses.filter((e) => groupById(e.group_id)).map((e) => expenseRow(e, groupById(e.group_id), true)).join("")}</div>` : ""}
    ${old.length ? `<details class="fold"><summary>Archived (${old.length})</summary><div class="rows">${old.map((g) => spaceRow(g)).join("")}</div></details>` : ""}`;
  view.onclick = (ev) => {
    const b = ev.target.closest("button");
    if (b?.hasAttribute("data-new")) newSpaceSheet();
    if (b?.dataset.expense) detailSheet(Number(b.dataset.expense), groupById(b.dataset.gid));
    if (b?.dataset.pending) pendingSheet(b.dataset.pending);
  };
}
function pendingSheet(key) {
  const it = Outbox.all().find((x) => x.body.key === key);
  if (!it) return;
  Sheet.open(`${sheetHead(it.body.title)}<p>${it.error ? `The Pi refused it: ${esc(it.error)}.` : "It will be sent by itself when there is a connection."}</p>
    <button class="btn gold wide" data-a="edit">Open and save again</button><button class="btn wide danger" data-a="drop">Discard</button>`, (b) => {
    if (b.dataset.a === "edit") { Sheet.close(); expenseSheet({ gid: it.gid, from: it.body, key }); }
    if (b.dataset.a === "drop" && confirm("Discard this expense?")) { Outbox.remove(key); Sheet.close(); route(); }
  });
}

function newSpaceSheet() {
  let emoji = "✈️";
  const people = new Set();
  const others = S.config.users.filter((u) => u !== S.user);
  const known = [...new Set(S.groups.flatMap((g) => g.members.map((m) => m.name)))].filter((n) => !S.config.users.includes(n));
  const body = Sheet.open(`${sheetHead("New trip or group")}
    <div class="chips" role="group" aria-label="Icon">${EMOJIS.map((e) => `<button class="chip big${e === emoji ? " on" : ""}" data-emoji="${e}" aria-label="Icon ${e}">${e}</button>`).join("")}</div>
    <label class="field">Name<input id="g-name" placeholder="Algarve, summer" maxlength="60" autocomplete="off"></label>
    <label class="field">Currency<select id="g-cur">${currencyOptions("EUR")}</select></label>
    <h2>Who is in, besides you</h2>
    <div class="chips" id="g-people"></div>
    <form class="inline" id="g-add"><input id="g-person" placeholder="Name" maxlength="40" aria-label="Name of a person" autocomplete="off"><button class="btn">Add</button></form>
    <div class="save-bar"><button class="btn gold big" data-a="create">Create</button></div>`, async (b) => {
    if (b.dataset.emoji) { emoji = b.dataset.emoji; body.querySelectorAll("[data-emoji]").forEach((x) => x.classList.toggle("on", x === b)); }
    if (b.dataset.person) { const n = b.dataset.person; if (people.has(n)) people.delete(n); else people.add(n); draw(); }
    if (b.dataset.a === "create") {
      const typed = $("#g-person", body).value.trim();
      if (typed) people.add(typed);
      const name = $("#g-name", body).value.trim();
      if (!name) { $("#g-name", body).focus(); return toast("Give it a name"); }
      b.disabled = true;
      try {
        const g = await api("groups", { method: "POST", body: { name, emoji, currency: $("#g-cur", body).value,
          members: [...people].map((n) => ({ name: n, user: others.includes(n) ? n : null })) } });
        Sheet.close(); location.hash = `#/g/${g.id}`;
      } catch (e) { b.disabled = false; fail(e); }
    }
  });
  const draw = () => {
    $("#g-people", body).innerHTML = [...new Set([...others, ...people, ...known])].map((n) =>
      `<button class="chip${people.has(n) ? " on" : ""}" data-person="${esc(n)}" aria-pressed="${people.has(n)}">${esc(n)}</button>`).join("");
  };
  $("#g-add", body).onsubmit = (ev) => { ev.preventDefault(); const i = $("#g-person", body), n = i.value.trim(); if (n) { people.add(n); i.value = ""; draw(); i.focus(); } };
  draw();
}

// ---------- one space ----------
const GTABS = [["", "Expenses"], ["balances", "Balances"], ["stats", "Spending"]];
async function viewSpace(gid, tab = "") {
  const g = await api(`groups/${gid}`);
  const i = S.groups.findIndex((x) => x.id === g.id);
  if (i >= 0) S.groups[i] = g; else S.groups.push(g);
  store.set("lastGroup", g.id);
  const personal = g.kind === "personal", st = standing(g);
  const tabs = personal ? GTABS.filter(([k]) => k !== "balances") : GTABS;
  view.innerHTML = `<div class="top"><a class="link" href="#/">‹ Home</a><a class="link" href="#/g/${g.id}/settings">Settings</a></div>
    <h1><span aria-hidden="true">${esc(g.emoji)}</span> ${esc(g.name)}</h1>
    ${personal ? "" : `<div class="standing"><span class="${st.cls}">${esc(st.text)}</span>
      ${g.plan.some((p) => p.from === g.me || p.to === g.me) ? `<button class="btn" data-settle>Settle up</button>` : ""}</div>`}
    ${g.archived_at ? `<p class="dim">Archived. Bring it back in Settings to add expenses.</p>` : ""}
    <div class="seg" role="tablist">${tabs.map(([k, n]) => `<a role="tab" aria-selected="${k === tab}" class="${k === tab ? "on" : ""}" href="#/g/${g.id}${k ? `/${k}` : ""}">${n}</a>`).join("")}</div>
    <div id="pane"></div>`;
  const pane = $("#pane");
  view.onclick = (ev) => {
    const b = ev.target.closest("button");
    if (!b) return;
    if (b.hasAttribute("data-settle")) { const p = g.plan.find((x) => x.from === g.me || x.to === g.me); settleSheet(g, p); }
    if (b.dataset.pay) settleSheet(g, g.plan[Number(b.dataset.pay)]);
    if (b.dataset.expense) detailSheet(Number(b.dataset.expense), g);
    if (b.dataset.pending) pendingSheet(b.dataset.pending);
    if (b.dataset.member) memberSheet(g, Number(b.dataset.member));
    if (b.dataset.month) viewSpaceStats(g, pane, b.dataset.month === pane.dataset.month ? "" : b.dataset.month).catch(fail);
    if (b.hasAttribute("data-share")) shareText(summaryText(g));
    if (b.hasAttribute("data-more")) spaceExpenses(g, pane, Number(b.dataset.more)).catch(fail);
  };
  if (tab === "balances") spaceBalances(g, pane);
  else if (tab === "stats") await viewSpaceStats(g, pane, "");
  else await spaceExpenses(g, pane, 100);
}

function expenseRow(e, g, showSpace = false) {
  const payers = e.paid.map((p) => nameOf(g, p.member_id));
  const mine = e.entries.find((x) => x.member_id === g.me) || { paid: 0, owed: 0 };
  const eff = (e.kind === "income" ? -1 : 1) * (mine.paid - mine.owed);
  const personal = g.kind === "personal";
  const to = e.kind === "transfer" ? nameOf(g, e.entries.find((x) => x.owed)?.member_id, false) : "";
  const title = e.kind === "transfer" ? `${payers[0]} paid ${to}` : e.title;
  const sub = showSpace ? `${dayLabel(e.day)}, ${g.name}` : e.kind === "transfer" ? (e.note || "Payment")
    : personal ? cat(e.category).name : `${list(payers)} ${e.kind === "income" ? "received" : "paid"} ${money(e.amount, e.currency)}`;
  const right = personal || e.kind === "transfer" || showSpace ? `<span class="num ${personal && e.kind === "income" ? "pos" : ""}">${money(e.base_amount, g.currency)}</span>`
    : `<span class="num ${eff > 0 ? "pos" : eff < 0 ? "neg" : "dim"}">${eff ? money(Math.abs(eff), g.currency) : "0"}<small>${eff > 0 ? "you lent" : eff < 0 ? "you owe" : "not yours"}</small></span>`;
  return `<button class="row-btn" data-expense="${e.id}" data-gid="${g.id}"><span class="emoji sm" aria-hidden="true">${e.kind === "transfer" ? "🤝" : esc(cat(e.category).emoji)}</span>
    <span class="grow"><b>${esc(title)}</b><span class="dim">${esc(sub)}${e.receipts.length ? " · 📎" : ""}${e.recurring_id ? " · repeats" : ""}</span></span>${right}</button>`;
}
function byDay(rows, g) {
  let out = "", day = null;
  for (const e of rows) {
    if (e.day !== day) { out += `${day ? "</div>" : ""}<h3>${dayLabel(e.day)}</h3><div class="rows">`; day = e.day; }
    out += expenseRow(e, g);
  }
  return out ? `${out}</div>` : "";
}
async function spaceExpenses(g, pane, limit) {
  const r = await api(`expenses?group=${g.id}&limit=${limit}`);
  pane.innerHTML = pendingRows(g.id) + (r.total ? byDay(r.expenses, g)
    : `<div class="empty"><p>No expenses here yet.</p><p class="dim">Tap + to add the first one${g.kind === "personal" ? "" : ". Everybody in it is included unless you say otherwise"}.</p></div>`)
    + (r.total > r.expenses.length ? `<button class="btn wide" data-more="${limit + 200}">Show older (${r.total - r.expenses.length})</button>` : "");
}

function spaceBalances(g, pane) {
  const max = Math.max(1, ...g.members.map((m) => Math.abs(m.net)));
  const people = g.members.filter((m) => m.active || m.net);
  pane.innerHTML = `<div class="rows">${people.map((m) => `<button class="row-btn" data-member="${m.id}"><span class="grow"><b>${esc(nameOf(g, m.id))}</b>
      <span class="net" aria-hidden="true"><i class="${m.net < 0 ? "neg-bar" : ""}" style="width:${((Math.abs(m.net) / max) * 100).toFixed(1)}%"></i></span></span>
      <span class="num ${m.net > 0 ? "pos" : m.net < 0 ? "neg" : "dim"}">${money(Math.abs(m.net), g.currency)}<small>${m.net > 0 ? (m.id === g.me ? "get back" : "gets back") : m.net < 0 ? (m.id === g.me ? "owe" : "owes") : "settled"}</small></span></button>`).join("")}</div>
    ${g.plan.length ? `<h2>To settle up</h2><div class="rows">${g.plan.map((p, i) => `<div class="pay"><span class="grow"><b>${esc(nameOf(g, p.from))} → ${esc(nameOf(g, p.to, false))}</b>
        <span class="num">${money(p.amount, g.currency)}</span></span><button class="btn" data-pay="${i}">Mark paid</button></div>`).join("")}</div>
      <button class="btn wide" data-share>Send the summary</button>`
      : g.expenses ? `<p class="dim">Everybody is settled up.</p>` : `<p class="dim">Balances show up with the first expense.</p>`}`;
}
function summaryText(g) {
  return [`${g.emoji} ${g.name}`, ...g.plan.map((p) => {
    const to = memberOf(g, p.to);
    return `${memberOf(g, p.from).name} → ${to.name}: ${money(p.amount, g.currency)}${to.pay_info ? ` (${to.pay_info})` : ""}`;
  })].join("\n");
}
function memberSheet(g, id) {
  const m = memberOf(g, id), you = id === g.me, c = g.currency;
  Sheet.open(`${sheetHead(you ? "Your balance" : m.name)}
    ${leader(you ? "You paid" : "Paid", money(m.paid, c))}${leader(you ? "Your share of everything" : "Share of everything", `− ${money(m.owed, c)}`)}
    ${m.sent ? leader("Paid back to others", `+ ${money(m.sent, c)}`) : ""}${m.received ? leader("Was paid back", `− ${money(m.received, c)}`) : ""}
    ${leader(m.net > 0 ? (you ? "You get back" : "Gets back") : m.net < 0 ? (you ? "You owe" : "Owes") : "Settled up", money(Math.abs(m.net), c), "total")}
    <label class="field">How to pay ${you ? "you" : esc(m.name)} (MB WAY number, IBAN)<input id="m-pay" value="${esc(m.pay_info)}" maxlength="60" autocomplete="off"></label>
    <button class="btn gold wide" data-a="save">Save</button>`, async (b) => {
    if (b.dataset.a !== "save") return;
    try { await api(`groups/${g.id}/members/${id}`, { method: "PATCH", body: { pay_info: $("#m-pay").value } }); Sheet.close(); toast("Saved"); route(); } catch (e) { fail(e); }
  });
}

function settleSheet(g, p) {
  const to = memberOf(g, p.to);
  const key = crypto.randomUUID?.() || `${Date.now()}-${Math.random()}`;
  Sheet.open(`${sheetHead("Settle up")}
    <p class="settle-line">${esc(nameOf(g, p.from))} → ${esc(nameOf(g, p.to, false))}</p>
    <label class="field">Amount (${g.currency})<input id="s-amount" class="amount" inputmode="decimal" value="${plain(p.amount, g.currency)}"></label>
    ${to.pay_info ? `<div class="spread"><span class="grow">${esc(to.pay_info)}</span><button class="btn" data-a="copy">Copy</button></div>` : ""}
    <label class="field">Date<input id="s-day" type="date" value="${isoDay()}"></label>
    <p class="dim small below">This only records it. Pay as usual (MB WAY, transfer, cash).</p>
    <div class="save-bar"><button class="btn gold big" data-a="save">Record the payment</button></div>`, async (b) => {
    if (b.dataset.a === "copy") return copyText(to.pay_info);
    if (b.dataset.a !== "save") return;
    const amount = parseMoney($("#s-amount").value, g.currency);
    if (!amount) return toast("Type the amount");
    b.disabled = true;
    try {
      const e = await api(`groups/${g.id}/expenses`, { method: "POST", body: { kind: "transfer", title: "Payment", day: $("#s-day").value || isoDay(),
        amount, currency: g.currency, paid: [{ member_id: p.from }], split: { mode: "equal", members: [p.to] }, key } });
      Sheet.close(); route();
      toast("Payment recorded", { label: "Undo", run: () => api(`expenses/${e.id}`, { method: "DELETE" }).then(() => route()).catch(fail) });
    } catch (e) { b.disabled = false; fail(e); }
  });
}

// ---------- settings of a space ----------
const REPEATS = { week: "week", month: "month", year: "year" };
const repeatText = (r) => (r.every === 1 ? `Every ${REPEATS[r.unit]}` : `Every ${r.every} ${REPEATS[r.unit]}s`);
async function viewSpaceSettings(gid) {
  const [g, rec] = await Promise.all([api(`groups/${gid}`), api(`groups/${gid}/recurring`)]);
  const personal = g.kind === "personal";
  view.innerHTML = `<div class="top"><a class="link" href="#/g/${g.id}">‹ ${esc(g.name)}</a></div><h1>Settings</h1>
    <label class="field">Name<input id="n" value="${esc(g.name)}" maxlength="60"></label>
    <div class="two"><label class="field">Icon<input id="e" value="${esc(g.emoji)}" maxlength="8"></label>
      <label class="field">Currency<select id="c" ${g.expenses ? "disabled" : ""}>${currencyOptions(g.currency)}</select></label></div>
    ${personal ? "" : `<h2>People</h2><div class="rows">${g.members.map((m) => `<div class="pay"><span class="grow"><b class="${m.active ? "" : "dim"}">${esc(m.name)}${m.id === g.me ? " (you)" : ""}</b>
        ${m.active ? "" : `<span class="dim">Left</span>`}</span>
        ${m.id === g.me ? "" : `<button class="link" data-rename="${m.id}" aria-label="Rename ${esc(m.name)}">Rename</button><button class="link" data-active="${m.active ? 0 : 1}" data-mid="${m.id}" aria-label="${m.active ? "Remove" : "Bring back"} ${esc(m.name)}">${m.active ? "Remove" : "Bring back"}</button>`}</div>`).join("")}</div>
      <form class="inline" id="add-m"><input id="m" placeholder="Name" maxlength="40" aria-label="Name of a new person" autocomplete="off"><button class="btn">Add</button></form>
      <h2>How new expenses are split</h2><p class="dim">${g.default_split ? esc(splitText(g, g.default_split)) : "Equally, between everybody"}. To change it, pick a split when adding an expense and tap “Always split like this”.</p>
      ${g.default_split ? `<button class="btn" data-a="equal">Go back to equal</button>` : ""}
      ${activeOf(g).length > 2 ? `<h2>How to settle up</h2><div class="seg" role="radiogroup" aria-label="How to settle up"><button role="radio" aria-checked="${g.simplify}" class="${g.simplify ? "on" : ""}" data-simplify="1">Fewest payments</button>
        <button role="radio" aria-checked="${!g.simplify}" class="${g.simplify ? "" : "on"}" data-simplify="0">Who owes whom</button></div>
        <p class="dim">${g.simplify ? "Debts are combined: you may pay somebody you never owed directly, but the totals are the same." : "Straight from the expenses, person to person."}</p>` : ""}`}
    ${rec.length ? `<h2>Repeating</h2><div class="rows">${rec.map((r) => `<div class="pay"><span class="grow"><b>${esc(r.template.title)}, ${money(r.template.amount, r.template.currency || g.currency)}</b>
        <span class="dim">${repeatText(r)}${r.active ? `, next ${dayLabel(r.next_day)}` : ", stopped"}</span></span>
        <button class="link" data-rec="${r.id}" data-on="${r.active ? 0 : 1}">${r.active ? "Stop" : "Resume"}</button></div>`).join("")}</div>` : ""}
    <h2>Take it with you</h2>
    <div class="two"><a class="btn" href="${urlFor(`groups/${g.id}/export.csv`)}" download>Spreadsheet (CSV)</a><a class="btn" href="${urlFor(`groups/${g.id}/export.pdf`)}" download>Statement (PDF)</a></div>
    <a class="btn wide" href="#/g/${g.id}/history">History of changes</a>
    ${g.kind === "group" ? `<button class="btn wide" data-a="archive">${g.archived_at ? "Bring back from the archive" : "Archive"}</button>` : ""}`;
  const patch = (body) => api(`groups/${g.id}`, { method: "PATCH", body });
  const member = (mid, body) => api(`groups/${g.id}/members/${mid}`, { method: "PATCH", body }).then(() => route()).catch(fail);
  view.onchange = (ev) => {
    const k = { n: "name", e: "emoji", c: "currency" }[ev.target.id];
    if (k && ev.target.value.trim()) patch({ [k]: ev.target.value.trim() }).then(() => toast("Saved")).catch(fail);
  };
  if (!personal) {
    $("#add-m").onsubmit = (ev) => {
      ev.preventDefault();
      const name = $("#m").value.trim();
      if (name) api(`groups/${g.id}/members`, { method: "POST", body: { name, user: S.config.users.find((u) => u.toLowerCase() === name.toLowerCase()) || null } }).then(() => route()).catch(fail);
    };
  }
  view.onclick = (ev) => {
    const b = ev.target.closest("button");
    if (!b) return;
    if (b.dataset.rename) { const n = prompt("New name", memberOf(g, Number(b.dataset.rename)).name); if (n?.trim()) member(b.dataset.rename, { name: n.trim() }); }
    if (b.dataset.active) member(b.dataset.mid, { active: b.dataset.active === "1" });
    if (b.dataset.rec) api(`groups/${g.id}/recurring/${b.dataset.rec}`, { method: "PATCH", body: { active: b.dataset.on === "1" } }).then(() => route()).catch(fail);
    if (b.dataset.simplify) patch({ simplify: b.dataset.simplify === "1" }).then(() => route()).catch(fail);
    if (b.dataset.a === "equal") patch({ default_split: { mode: "equal" } }).then(() => route()).catch(fail);
    if (b.dataset.a === "archive") patch({ archived: !g.archived_at }).then((x) => { toast(x.archived_at ? "Archived" : "Back"); location.hash = x.archived_at ? "#/" : `#/g/${g.id}`; }).catch(fail);
  };
}
const EVENT = { create: "added", update: "changed", delete: "deleted", restore: "brought back", space: "created" };
async function viewHistory(gid) {
  const [g, ev] = await Promise.all([api(`groups/${gid}`), api(`groups/${gid}/events`)]);
  view.innerHTML = `<div class="top"><a class="link" href="#/g/${g.id}/settings">‹ Settings</a></div><h1>History</h1>
    <div class="rows">${ev.map((e) => `<div class="pay"><span class="grow"><b>${esc(e.user === S.user ? "You" : e.user || "Repeating")} ${EVENT[e.action]} ${e.action === "space" ? "this space" : esc(e.title)}</b>
      <span class="dim">${when(e.at)}${e.detail ? `, ${esc(e.detail)}` : ""}${e.undone ? ", undone" : ""}</span></span>
      ${e.can_undo ? `<button class="link" data-undo="${e.id}" aria-label="Undo: ${esc(e.title)}">Undo</button>` : ""}</div>`).join("")}</div>`;
  view.onclick = (x) => {
    const b = x.target.closest("[data-undo]");
    if (b) api(`groups/${g.id}/events/${b.dataset.undo}/undo`, { method: "POST" }).then(() => { toast("Undone"); route(); }).catch(fail);
  };
}
