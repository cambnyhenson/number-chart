// Minimal service worker: makes the app installable, and keeps the app shell
// available if the connection to the server blips. Charts always come from the server.
const CACHE = "nc-shell-v2";
const SHELL = ["/", "/index.html", "/style.css", "/app.js", "/theory.js", "/rhythm.js", "/vendor/vexflow-bravura.js", "/icon.svg"];

self.addEventListener("install", e => e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname.startsWith("/api/")) return;
  e.respondWith(fetch(e.request).then(r => {
    const copy = r.clone();
    caches.open(CACHE).then(c => c.put(e.request, copy));
    return r;
  }).catch(() => caches.match(e.request)));
});
