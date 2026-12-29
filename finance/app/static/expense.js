"use strict";
// Adding and changing an expense, and its details. The fast path is: +, amount, title, Save. Everything else has a
// sensible default and opens only when asked for.

// Category from the title; what you chose before for the same title always wins (see /api/titles)
const GUESS = [
  ["groceries", "continente pingo doce lidl aldi mercadona auchan minipreco intermarche supermercado mercearia talho peixaria groceries supermarket mercado compras"],
  ["restaurants", "jantar almoco restaurante pizza sushi burger mcdonald uber eats glovo bolt food tasca dinner lunch restaurant brunch marisqueira churrasqueira cervejaria tascas petiscos"],
  ["drinks", "cafe pastelaria bar cerveja copos coffee drinks beer starbucks padaria"],
  ["rent", "renda prestacao hipoteca rent mortgage condominio"],
  ["bills", "seguro insurance luz agua gas edp galp endesa digi meo nos vodafone internet electricity water"],
  ["household", "ikea leroy detergente limpeza primark casa cleaning"],
  ["car", "gasolina gasoleo combustivel portagem via verde estacionamento oficina fuel parking toll emel"],
  ["transport", "uber bolt metro comboio cp autocarro taxi navegante train bus"],
  ["travel", "voo ryanair tap easyjet flight aviao"],
  ["stay", "hotel airbnb booking hostel parque de campismo"],
  ["health", "farmacia medico dentista consulta pharmacy doctor"],
  ["sport", "ginasio gym padel"],
  ["fun", "cinema concerto bilhetes museu jogo tickets concert"],
  ["subscriptions", "netflix spotify icloud disney hbo youtube chatgpt claude hbo dropbox audible nintendo playstation xbox patreon"],
  ["pets", "veterinario racao vet"],
  ["gifts", "prenda presente gift"],
  ["salary", "salario ordenado vencimento salary"],
].map(([id, words]) => [id, words]);
const bare = (s) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").trim();
function guessCategory(title, titles) {
  const t = bare(title);
  if (!t) return null;
  const same = titles.find((x) => bare(x.title) === t);
  if (same) return same.category;
  const words = t.split(/[^a-z0-9]+/).filter((w) => w.length > 2);
  for (const [id, keys] of GUESS) {
    const set = keys.split(" ");
    if (words.some((w) => set.includes(w))) return id;
  }
  return null;
}
const MODES = [["equal", "Equal"], ["exact", "Amount"], ["percent", "%"], ["shares", "Shares"], ["items", "Items"]];
function splitText(g, s, short = false) {
  const act = activeOf(g).map((m) => m.id);
  if (s.mode === "equal") {
    const inn = s.members?.length ? s.members : act;
    if (inn.length === act.length && act.every((m) => inn.includes(m))) return "equally";
    return inn.length === 1 ? `only ${nameOf(g, inn[0], false)}` : `equally between ${list(inn.map((m) => nameOf(g, m, false)))}`;
  }
  const pair = Object.entries(s.values || {}).filter(([, v]) => v);
  if (short && act.length > 2 && s.mode !== "exact" && s.mode !== "items") return s.mode === "percent" ? "by percent" : "by shares";
  if (s.mode === "percent" && act.length === 2 && pair.length === 2) return pair.sort(([a], [b]) => (Number(b) === g.me) - (Number(a) === g.me)).map(([, v]) => String(v).replace(".", ",")).join("/");
  if (s.mode === "percent") return Object.entries(s.values).filter(([, v]) => v).map(([m, v]) => `${nameOf(g, Number(m), false)} ${String(v).replace(".", ",")}%`).join(", ");
  if (s.mode === "shares") return Object.entries(s.values).filter(([, v]) => v).map(([m, v]) => `${nameOf(g, Number(m), false)} ×${String(v).replace(".", ",")}`).join(", ");
  return s.mode === "exact" ? "by amounts" : "by items";
}

