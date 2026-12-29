"use strict";
// Spending: what a person really spent (their share, over every space), one space's spending, and search.

async function viewSpending(month, scope) {
  scope = scope || store.get("scope", "mine");
  store.set("scope", scope);
  const now = isoDay().slice(0, 7);
  month = month || now;
  const couple = S.groups.some((g) => g.kind === "couple");
  const own = month === now && (scope === "mine" || !couple);
  const [s, fixed] = await Promise.all([api(`spending?month=${month}&scope=${couple ? scope : "mine"}`), own ? api("recurring").catch(() => null) : null]);
  const ref = s.running ? s.same_point : s.previous, diff = s.total - ref;
  const from = s.months.findIndex((m) => m.amount);
  const shown = s.months.slice(Math.max(0, Math.min(from, s.months.length - 6)));   // no empty months before the first one
  const prev = asDate(`${addMonths(month, -1)}-01`).toLocaleDateString("en-GB", { month: "long" });
  view.innerHTML = `<h1>Spending</h1>
    ${couple ? `<div class="seg" role="radiogroup" aria-label="Whose spending"><button role="radio" aria-checked="${scope === "mine"}" class="${scope === "mine" ? "on" : ""}" data-scope="mine">Yours</button><button role="radio" aria-checked="${scope === "shared"}" class="${scope === "shared" ? "on" : ""}" data-scope="shared">The two of you</button></div>` : ""}
    <div class="month"><button class="link" data-month="${addMonths(month, -1)}" aria-label="Month before">‹</button><span>${monthLabel(month)}</span>
      <button class="link" data-month="${addMonths(month, 1)}" aria-label="Month after" ${month >= now ? "disabled" : ""}>›</button></div>
    <p class="figure">${money(s.total)}</p>
    <p class="dim center">${ref ? `${diff === 0 ? "Same as" : `${money(Math.abs(diff))} ${diff > 0 ? "more" : "less"} than`} ${prev}${s.running ? ` by day ${s.day}` : ""}` : s.total ? "" : "Nothing yet this month"}${s.income ? `<br>Income ${money(s.income)}, left ${money(s.income - s.total)}` : ""}</p>
    ${s.months.some((m) => m.amount) ? monthColumns(shown, month, "EUR") : ""}
    ${fixed ? fixedCard(fixed) : ""}
    ${s.by_category.length ? `<h2>By category</h2>${barRows(s.by_category.map((c) => ({ label: `${esc(cat(c.id).emoji)} ${esc(cat(c.id).name)}`, amount: c.amount, href: `#/search/${c.id}/${month}` })), "EUR")}` : ""}
    ${scope === "mine" && s.by_space.length > 1 ? `<h2>By space</h2>${barRows(s.by_space.map((x) => { const g = groupById(x.id); return { label: `${esc(g?.emoji || "")} ${esc(g?.name || "")}`, amount: x.amount, href: `#/g/${x.id}/stats` }; }), "EUR")}` : ""}
    ${s.unconverted ? `<p class="dim">${s.unconverted} expenses in another currency are missing: no exchange rate right now.</p>` : ""}
    <p class="dim">${scope === "mine" ? "Your share of shared expenses plus your personal ones. Paying somebody back does not count." : "Everything spent in the space you share, whoever paid."}</p>`;
  view.onclick = (ev) => {
    const b = ev.target.closest("button");
    if (b?.dataset.month) location.hash = b.dataset.month === now ? "#/stats" : `#/stats/${b.dataset.month}`;
    if (b?.dataset.scope) viewSpending(month, b.dataset.scope).catch(fail);
  };
}

async function viewSpaceStats(g, pane, month) {
  const s = await api(`groups/${g.id}/stats${month ? `?month=${month}` : ""}`);
  pane.dataset.month = month;
  if (!s.months.length) { pane.innerHTML = `<div class="empty"><p>Charts show up with the first expense.</p></div>`; return; }
  pane.innerHTML = `<p class="figure">${money(s.total, g.currency)}</p><p class="dim center">${month ? monthLabel(month) : "In total"}</p>
    ${s.months.length > 1 ? monthColumns(s.months, month, g.currency) : ""}
    <h2>By category</h2>${barRows(s.by_category.map((c) => ({ label: `${esc(cat(c.id).emoji)} ${esc(cat(c.id).name)}`, amount: c.amount })), g.currency)}
    ${g.kind === "personal" ? "" : `<h2>By person</h2>${barRows(s.by_person.map((p) => ({ label: `${esc(nameOf(g, p.member_id))} <span class="dim">paid ${money(p.paid, g.currency)}</span>`, amount: p.owed })), g.currency)}
      <p class="dim">The bar is each person's share of what was spent.</p>`}`;
}

// ---------- search ----------
const Find = { text: "", category: "", month: "" };
async function viewSearch(category, month) {
  if (category || month) Object.assign(Find, { text: "", category: category || "", month: month || "" });
  view.innerHTML = `<h1>Search</h1><input id="q" type="search" placeholder="Title, note, person or amount" value="${esc(Find.text)}" aria-label="Search" autocomplete="off">
    <div class="two"><label class="field">Category<select id="qc"><option value="">Any</option>${S.cats.map((c) => `<option value="${c.id}" ${c.id === Find.category ? "selected" : ""}>${esc(c.emoji)} ${esc(c.name)}</option>`).join("")}</select></label>
      <label class="field">Month<input id="qm" type="month" value="${Find.month}" max="${isoDay().slice(0, 7)}"></label></div><div id="found"></div>`;
  let seq = 0;
  const run = async () => {
    const mine = ++seq, out = $("#found");
    if (!Find.text.trim() && !Find.category && !Find.month) { out.innerHTML = `<p class="dim">Looks through every space you are in.</p>`; return; }
    const p = new URLSearchParams({ text: Find.text, category: Find.category, limit: 200 });
    if (Find.month) { p.set("since", `${Find.month}-01`); p.set("until", `${Find.month}-31`); }
    const r = await api(`expenses?${p}`);
    if (mine !== seq || !out.isConnected) return;
    const rows = r.expenses.filter((e) => groupById(e.group_id));
    out.innerHTML = rows.length ? `<p class="dim">${r.total} found${r.total > rows.length ? `, showing the last ${rows.length}` : ""}</p><div class="rows">${rows.map((e) => expenseRow(e, groupById(e.group_id), true)).join("")}</div>` : `<p class="dim">Nothing found.</p>`;
  };
  view.oninput = (ev) => { if (ev.target.id === "q") { Find.text = ev.target.value; clearTimeout(view.t); view.t = setTimeout(() => run().catch(fail), 200); } };
  view.onchange = (ev) => { if (ev.target.id === "qc") Find.category = ev.target.value; else if (ev.target.id === "qm") Find.month = ev.target.value; else return; run().catch(fail); };
  view.onclick = (ev) => { const b = ev.target.closest("[data-expense]"); if (b) detailSheet(Number(b.dataset.expense), groupById(b.dataset.gid)); };
  await run();
}
