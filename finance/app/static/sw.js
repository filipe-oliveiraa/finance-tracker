// Service worker: the app opens without a connection (on a trip, abroad) and shows the last copy of each page.
// Pages and data: network first, copy when it fails (marked X-Offline). Assets: cached, their URL has the version.
// Only runs on the HTTPS address. Writes are never handled here: the outbox in core.js keeps them.
const VERSION = "__VERSION__";
const SHELL = `shell-${VERSION}`, DATA = "data-v1";
const scope = new URL(self.registration.scope).pathname;
const SKIP = /^api\/(receipts|export|openapi|docs|groups\/\d+\/export)/;

self.addEventListener("install", (ev) => {
  const files = ["split.js", "core.js", "spaces.js", "expense.js", "stats.js", "subs.js", "guide.js", "app.js", "style.css"].map((f) => `static/${f}?v=1`);
  ev.waitUntil(caches.open(SHELL).then((c) => c.addAll(["./", ...files])).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (ev) => {
  ev.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== SHELL && k !== DATA).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

async function networkFirst(req, name, key) {
  const cache = await caches.open(name);
  try {
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), 8000);
    const res = await fetch(req, { signal: ctl.signal });
    clearTimeout(t);
    if (res.ok) cache.put(key, res.clone());
    return res;
  } catch (e) {
    const hit = await cache.match(key);
    if (!hit) throw e;
    const h = new Headers(hit.headers);
    h.set("X-Offline", "1");
    return new Response(await hit.blob(), { status: 200, headers: h });
  }
}
self.addEventListener("fetch", (ev) => {
  const url = new URL(ev.request.url);
  if (ev.request.method !== "GET" || url.origin !== location.origin || !url.pathname.startsWith(scope)) return;
  const path = url.pathname.slice(scope.length);
  if (path === "") ev.respondWith(networkFirst(ev.request, SHELL, "./"));
  else if (path.startsWith("static/")) {
    ev.respondWith(caches.match(ev.request).then((hit) => hit || fetch(ev.request).then(async (res) => {
      if (res.ok && url.search) (await caches.open(SHELL)).put(ev.request, res.clone());
      return res;
    })));
  } else if (path.startsWith("api/") && !SKIP.test(path)) ev.respondWith(networkFirst(ev.request, DATA, ev.request.url));
});