let titlesCache = [];
// opts: {gid} new; {edit: expense}; {from: body, key} an unsent one; {repeats: true} a new subscription or bill;
// {repeats: true, rule} a change to one, from its next payment on (see subs.js)
async function expenseSheet(opts = {}) {
  if (!S.groups.length) { try { await loadGroups(); } catch (e) { return fail(e); } }
  api("titles").then((t) => { titlesCache = t; if ($("#x-hints")) hints(); }).catch(() => {});
  const spaces = S.groups.filter((x) => !x.archived_at);
  let g = groupById(opts.gid ?? opts.edit?.group_id ?? opts.rule?.group_id ?? store.get("lastGroup"));
  if (!g || (g.archived_at && !opts.edit)) g = spaces[0];
  const src = opts.edit || opts.from || opts.rule?.template, sub = !!opts.repeats, change = opts.edit || opts.rule;
  const f = { panel: null, more: false, files: [], dirty: false, key: opts.key || crypto.randomUUID?.() || `${Date.now()}-${Math.random()}` };

  const setSplit = (s) => {
    f.mode = s?.mode || "equal";
    f.inn = new Set(s?.members?.length ? s.members : activeOf(g).map((m) => m.id));
    const show = (v) => (v == null ? "" : f.mode === "exact" ? plain(v, f.cur) : String(v).replace(".", ","));
    f.values = Object.fromEntries(Object.entries(s?.values || {}).map(([k, v]) => [k, show(v)]));
    f.items = (s?.items || []).map((i) => ({ name: i.name, amount: plain(i.amount, f.cur), members: new Set(i.members) }));
  };
  const reset = () => {   // everything that depends on the space
    f.cur = src?.currency || g.last_currency || g.currency;
    f.payer = src?.paid?.[0]?.member_id || g.me;
    f.multi = src?.paid?.length > 1 ? Object.fromEntries(src.paid.map((p) => [p.member_id, plain(p.amount, f.cur)])) : null;
    setSplit(src ? src.split : g.default_split);
    f.charged = src?.base_typed || opts.from?.base_amount ? plain(src.base_amount, g.currency) : "";
    f.rate = null;
  };
  f.cur = src?.currency || g.last_currency || g.currency;
  Object.assign(f, { kind: src?.kind || "expense", amount: src ? plain(src.amount, src.currency) : "", title: src?.title || "", note: src?.note || "",
    category: src?.category || null, picked: !!src, day: opts.rule?.next_day || src?.day || isoDay(), until: opts.rule?.end_day || "", future: false,
    repeat: opts.rule ? `${opts.rule.unit}${opts.rule.every > 1 ? opts.rule.every : ""}` : sub ? "month" : "" });
  reset();

  const fallback = sub ? "subscriptions" : "other";
  const repeatField = () => {
    const known = [["week", "Every week"], ["week2", "Every 2 weeks"], ["month", "Every month"], ["month3", "Every 3 months"], ["month6", "Every 6 months"], ["year", "Every year"]];
    if (f.repeat && !known.some(([k]) => k === f.repeat)) known.push([f.repeat, repeatText(opts.rule)]);
    return `<label class="field">Repeat<select id="x-rep">${[...(sub ? [] : [["", "Never"]]), ...known].map(([k, n]) => `<option value="${k}" ${k === f.repeat ? "selected" : ""}>${n}</option>`).join("")}</select></label>`;
  };
  const untilField = () => `<label class="field">Until (optional)<input id="x-until" type="date" value="${f.until}"></label>`;
  const category = (c) => `<select id="x-cat" aria-label="Category">${S.cats.filter((k) => !k.hidden || k.id === c.id).map((k) => `<option value="${k.id}" ${k.id === c.id ? "selected" : ""}>${esc(k.emoji)} ${esc(k.name)}</option>`).join("")}</select>`;
  const total = () => parseMoney(f.amount, f.cur);
  const splitBody = () => {
    const ids = g.members.map((m) => m.id);
    if (f.mode === "equal") return { mode: "equal", members: [...f.inn] };
    if (f.mode === "items") return { mode: "items", members: [...f.inn], items: f.items.filter((i) => parseMoney(i.amount, f.cur))
      .map((i) => ({ name: i.name.trim(), amount: parseMoney(i.amount, f.cur), members: [...i.members] })) };
    const values = {};
    ids.forEach((id) => {
      const v = f.values[id];
      if (v === undefined || String(v).trim() === "") return;
      values[id] = f.mode === "exact" ? (/^0+([.,]0*)?$/.test(String(v).trim()) ? 0 : parseMoney(v, f.cur)) : parseNum(v);
    });
    return { mode: f.mode, members: f.mode === "exact" ? [...f.inn] : [], values };
  };
  const share = () => { const t = total(); if (!t) return null; try { return { parts: splitAmounts(t, splitBody()) }; } catch (e) { return { error: e.message }; } };
  const payerText = () => (f.multi ? "several people" : nameOf(g, f.payer, false));

  const personal = () => g.kind === "personal";
  const payPanel = () => `<div class="panel"><div class="chips">${activeOf(g).map((m) => `<button class="chip${!f.multi && f.payer === m.id ? " on" : ""}" data-payer="${m.id}">${esc(nameOf(g, m.id))}</button>`).join("")}
      <button class="chip${f.multi ? " on" : ""}" data-payer="multi">Several people</button></div>
      ${f.multi ? activeOf(g).map((m) => `<label class="line"><span>${esc(nameOf(g, m.id))}</span><input inputmode="decimal" data-multi="${m.id}" value="${esc(f.multi[m.id] || "")}" placeholder="0"></label>`).join("") : ""}</div>`;
  const splitPanel = () => {
    const act = g.members.filter((m) => m.active || f.inn.has(m.id) || f.values[m.id]);
    const rows = f.mode === "items" ? `${f.items.map((it, i) => `<div class="item"><div class="inline"><input data-iname="${i}" value="${esc(it.name)}" placeholder="What" aria-label="Item ${i + 1}">
          <input class="short" data-iamount="${i}" inputmode="decimal" value="${esc(it.amount)}" placeholder="0,00" aria-label="Price of item ${i + 1}"><button class="link" data-idrop="${i}" aria-label="Remove item ${i + 1}">✕</button></div>
          <div class="chips">${act.map((m) => `<button class="chip sm${it.members.has(m.id) ? " on" : ""}" data-iwho="${i}:${m.id}" aria-pressed="${it.members.has(m.id)}">${esc(nameOf(g, m.id))}</button>`).join("")}</div></div>`).join("")}
        <button class="btn wide" data-a="item">Add item</button><p class="dim">Nobody marked means everybody. The rest of the total (tip, tax, delivery, or a discount) is spread in proportion.</p>`
      : act.map((m) => (f.mode === "equal" ? `<button class="line check" role="checkbox" aria-checked="${f.inn.has(m.id)}" data-in="${m.id}"><span>${esc(nameOf(g, m.id))}</span><span class="num" data-part="${m.id}"></span><i aria-hidden="true">${f.inn.has(m.id) ? "✓" : ""}</i></button>`
        : `<label class="line"><span>${esc(nameOf(g, m.id))}</span><span class="num dim" data-part="${m.id}"></span><input inputmode="decimal" data-val="${m.id}" value="${esc(f.values[m.id] ?? "")}" placeholder="${f.mode === "exact" ? "rest" : "0"}"></label>`)).join("")
        + (f.mode === "exact" ? `<p class="dim">Leave somebody empty and they get what is left.</p>` : "");
    const savable = f.mode === "percent" || f.mode === "shares" || (f.mode === "equal" && f.inn.size < activeOf(g).length);
    return `<div class="panel"><div class="seg" role="radiogroup" aria-label="How to split">${MODES.map(([k, n]) => `<button role="radio" aria-checked="${k === f.mode}" class="${k === f.mode ? "on" : ""}" data-mode="${k}">${n}</button>`).join("")}</div>
      ${g.presets.length ? `<div class="chips">${g.presets.map((p) => `<button class="chip" data-preset="${p.id}">${esc(p.name)}</button>`).join("")}</div>` : ""}
      ${rows}${savable ? `<div class="spread"><button class="link" data-a="preset">Save this split</button><button class="link" data-a="default">Always split like this</button></div>` : ""}</div>`;
  };

  const pastText = () => (!opts.rule && f.day < isoDay() ? "Also adds the payments since that day." : "");
  const html = () => {
    const c = cat(f.category || fallback);
    return `<div class="sheet-head"><button class="link" data-x>Cancel</button><h1>${change ? "Change" : sub ? "Add subscription" : f.kind === "income" ? "Add income" : "Add expense"}</h1><button class="btn gold" data-a="save">Save</button></div>
    ${!change && spaces.length > 1 ? `<div class="chips scroll" role="radiogroup" aria-label="Space">${spaces.map((x) => `<button role="radio" aria-checked="${x.id === g.id}" class="chip${x.id === g.id ? " on" : ""}" data-space="${x.id}">${esc(x.emoji)} ${esc(x.name)}</button>`).join("")}</div>` : ""}
    <div class="amount-row"><input id="x-amount" class="amount" inputmode="decimal" placeholder="0,00" value="${esc(f.amount)}" aria-label="Amount" autocomplete="off">
      <select id="x-cur" aria-label="Currency">${currencyOptions(f.cur)}</select></div>
    ${f.cur !== g.currency ? `<div class="fx"><p id="x-fx" class="dim"></p>${sub ? "" : `<label class="line"><span>Charged by the bank, ${g.currency}</span><input id="x-charged" inputmode="decimal" value="${esc(f.charged)}" placeholder="optional"></label>`}</div>` : ""}
    <input id="x-title" value="${esc(f.title)}" placeholder="What for? ${sub ? "Netflix, rent" : f.kind === "income" ? "Refund, salary" : "Dinner, fuel"}" aria-label="What for" maxlength="120" autocomplete="off" enterkeyhint="done">
    <div class="chips scroll hints" id="x-hints"></div>
    ${personal() ? "" : `<p class="sentence">${f.kind === "income" ? "Received by" : "Paid by"} <button data-panel="pay" aria-expanded="${f.panel === "pay"}">${esc(payerText())}</button> and split <button data-panel="split" aria-expanded="${f.panel === "split"}">${esc(splitText(g, splitBody(), true))}</button></p>
      <p id="x-result" class="result dim" aria-live="polite"></p>
      ${f.panel === "pay" ? payPanel() : f.panel === "split" ? splitPanel() : ""}`}
    ${sub ? `<div class="two">${repeatField()}<label class="field">Next payment<input id="x-day" type="date" value="${f.day}"></label></div>
      <p id="x-past" class="dim small">${pastText()}</p>
      <div class="two"><label class="field">Category${category(c)}</label>${untilField()}</div>
      ${opts.rule ? `<p class="dim small">Counts from the next payment on. What was already added stays as it is.</p>` : ""}`
      : `<div class="two what">${category(c)}<input id="x-day" type="date" value="${f.day}" aria-label="Date"></div>`}
    ${sub ? "" : f.more ? `<label class="field">Note<input id="x-note" value="${esc(f.note)}" maxlength="1000"></label>
      <div class="seg" role="radiogroup" aria-label="Type"><button role="radio" aria-checked="${f.kind === "expense"}" class="${f.kind === "expense" ? "on" : ""}" data-kind="expense">Expense</button><button role="radio" aria-checked="${f.kind === "income"}" class="${f.kind === "income" ? "on" : ""}" data-kind="income">Income or refund</button></div>
      ${opts.edit ? "" : `<div class="two">${repeatField()}${f.repeat ? untilField() : ""}</div>`}
      <label class="btn wide file">${f.files.length ? `${f.files.length} photo${f.files.length > 1 ? "s" : ""} attached` : "Add a photo of the receipt"}<input id="x-file" type="file" accept="image/*,application/pdf" multiple></label>`
      : `<button class="link" data-a="more">${opts.edit ? "Note, type, receipt" : "Note, receipt, repeat, income"}</button>`}
    ${opts.edit?.recurring_id ? `<label class="line check-in"><input type="checkbox" id="x-future" ${f.future ? "checked" : ""}><span>Also change the next ones</span></label>` : ""}`;
  };

  const refresh = () => {   // cheap updates while typing
    const el = $("#x-result");
    const s = share();
    document.querySelectorAll("[data-part]").forEach((x) => { const v = s?.parts?.[x.dataset.part]; x.textContent = v ? money(v, f.cur) : ""; });
    if (el) {
      el.classList.toggle("neg", !!s?.error);
      if (!s || (!s.error && f.panel === "split" && f.mode !== "items")) el.textContent = "";   // the panel shows it
      else if (s.error) el.textContent = s.error;
      else {
        const parts = Object.entries(s.parts), same = new Set(parts.map(([, v]) => v)).size === 1;
        el.textContent = same && parts.length > 1 ? `${money(parts[0][1], f.cur)} each` : parts.map(([m, v]) => `${nameOf(g, Number(m))} ${money(v, f.cur)}`).join(", ");
      }
    }
    const fx = $("#x-fx");
    if (fx) {
      const t = total(), ch = parseMoney(f.charged, g.currency);
      const scale = 10 ** (decimalsOf(g.currency) - decimalsOf(f.cur));
      fx.textContent = ch && t ? `1 ${f.cur} = ${(ch / (t * scale)).toFixed(4).replace(".", ",")} ${g.currency}`
        : f.rate ? `${t ? `${money(Math.round(t * f.rate.rate * scale), g.currency)} at ` : ""}1 ${f.cur} = ${f.rate.rate.toFixed(4).replace(".", ",")} ${g.currency} (${dayLabel(f.rate.rate_day)})`
          : f.rateError || "Looking up the rate…";
    }
  };
  const hints = (typing = false) => {
    const el = $("#x-hints");
    if (!el) return;
    const t = bare(f.title);
    const m = opts.edit || sub ? [] : titlesCache.filter((x) => (t ? bare(x.title).includes(t) && bare(x.title) !== t : true)).slice(0, 6);
    el.classList.toggle("keep", typing && titlesCache.length > 0);   // same height with or without matches: nothing jumps while typing
    el.innerHTML = m.map((x) => `<button class="chip sm" data-title="${esc(x.title)}">${esc(cat(x.category).emoji)} ${esc(x.title)}</button>`).join("");
  };
  const lookup = async () => {
    f.rate = null; f.rateError = null;
    if (f.cur === g.currency) return;
    const want = `${f.day}${f.cur}`;
    try { const r = await api(`fx?day=${f.day}&base=${f.cur}&quote=${g.currency}`); if (want === `${f.day}${f.cur}`) f.rate = r; } catch (e) { f.rateError = e.network ? "The rate is added when it is sent" : e.message; }
    refresh();
  };
  let body;
  const draw = (focus) => {
    const top = body?.scrollTop || 0;
    if (!body) body = Sheet.open("", click);
    body.innerHTML = html();
    body.setAttribute("aria-label", "Expense");
    body.scrollTop = top;
    refresh(); hints();
    if (focus) $(focus, body)?.focus();
  };
  const autoCat = () => {
    if (f.picked) return;
    const c = guessCategory(f.title, titlesCache) || fallback;
    if (c !== f.category) { f.category = c; const el = $("#x-cat"); if (el) el.value = c; }
  };

  async function save(btn) {
    const amount = total();
    if (!amount) { $("#x-amount").focus(); return toast("Type the amount"); }
    const s = personal() ? { parts: 1 } : share();
    if (s.error) { f.panel = "split"; draw(); return toast(s.error); }
    let paid = [{ member_id: personal() ? g.me : f.payer }];
    if (f.multi && !personal()) {
      paid = Object.entries(f.multi).map(([m, v]) => ({ member_id: Number(m), amount: parseMoney(v, f.cur) })).filter((p) => p.amount);
      const sum = paid.reduce((x, p) => x + p.amount, 0);
      if (sum !== amount) { f.panel = "pay"; draw(); return toast(`What each person paid adds up to ${money(sum, f.cur)}, not ${money(amount, f.cur)}`); }
    }
    const b = { kind: f.kind, title: f.title.trim() || cat(f.category || fallback).name, note: f.note, category: f.category || fallback, day: f.day || isoDay(),
      amount, currency: f.cur, paid, split: personal() ? { mode: "equal", members: [g.me] } : splitBody() };
    if (f.cur !== g.currency) { const ch = parseMoney(f.charged, g.currency); if (ch) b.base_amount = ch; else if (opts.edit?.rate && opts.edit.currency === f.cur && opts.edit.day === f.day && !opts.edit.base_typed) b.rate = opts.edit.rate; }
    if (opts.rule?.template.rate && opts.rule.template.currency === f.cur) b.rate = opts.rule.template.rate;
    if (!opts.edit) {
      b.key = f.key;
      if (f.repeat) b.repeat = { unit: f.repeat.replace(/\d/, ""), every: Number(f.repeat.replace(/\D/g, "")) || 1, end_day: f.until || null };
    }
    btn.disabled = true;
    if (sub) {
      try {
        const path = `groups/${g.id}/recurring`;
        const r = await api(opts.rule ? `${path}/${opts.rule.id}` : path, { method: opts.rule ? "PUT" : "POST", body: b });
        Sheet.close();
        toast(opts.rule ? "Saved" : "Added", opts.rule ? null : { label: "Undo", run: () => api(`${path}/${r.id}?payments=true`, { method: "DELETE" }).then(() => route()).catch(fail) });
        return route();
      } catch (e) { btn.disabled = false; return fail(e); }
    }
    try {
      const e = opts.edit ? await api(`expenses/${opts.edit.id}${f.future ? "?future=true" : ""}`, { method: "PUT", body: b })
        : await api(`groups/${g.id}/expenses`, { method: "POST", body: b });
      if (opts.key) Outbox.remove(opts.key);
      let lost = 0;
      for (const file of f.files) { try { await api(`expenses/${e.id}/receipts`, { method: "POST", raw: await shrink(file) }); } catch (x) { lost += 1; console.warn(x); } }
      store.set("lastGroup", g.id);
      Sheet.close();
      toast(lost ? "Saved, but the photo did not go through. Add it again from the expense." : "Saved", opts.edit || lost ? null
        : { label: "Undo", run: () => api(`expenses/${e.id}`, { method: "DELETE" }).then(() => route()).catch(fail) });
      route();
    } catch (e) {
      btn.disabled = false;
      if (!e.network || opts.edit) return fail(e);
      Outbox.put({ user: S.user, gid: g.id, body: b });
      Sheet.close();
      toast(f.files.length ? "No connection. Saved on this phone without the photo" : "No connection. Saved on this phone, sent later");
      route();
    }
  }
  function click(b) {
    const d = b.dataset;
    if (d.a === "save") return save(b);
    if (!d.title) f.dirty = true;
    if (d.space) { g = groupById(d.space); f.panel = null; reset(); lookup(); return draw(); }
    if (d.panel) { f.panel = f.panel === d.panel ? null : d.panel; return draw(); }
    if (d.payer) { if (d.payer === "multi") f.multi ??= {}; else { f.multi = null; f.payer = Number(d.payer); f.panel = null; } return draw(); }
    if (d.mode) {
      if (d.mode === "items" && !f.items.length) f.items = [{ name: "", amount: "", members: new Set() }];
      f.mode = d.mode; f.values = {}; if (d.mode !== "equal") f.inn = new Set(activeOf(g).map((m) => m.id));
      return draw();
    }
    if (d.in) { const id = Number(d.in); if (f.inn.has(id)) { if (f.inn.size > 1) f.inn.delete(id); } else f.inn.add(id); return draw(); }
    if (d.iwho) { const [i, m] = d.iwho.split(":").map(Number), w = f.items[i].members; if (w.has(m)) w.delete(m); else w.add(m); return draw(); }
    if (d.idrop) { f.items.splice(Number(d.idrop), 1); return draw(); }
    if (d.preset) { setSplit(g.presets.find((p) => p.id === Number(d.preset)).split); return draw(); }
    if (d.kind) { f.kind = d.kind; return draw(); }
    if (d.title) {
      const t = titlesCache.find((x) => x.title === d.title);
      f.title = d.title; if (t) { f.category = t.category; f.picked = true; } f.dirty = true;
      return draw();
    }
    if (d.a === "item") { f.items.push({ name: "", amount: "", members: new Set() }); return draw(`[data-iname="${f.items.length - 1}"]`); }
    if (d.a === "more") { f.more = true; return draw(); }
    if (d.a === "preset") {
      const name = prompt("Name of this split", "By income");
      if (name?.trim()) api(`groups/${g.id}/presets`, { method: "POST", body: { name: name.trim(), split: splitBody() } }).then((x) => { g.presets = x.presets; toast("Saved"); draw(); }).catch(fail);
    }
    if (d.a === "default") api(`groups/${g.id}`, { method: "PATCH", body: { default_split: splitBody() } }).then((x) => { g.default_split = x.default_split; toast(`New expenses in ${g.name} start with this split`); }).catch(fail);
  }
  draw();
  body.addEventListener("input", (ev) => {
    const t = ev.target, d = t.dataset;
    f.dirty = true;
    if (t.id === "x-amount") f.amount = t.value;
    if (t.id === "x-title") { f.title = t.value; autoCat(); hints(!opts.edit && !sub); }
    if (t.id === "x-note") f.note = t.value;
    if (t.id === "x-charged") f.charged = t.value;
    if (d.val) f.values[d.val] = t.value;
    if (d.multi) f.multi[d.multi] = t.value;
    if (d.iname) f.items[d.iname].name = t.value;
    if (d.iamount) f.items[d.iamount].amount = t.value;
    refresh();
  });
  body.addEventListener("change", (ev) => {
    const t = ev.target;
    if (t.id === "x-cur") { f.cur = t.value; f.charged = ""; draw(); lookup(); }
    if (t.id === "x-cat") { f.category = t.value; f.picked = true; }
    if (t.id === "x-day" && t.value) { f.day = t.value; if (sub) $("#x-past").textContent = pastText(); lookup(); }
    if (t.id === "x-rep") { f.repeat = t.value; draw(); }
    if (t.id === "x-until") f.until = t.value;
    if (t.id === "x-future") f.future = t.checked;
    if (t.id === "x-file") { f.files = [...t.files]; draw(); }
  });
  body.addEventListener("keydown", (ev) => { if (ev.key === "Enter" && ev.target.matches("input:not([type=file])")) { ev.preventDefault(); ev.target.blur(); hints(); } });
  Sheet.guard = () => !f.dirty || !(f.amount || f.title) || confirm("Leave without saving?");
  lookup();
  if (!src) $("#x-amount").focus({ preventScroll: true });   // the sheet moves above the keyboard by itself
}

