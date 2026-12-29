"use strict";
// Finance Tracker frontend: shared helpers. Vanilla JS, no build step, no network dependencies.
// Relative URLs everywhere so it works on its own address and under Home Assistant ingress.

const $ = (s, el = document) => el.querySelector(s);
const view = $("#view");
const S = { user: null, config: null, cats: [], groups: [] };
const store = {
  get(k, d = null) { try { const v = JSON.parse(localStorage.getItem(`fin.${k}`)); return v ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(`fin.${k}`, JSON.stringify(v)); } catch { /* private mode or full */ } },
};

// ---------- server ----------
const urlFor = (path) => `api/${path}${path.includes("?") ? "&" : "?"}user=${encodeURIComponent(S.user)}`;
async function api(path, { method = "GET", body, raw } = {}) {
  let res;
  try {
    res = await fetch(urlFor(path), { method, body: raw || (body ? JSON.stringify(body) : undefined),
      headers: body ? { "Content-Type": "application/json" } : {} });
  } catch {
    throw Object.assign(new Error("No connection"), { network: true });
  }
  if (method === "GET") Offline.set(res.headers.get("X-Offline") === "1");
  if (!res.ok) {
    // A proxy in between answers 502-504 when the Pi is off: same as no connection, so nothing typed is lost
    if (res.status >= 502 && res.status <= 504) throw Object.assign(new Error("The Pi is not answering"), { network: true });
    let msg = `Error ${res.status}`;
    try {
      const d = (await res.json()).detail;
      msg = typeof d === "string" ? d : (d?.[0]?.msg || msg);
    } catch { /* not json */ }
    throw new Error(msg);
  }
  return res.json();
}
async function loadGroups() { S.groups = await api("groups"); return S.groups; }
const groupById = (id) => S.groups.find((g) => g.id === Number(id));

// ---------- formatting ----------
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmts = {};
function money(minor, cur = "EUR") {
  const d = decimalsOf(cur);
  fmts[cur] ??= new Intl.NumberFormat("pt-PT", { style: "currency", currency: cur, minimumFractionDigits: d, maximumFractionDigits: d });
  return fmts[cur].format(minor / 10 ** d);
}
const rounded = (minor) => new Intl.NumberFormat("pt-PT", { maximumFractionDigits: 0 }).format(minor / 100);
const plain = (minor, cur = "EUR") => (minor / 10 ** decimalsOf(cur)).toFixed(decimalsOf(cur)).replace(".", ",");
// "12,5", "12.50", "1.234,56", "8+3,20" -> minor units; null when it is not an amount
function parseMoney(text, cur = "EUR") {
  let total = 0;
  for (let part of String(text ?? "").replace(/[\s€$£]/g, "").split("+")) {
    if (!part) continue;
    const at = Math.max(part.lastIndexOf(","), part.lastIndexOf("."));
    const seps = part.replace(/[^.,]/g, "").length;
    const cents = at >= 0 && !(part.length - at - 1 === 3 && seps >= 1);   // 1.234 is a thousand, 1,5 is not
    const whole = (cents ? part.slice(0, at) : part).replace(/[.,]/g, "");
    const frac = cents ? part.slice(at + 1) : "";
    if (!/^\d*$/.test(whole) || !/^\d*$/.test(frac) || !(whole + frac)) return null;
    total += Math.round(Number(`${whole || 0}.${frac || 0}`) * 10 ** decimalsOf(cur));
  }
  return total > 0 && total <= 1e11 ? total : null;
}
const parseNum = (v) => { const n = parseFloat(String(v ?? "").replace(",", ".")); return Number.isFinite(n) && n >= 0 ? n : null; };
const isoDay = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const asDate = (day) => new Date(`${day}T12:00:00`);
function dayLabel(day) {
  const diff = Math.round((asDate(isoDay()) - asDate(day)) / 864e5);
  if (diff === 0) return "Today";
  if (diff === 1) return "Yesterday";
  const o = { weekday: "short", day: "numeric", month: "short" };
  if (day.slice(0, 4) !== isoDay().slice(0, 4)) o.year = "numeric";
  return asDate(day).toLocaleDateString("en-GB", o);
}
const monthLabel = (m, style = "long") => asDate(`${m}-01`).toLocaleDateString("en-GB",
  { month: style, ...(m.slice(0, 4) !== isoDay().slice(0, 4) || style === "long" ? { year: "numeric" } : {}) });
const addMonths = (m, k) => { const n = Number(m.slice(0, 4)) * 12 + Number(m.slice(5, 7)) - 1 + k; return `${Math.floor(n / 12)}-${String((n % 12) + 1).padStart(2, "0")}`; };
const when = (iso) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const cat = (id) => S.cats.find((c) => c.id === id) || { id, name: "Other", emoji: "💶" };
const list = (names) => (names.length < 2 ? names.join("") : `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`);

const REPEATS = { week: "week", month: "month", year: "year" };
const repeatText = (r) => (r.every === 1 ? `Every ${REPEATS[r.unit]}` : `Every ${r.every} ${REPEATS[r.unit]}s`);

