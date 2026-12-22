"use strict";
/* Yumodi service worker. It keeps the app's own files and public data (recipes catalogue, survey prices, market
   prices, dish pictures) so the app opens without a network. It never keeps anything personal: logins, the person's
   data, orders, payments and admin pages always go to the server, and so does every POST, PUT, PATCH and DELETE.
   Change VERSION whenever app.js, market.js, shop.js or style.css change, so phones get the update prompt. */
const VERSION = "yumodi-2026-12-22-meals1";
const SHELL = ["/app", "/static/app.js", "/static/market.js", "/static/shop.js", "/static/style.css", "/static/font.woff2", "/static/icon.svg",
  "/static/offline.html", "/static/icons/icon-192.png", "/manifest.webmanifest"];
const PUBLIC = [/^\/catalog$/, /^\/prices$/, /^\/market\/(markets|today)$/, /^\/photos\//, /^\/static\//]; // a seller's own price page is always fresh

self.addEventListener("install", e => e.waitUntil(caches.open(VERSION).then(c => c.addAll(SHELL))));
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== VERSION).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("message", e => { if (e.data === "update") self.skipWaiting(); }); // the person tapped Update

/* Stale-while-revalidate: answer from the cache at once, and refresh the cache from the network behind it. */
async function fresh(req) {
  const cache = await caches.open(VERSION), old = await cache.match(req);
  const net = fetch(req).then(r => { if (r.ok) cache.put(req, r.clone()); return r; }).catch(() => old);
  return old || net;
}

self.addEventListener("fetch", e => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return; // network only
  if (PUBLIC.some(p => p.test(url.pathname))) return e.respondWith(fresh(req)); // the same for everyone, login or not
  if (req.mode === "navigate") {
    // Pages: the network first. Only the app shell is kept for offline use, never the admin page.
    e.respondWith(fetch(req).then(r => { if (url.pathname === "/app" && r.ok) caches.open(VERSION).then(c => c.put("/app", r.clone())); return r; })
      .catch(async () => (url.pathname === "/app" && await caches.match("/app")) || caches.match("/static/offline.html")));
  }
  // Everything else (login, the person's data, orders, payments, admin) is not touched: network only.
});