// Phone photos are 3 to 8 MB: 1800 px JPEG keeps a receipt readable in about 300 KB
async function shrink(file) {
  if (!file.type.startsWith("image/")) return file;
  try {
    const img = await createImageBitmap(file, { imageOrientation: "from-image" });
    const k = Math.min(1, 1800 / Math.max(img.width, img.height));
    const c = Object.assign(document.createElement("canvas"), { width: Math.round(img.width * k), height: Math.round(img.height * k) });
    c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
    return await new Promise((ok) => c.toBlob((b) => ok(b || file), "image/jpeg", 0.82));
  } catch { return file; }
}

// ---------- details ----------
async function detailSheet(id, g) {
  let e, ev;
  try { [e, ev] = await Promise.all([api(`expenses/${id}`), api(`groups/${g.id}/events?expense_id=${id}`).catch(() => [])]); } catch (x) { return fail(x); }
  const inc = e.kind === "income", tr = e.kind === "transfer", c = g.currency;
  const people = e.entries.filter((x) => x.owed);
  const draw = () => {
    const body = Sheet.open(`${sheetHead(tr ? "Payment" : e.title, tr ? "" : `<button class="link" data-a="edit">Edit</button>`)}
      <p class="figure">${money(e.amount, e.currency)}</p>
      <p class="dim center">${tr ? "" : `${esc(cat(e.category).emoji)} ${esc(cat(e.category).name)}, `}${dayLabel(e.day)}${e.currency !== c ? `<br>${money(e.base_amount, c)} at ${e.rate.toFixed(4).replace(".", ",")}${e.base_typed ? ", as charged by the bank" : ""}` : ""}</p>
      ${e.note ? `<p>${esc(e.note)}</p>` : ""}
      ${g.kind === "personal" ? "" : `<h2>${inc ? "Received by" : "Paid by"}</h2>${e.entries.filter((x) => x.paid).map((x) => leader(esc(nameOf(g, x.member_id)), money(x.paid, c))).join("")}
        <h2>${tr ? "To" : inc ? "Shared with" : "For"}</h2>${people.map((x) => leader(esc(nameOf(g, x.member_id)), money(x.owed, c))).join("")}`}
      ${e.split.items.length ? `<h2>Items</h2>${e.split.items.map((i) => leader(`${esc(i.name || "Item")} <span class="dim">${esc(i.members.length ? list(i.members.map((m) => nameOf(g, m))) : "everybody")}</span>`, money(i.amount, e.currency))).join("")}` : ""}
      ${e.receipts.length ? `<h2>Receipts</h2><div class="thumbs">${e.receipts.map((r, i) => `<span><a href="${urlFor(`receipts/${r.id}`)}" target="_blank" rel="noopener" aria-label="Open receipt ${i + 1}">${r.mime === "application/pdf" ? "PDF" : `<img src="${urlFor(`receipts/${r.id}`)}" alt="Receipt ${i + 1}">`}</a><button class="link" data-rdrop="${r.id}" aria-label="Remove receipt ${i + 1}">Remove</button></span>`).join("")}</div>` : ""}
      ${tr ? "" : `<label class="btn wide file">Add a photo of the receipt<input id="d-file" type="file" accept="image/*,application/pdf"></label>`}
      <p class="dim small">${ev.slice(0, 4).map((x) => `${esc(x.user === S.user ? "You" : x.user || "Repeating")} ${EVENT[x.action]} it, ${when(x.at)}${x.detail && x.action === "update" ? ` (${esc(x.detail)})` : ""}`).join("<br>")}</p>
      <button class="btn wide danger" data-a="delete">Delete</button>`, async (b) => {
      try {
        if (b.dataset.a === "edit") { Sheet.close(); return expenseSheet({ edit: e }); }
        if (b.dataset.rdrop && confirm("Remove this receipt?")) { e = await api(`receipts/${b.dataset.rdrop}`, { method: "DELETE" }); draw(); }
        if (b.dataset.a === "delete") {
          await api(`expenses/${e.id}`, { method: "DELETE" });
          Sheet.close(); route();
          toast("Deleted", { label: "Undo", run: () => api(`expenses/${e.id}/restore`, { method: "POST" }).then(() => route()).catch(fail) });
        }
      } catch (x) { fail(x); }
    });
    const file = $("#d-file", body);
    if (file) file.onchange = async () => {
      toast("Sending the photo");
      try { e = await api(`expenses/${e.id}/receipts`, { method: "POST", raw: await shrink(file.files[0]) }); draw(); toast("Photo added"); } catch (x) { fail(x); }
    };
  };
  draw();
}
