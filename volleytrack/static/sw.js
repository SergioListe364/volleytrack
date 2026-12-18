// Service worker: permite instalar VolleyTrack como app y abrir la interfaz
// aunque el servidor tarde en arrancar. Los datos (/api) van siempre a la red.
const CACHE = "volleytrack-v6";
const SHELL = ["/", "/index.html", "/app.css", "/report.css", "/report.js", "/js/main.js", "/js/util.js",
  "/js/views.js", "/js/match.js", "/js/court.js", "/js/live.js", "/icons/icon-192.png", "/manifest.webmanifest"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/informes/") || url.pathname.startsWith("/clips/")) return;
  // red primero (siempre la última versión), caché si no hay conexión
  e.respondWith(
    fetch(e.request).then((res) => {
      const copy = res.clone();
      if (res.ok) caches.open(CACHE).then((c) => c.put(e.request, copy));
      return res;
    }).catch(() => caches.match(e.request).then((r) => r || caches.match("/")))
  );
});