// ---------- people in a space ----------
const memberOf = (g, id) => g.members.find((m) => m.id === id) || { id, name: "?" };
const nameOf = (g, id, cap = true) => (id === g.me ? (cap ? "You" : "you") : memberOf(g, id).name);
const activeOf = (g) => g.members.filter((m) => m.active);
const myNet = (g) => memberOf(g, g.me).net || 0;
// One sentence about where a person stands in a space
function standing(g) {
  const n = myNet(g);
  if (!n) return { text: "Settled up", cls: "dim" };
  const others = g.members.filter((m) => m.id !== g.me);
  const who = others.length === 1 ? others[0].name : null;
  return n > 0 ? { text: `${who ? `${who} owes you` : "You get back"} ${money(n, g.currency)}`, cls: "pos" }
    : { text: `${who ? `You owe ${who}` : "You owe"} ${money(-n, g.currency)}`, cls: "neg" };
}

// ---------- offline: a banner, and expenses waiting to be sent ----------
const Offline = {
  on: false,
  set(v) { if (v !== this.on) { this.on = v; this.show(); } },
  show() {
    const n = Outbox.all().filter((x) => !x.error).length;
    const el = $("#note");
    el.textContent = [this.on ? "Offline, last copy" : "", n ? `${n} expense${n > 1 ? "s" : ""} to send` : ""].filter(Boolean).join(". ");
    el.classList.toggle("hidden", !el.textContent);
  },
};
// New expenses that could not reach the Pi stay on the phone and are sent later. Each has a key, so the server
// saves it once however many times it is sent. One the server refuses is kept and shown, never dropped.
const Outbox = {
  all() { return store.get("outbox", []); },
  save(v) { store.set("outbox", v); Offline.show(); },
  put(item) { this.save([...this.all().filter((x) => x.body.key !== item.body.key), item]); },
  remove(key) { this.save(this.all().filter((x) => x.body.key !== key)); },
  async flush() {
    if (this.busy || !S.user) return;
    this.busy = true;
    let sent = 0;
    try {
      for (const it of this.all().filter((x) => x.user === S.user && !x.error)) {
        try {
          await api(`groups/${it.gid}/expenses`, { method: "POST", body: it.body });
          this.remove(it.body.key); sent += 1;
        } catch (e) {
          if (e.network) break;
          this.put({ ...it, error: e.message });
        }
      }
    } finally { this.busy = false; }
    if (sent) { toast(`${sent} waiting expense${sent > 1 ? "s" : ""} sent`); if ($("#sheet").classList.contains("hidden")) route(); }
  },
};
window.addEventListener("online", () => Outbox.flush());
document.addEventListener("visibilitychange", () => { if (!document.hidden) Outbox.flush(); });
setInterval(() => { if (Outbox.all().some((x) => !x.error)) Outbox.flush(); }, 15000);

// ---------- messages and sheets ----------
function toast(msg, action) {
  const t = $("#toast");
  t.innerHTML = `<span>${esc(msg)}</span>${action ? `<button>${esc(action.label)}</button>` : ""}`;
  if (action) $("button", t).onclick = () => { t.classList.add("hidden"); action.run(); };
  t.classList.remove("hidden");
  clearTimeout(toast.t);
  toast.t = setTimeout(() => t.classList.add("hidden"), action ? 6000 : 2800);
}
const hideToast = () => $("#toast").classList.add("hidden");
function fail(e) { console.error(e); toast(e.network ? `${e.message}. Nothing was changed: try again in a moment.` : e.message); }

const Sheet = {
  open(html, onclick) {
    const sh = $("#sheet");
    hideToast();   // it would cover the buttons of the sheet
    if (sh.classList.contains("hidden")) this.back = document.activeElement;
    sh.innerHTML = `<div class="sheet-body" role="dialog" aria-modal="true" tabindex="-1">${html}</div>`;
    sh.classList.remove("hidden");
    document.body.classList.add("locked");
    const body = $(".sheet-body", sh);
    const h = $("h1, h2", body);
    if (h) body.setAttribute("aria-label", h.textContent);
    sh.onclick = (ev) => {
      if (ev.target === sh) return this.leave();
      const b = ev.target.closest("button, a");
      if (b?.hasAttribute("data-x")) return this.leave();
      if (b && onclick) onclick(b, ev);
    };
    body.focus({ preventScroll: true });
    return body;
  },
  leave() { if (!this.guard || this.guard()) this.close(); },
  close() {
    const sh = $("#sheet");
    sh.classList.add("hidden"); sh.innerHTML = ""; sh.onclick = null; this.guard = null;
    document.body.classList.remove("locked");
    this.back?.focus?.({ preventScroll: true });
  },
};
document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && !$("#sheet").classList.contains("hidden")) Sheet.leave(); });
// The keyboard covers the bottom of the page on iPhone: keep the sheet above it. --glass is the bar with the arrows and
// the tick that iOS 26 floats over the page above the keyboard (68 px), which visualViewport does not report
const IOS = !!window.CSS?.supports?.("-webkit-touch-callout", "none");
// While the page bounces under a finger, iOS 26 reports offsets below zero (WebKit 297779). Taken as they come, the
// sheet shrinks to a strip and stays there.
const keyboardHeight = (inner, v) => { const kb = Math.max(0, inner - v.height); return kb - Math.min(kb, Math.max(0, v.offsetTop)); };
if (window.visualViewport) {
  const fit = () => {
    const v = window.visualViewport, st = document.documentElement.style;
    const kb = keyboardHeight(window.innerHeight, v);
    st.setProperty("--kb", `${kb}px`);
    st.setProperty("--glass", IOS && kb > 100 ? "68px" : "0px");
  };
  window.visualViewport.addEventListener("resize", fit);
  window.visualViewport.addEventListener("scroll", fit);
  // The last event of a bounce can go missing: look again while somebody types, and when a finger leaves
  let timer = 0;
  document.addEventListener("focusin", () => {
    clearInterval(timer);
    timer = setInterval(() => { fit(); if (!document.activeElement?.matches("input, textarea")) clearInterval(timer); }, 300);
  });
  document.addEventListener("touchend", () => setTimeout(fit, 350), { passive: true });
  fit();
}

