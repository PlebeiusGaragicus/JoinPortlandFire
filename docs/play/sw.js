/* Portland Fire Station 9 & FMA 09 — Native Three.js Browser Simulator Service Worker
 *
 * Caching policy:
 *   - NETWORK-FIRST for index.html, src/*.js, data/sim_runtime_web.json, assets/manifest.json
 *     so updates deploy immediately without stale scripts or mismatched manifests.
 *   - CACHE-FIRST for immutable CDN libraries (Three.js, Draco decoders) and versioned GLB models.
 *   - Automatic purge of all legacy runtime caches on activate.
 */

"use strict";

const SHELL_VERSION = "station9-shell-v16-r10";
const SHELL_CACHE = SHELL_VERSION;
// Permanent GLB asset vault cache: NEVER deleted on UI/code updates so downloaded models persist across visits!
const ASSET_CACHE = "station9-glb-vault-v1";
const ACTIVE_CACHES = [SHELL_CACHE, ASSET_CACHE];

const SHELL_PRECACHE = [
  "./index.html",
  "./manifest.webmanifest",
  "./src/asset_vault.js",
  "./src/main.js",
  "./src/world.js",
  "./src/vehicles.js",
  "./src/fire_and_hose.js",
  "./src/ui_and_audio.js"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE).then((cache) =>
      Promise.allSettled(
        SHELL_PRECACHE.map((url) =>
          cache.add(new Request(url, { cache: "reload" })).catch(() => null)
        )
      )
    ).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => !ACTIVE_CACHES.includes(key))
          .map((key) => caches.delete(key))
      )
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("message", (event) => {
  const data = event && event.data;
  if (!data || typeof data !== "object") return;
  if (data.type === "SKIP_WAITING") {
    self.skipWaiting();
  } else if (data.type === "PURGE_CACHES") {
    event.waitUntil(
      caches.keys().then((keys) => Promise.all(keys.map((k) => caches.delete(k))))
    );
  }
});

function isCacheableResponse(resp) {
  if (!resp || !resp.ok) return false;
  if (resp.status !== 200) return false;
  if (resp.headers && resp.headers.get("Content-Range")) return false;
  return resp.type === "basic" || resp.type === "cors" || resp.type === "default";
}

function isNetworkFirstUrl(url) {
  const p = url.pathname;
  if (p.endsWith("/") || p.endsWith("/index.html") || p.endsWith("/sw.js")) return true;
  if (p.includes("/src/") && p.endsWith(".js")) return true;
  if (p.endsWith("/manifest.json") || p.endsWith("/sim_runtime_web.json")) return true;
  return false;
}

function isCacheFirstAsset(url) {
  const p = url.pathname;
  if (p.endsWith(".glb")) return true;
  if (url.hostname === "cdn.jsdelivr.net" && p.includes("/three@")) return true;
  if (url.hostname === "www.gstatic.com" && p.includes("/draco/")) return true;
  return false;
}

async function networkFirst(request, cacheName) {
  const cache = await caches.open(cacheName);
  try {
    const fresh = await fetch(request, { cache: "no-cache" });
    if (isCacheableResponse(fresh)) {
      cache.put(request, fresh.clone()).catch(() => {});
    }
    return fresh;
  } catch (err) {
    const cached = await cache.match(request);
    if (cached) return cached;
    throw err;
  }
}

// Models are requested as name.glb?v=<hash of file, size and recipe>. A new build replaces the old copy instead of piling up
// next to it, and a model that did not change is never asked for again: the page reads it from IndexedDB.
async function putReplacingOlder(cache, request, response) {
  await cache.put(request, response);
  const same = await cache.keys(request, { ignoreSearch: true });
  await Promise.all(same.filter((old) => old.url !== request.url).map((old) => cache.delete(old)));
}

async function cacheFirst(request, cacheName) {
  const cache = await caches.open(cacheName);
  const cached = await cache.match(request);
  if (cached) return cached;
  const fresh = await fetch(request);
  if (isCacheableResponse(fresh)) {
    putReplacingOlder(cache, request, fresh.clone()).catch(() => {});
  }
  return fresh;
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  if (req.headers && req.headers.get("range")) return;

  const url = new URL(req.url);
  if (url.protocol !== "http:" && url.protocol !== "https:") return;

  if (isCacheFirstAsset(url)) {
    event.respondWith(cacheFirst(req, ASSET_CACHE));
    return;
  }
  if (url.origin === self.location.origin && isNetworkFirstUrl(url)) {
    event.respondWith(networkFirst(req, SHELL_CACHE));
  }
});
