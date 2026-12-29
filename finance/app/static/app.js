"use strict";
// Router, tabs, choosing who you are, and the Me page. Loaded last.

function viewWho() {
  $("#tabs").classList.add("hidden");
  view.innerHTML = `<div class="who"><h1>Who are you?</h1>${S.config.users.map((u) => `<button class="btn big wide" data-who="${esc(u)}">${esc(u)}</button>`).join("")}</div>`;
  view.onclick = (ev) => { const b = ev.target.closest("[data-who]"); if (b) { S.user = b.dataset.who; store.set("user", S.user); start(); } };
}

async function viewMe() {
  const c = S.config;
  view.innerHTML = `<h1>${esc(S.user)}</h1>
    <div class="rows"><a class="space" href="#/me/categories"><span class="grow"><b>Categories</b><span class="dim">Add your own, rename or hide</span></span></a>
      <a class="space" href="#/me/deleted"><span class="grow"><b>Deleted expenses</b><span class="dim">Bring one back</span></span></a>
      <a class="space" href="${urlFor("export.json")}" download><span class="grow"><b>Download everything</b><span class="dim">One JSON file with all you can see</span></span></a></div>
    <h2>This phone</h2>
    <p>${c.you ? `You are signed in as ${esc(c.you)} by ${location.protocol === "https:" ? "Tailscale" : "Home Assistant"}. Your personal space is closed to everybody else.` : "The app takes your word for who you are. To close your personal space for real, fill in “logins” in the add-on options."}</p>
    ${!location.pathname.includes("ingress") && location.protocol !== "https:" && c.https_url ? `<p>Open <a class="inline-link" href="${esc(c.https_url)}">${esc(c.https_url)}</a> instead: it also works offline.</p>` : ""}
    ${c.you ? "" : `<button class="btn" data-a="switch">I am somebody else</button>`}
    <div class="foot"><a class="inline-link" href="#/me/guide">How to use</a><a class="inline-link" href="api/docs" target="_blank" rel="noopener">API documentation</a><span class="dim">Version ${esc(c.version)}</span></div>`;
  view.onclick = (ev) => { if (ev.target.closest("[data-a=switch]")) { S.user = null; S.groups = []; store.set("user", null); viewWho(); } };
}
async function viewCategories() {
  S.cats = await api("categories");
  view.innerHTML = `<div class="top"><a class="link" href="#/me">‹ Me</a></div><h1>Categories</h1>
    <form class="inline" id="nc"><input id="nc-e" class="tiny" value="💶" maxlength="8" aria-label="Icon"><input id="nc-n" placeholder="New category" maxlength="30" aria-label="Name" autocomplete="off"><button class="btn">Add</button></form>
    <div class="rows">${S.cats.map((c) => `<div class="pay"><span class="grow"><b class="${c.hidden ? "dim" : ""}">${esc(c.emoji)} ${esc(c.name)}</b></span>
      <button class="link" data-ren="${c.id}" aria-label="Rename ${esc(c.name)}">Rename</button>${c.id === "other" ? "" : `<button class="link" data-hide="${c.id}" aria-label="${c.hidden ? "Show" : "Hide"} ${esc(c.name)}">${c.hidden ? "Show" : "Hide"}</button>`}</div>`).join("")}</div>`;
  const patch = (id, body) => api(`categories/${id}`, { method: "PATCH", body }).then(() => route()).catch(fail);
  $("#nc").onsubmit = (ev) => { ev.preventDefault(); const name = $("#nc-n").value.trim(); if (name) api("categories", { method: "POST", body: { name, emoji: $("#nc-e").value.trim() || "💶" } }).then(() => route()).catch(fail); };
  view.onclick = (ev) => {
    const b = ev.target.closest("button");
    if (b?.dataset.ren) { const n = prompt("New name", cat(b.dataset.ren).name); if (n?.trim()) patch(b.dataset.ren, { name: n.trim() }); }
    if (b?.dataset.hide) patch(b.dataset.hide, { hidden: !cat(b.dataset.hide).hidden });
  };
}
async function viewDeleted() {
  const [r] = await Promise.all([api("expenses?deleted=true&limit=200"), loadGroups()]);
  view.innerHTML = `<div class="top"><a class="link" href="#/me">‹ Me</a></div><h1>Deleted</h1>${r.total ? `<div class="rows">${r.expenses.map((e) => { const g = groupById(e.group_id); return `<div class="pay"><span class="grow"><b>${esc(e.title)}, ${money(e.amount, e.currency)}</b>
    <span class="dim">${dayLabel(e.day)}, ${esc(g?.name || "")}</span></span><button class="link" data-back="${e.id}" aria-label="Bring back ${esc(e.title)}">Bring back</button></div>`; }).join("")}</div>` : `<p class="dim">Nothing here.</p>`}`;
  view.onclick = (ev) => { const b = ev.target.closest("[data-back]"); if (b) api(`expenses/${b.dataset.back}/restore`, { method: "POST" }).then(() => { toast("Back"); route(); }).catch(fail); };
}