// Dragging a sheet puts the keyboard away, as in iPhone apps: what is below it comes into view. A drag that has nothing to
// scroll is stopped, or iOS moves the whole page behind the sheet instead.
{
  const sh = $("#sheet");
  let x = 0, y = 0;
  sh.addEventListener("touchstart", (ev) => { x = ev.touches[0].clientX; y = ev.touches[0].clientY; }, { passive: true });
  sh.addEventListener("touchmove", (ev) => {
    const dx = ev.touches[0].clientX - x, dy = ev.touches[0].clientY - y, on = document.activeElement;
    if (ev.touches.length > 1 || Math.abs(dy) <= Math.abs(dx)) return;   // pinching, or a row of chips
    if (Math.abs(dy) > 10 && on !== ev.target && on?.matches("input, textarea")) on.blur();
    const body = $(".sheet-body", sh);
    const room = body?.contains(ev.target) && (dy > 0 ? body.scrollTop > 0 : body.scrollTop + body.clientHeight < body.scrollHeight - 1);
    if (!room && ev.cancelable) ev.preventDefault();
  }, { passive: false });
}

// The scrolling element (see #page in style.css). iOS may leave the document itself a few pixels off after the keyboard
// or another app: put it back.
const scroller = $("#page");
const settle = () => { if (!document.hidden && !document.activeElement?.matches("input, textarea, select")) window.scrollTo(0, 0); };
document.addEventListener("visibilitychange", settle);
window.addEventListener("pageshow", settle);
document.addEventListener("focusout", () => setTimeout(settle, 300));
const sheetHead = (title, right = "") => `<div class="sheet-head"><button class="link" data-x>Close</button><h1>${esc(title)}</h1><span class="end">${right}</span></div>`;

async function shareText(text) {
  try { if (navigator.share) { await navigator.share({ text }); return; } } catch (e) { if (e.name === "AbortError") return; }
  await copyText(text);
}
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); toast("Copied"); } catch { prompt("Copy this:", text); }
}

// ---------- charts: one colour, thin bars, the number beside the bar ----------
// Rows: [{label, amount, href?}] with a bar as long as its part of the largest
function barRows(rows, cur) {
  const max = Math.max(1, ...rows.map((r) => r.amount));
  return `<div class="hbars">${rows.map((r) => {
    const inner = `<span class="hb-top"><span class="hb-name">${r.label}</span><span class="num">${money(r.amount, cur)}</span></span>
      <span class="hb-track" aria-hidden="true"><span style="width:${Math.max(0, (r.amount / max) * 100).toFixed(1)}%"></span></span>`;
    return r.href ? `<a class="hb" href="${r.href}">${inner}</a>` : `<div class="hb">${inner}</div>`;
  }).join("")}</div>`;
}
// One column per month; the chosen one is strong and carries its number. Tap a column to go to that month.
function monthColumns(months, on, cur, tappable = true) {
  const max = Math.max(1, ...months.map((m) => m.amount));
  return `<div class="cols">${months.map((m) => {
    const sel = m.month === on;
    const inner = `<span class="col-v">${sel && m.amount ? rounded(m.amount) : ""}</span>
      <span class="col-bar" style="height:${m.amount > 0 ? Math.max(2, (m.amount / max) * 88) : 0}px"></span>
      <span class="col-m">${asDate(`${m.month}-01`).toLocaleDateString("en-GB", { month: "narrow" })}</span>`;
    const name = `${monthLabel(m.month)}: ${money(m.amount, cur)}`;
    return tappable ? `<button class="col${sel ? " on" : ""}" data-month="${m.month}" aria-label="${name}" aria-pressed="${sel}">${inner}</button>`
      : `<div class="col${sel ? " on" : ""}" title="${name}" role="img" aria-label="${name}">${inner}</div>`;
  }).join("")}</div>`;
}
const leader = (label, value, cls = "") => `<div class="leader ${cls}"><span>${label}</span><i aria-hidden="true"></i><span class="num">${value}</span></div>`;