// ---------- router: tabs keep their page and scroll; tapping the tab you are on goes to its start ----------
const tabOf = (hash) => ({ stats: "stats", search: "search", me: "me" }[(hash || "").split("/")[1]] || "home");
const Tabs = { cur: location.hash || "#/", state: {} };
// One page at a time: on a slow connection an older page must not land on top of the one tapped after it
let routing = null, again = false;
function route() {
  if (routing) { again = true; return routing; }
  routing = (async () => { try { do { again = false; await render(); } while (again); } finally { routing = null; } })();
  return routing;
}
async function render() {
  const [, page = "", a, b] = (location.hash || "#/").split("/");
  view.onclick = view.onchange = view.oninput = null;
  $("#tabs").classList.remove("hidden");
  document.querySelectorAll("#tabs a").forEach((x) => { const on = x.dataset.tab === tabOf(location.hash); x.classList.toggle("on", on); if (on) x.setAttribute("aria-current", "page"); else x.removeAttribute("aria-current"); });
  try {
    if (page === "g") {
      if (b === "settings") await viewSpaceSettings(a); else if (b === "history") await viewHistory(a); else await viewSpace(a, b);
    } else if (page === "stats") await (a === "fixed" ? viewFixed() : viewSpending(a));
    else if (page === "search") await viewSearch(a, b);
    else if (page === "me") await (a === "categories" ? viewCategories() : a === "deleted" ? viewDeleted() : a === "guide" ? viewGuide() : viewMe());
    else await viewHome();
  } catch (e) {
    console.error(e);
    if (again) return;
    view.innerHTML = e.message === "Not found" ? `<h1>Not here</h1><p class="dim">This space does not exist, or you are not in it.</p><a class="btn" href="#/">Home</a>`
      : `<h1>Can't reach the Pi</h1><p class="dim">${esc(e.message)}. Check that Tailscale is on.</p><button class="btn gold" onclick="route()">Try again</button>${pendingRows()}`;
  }
}
let restoreY = 0;
window.addEventListener("hashchange", async () => {
  Tabs.state[tabOf(Tabs.cur)] = { hash: Tabs.cur, y: scroller.scrollTop };
  Tabs.cur = location.hash || "#/";
  if (!$("#sheet").classList.contains("hidden")) Sheet.close();
  hideToast();
  const y = restoreY;
  restoreY = 0;
  await route();
  scroller.scrollTo(0, y);
});
$("#tabs").addEventListener("click", (ev) => {
  const t = ev.target.closest("a[data-tab]");
  if (!t) return;
  ev.preventDefault();
  const root = t.getAttribute("href"), tab = t.dataset.tab;
  if (tabOf(location.hash) === tab) {
    if ((location.hash || "#/") === root) scroller.scrollTo({ top: 0, behavior: "smooth" }); else location.hash = root;
    return;
  }
  const st = Tabs.state[tab];
  restoreY = st?.y || 0;
  location.hash = st?.hash || root;
});
$("#add").onclick = () => {
  const m = (location.hash || "").match(/^#\/g\/(\d+)/);
  const g = m && groupById(m[1]);
  expenseSheet({ gid: g && !g.archived_at ? g.id : undefined });
};

async function start() {
  try {
    S.user = S.user || "-";
    const res = await fetch("api/config");
    if (res.ok) { S.config = await res.json(); store.set("config", S.config); }
  } catch { /* offline: use the last known one */ }
  S.config = S.config || store.get("config");
  if (!S.config) { view.innerHTML = `<h1>Can't reach the Pi</h1><p class="dim">Check that Tailscale is on.</p><button class="btn gold" onclick="location.reload()">Try again</button>`; return; }
  const saved = store.get("user");
  S.user = S.config.you || (S.config.users.includes(saved) ? saved : null);
  if (!S.user) return viewWho();
  // Every page can count on knowing all the spaces and categories
  const [cats] = await Promise.all([api("categories").catch(() => null), loadGroups().catch(() => null)]);
  if (cats) store.set("cats", cats);
  S.cats = cats || store.get("cats", []);
  await route();
  Offline.show();
  Outbox.flush();
}
if ("serviceWorker" in navigator && window.isSecureContext && !location.pathname.includes("ingress")) {
  navigator.serviceWorker.register("sw.js").catch((e) => console.warn("No offline mode", e));
}
start();
