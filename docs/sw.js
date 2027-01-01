/* Portland Fire Station 9 & FMA 09 — Offline-First PWA Service Worker (V12-PWA-MOBILE)
 *
 * Caching strategy engineered for iPhone Safari & GitHub Pages:
 *   - Network-first (with cache fallback) for HTML navigation (`index.html`, `play/lite/index.html`)
 *     so updates roll out immediately while still launching offline from Home Screen.
 *   - Cache-first for immutable WebGL2 Lite runtime assets (`play/lite/*.wasm`, `play/lite/*.pck`,
 *     `play/lite/*.js`, icons, manifest, and showcase `media/*`) so repeat launches open INSTANTLY
 *     without re-downloading 15-22 MB over cellular!
 *   - Deliberately skips caching the giant 135 MB desktop chunked bundle (`play/index.pck.part*`)
 *     to preserve iOS Safari's mobile CacheStorage quota.
 */

const CACHE_VERSION = "v12-1";
const HTML_CACHE = `station9-html-${CACHE_VERSION}`;
const ASSET_CACHE = `station9-assets-${CACHE_VERSION}`;
const ACTIVE_CACHES = [HTML_CACHE, ASSET_CACHE];

const PRECACHE_CORE = [
  "./",
  "./index.html",
  "./manifest.webmanifest",
  "./icon-192.png",
  "./icon-512.png",
  "./apple-touch-icon.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(ASSET_CACHE).then(async (cache) => {
      await Promise.allSettled(
        PRECACHE_CORE.map((url) =>
          cache.add(new Request(url, { cache: "reload" })).catch(() => {})
        )
      );
    }).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((k) => k.startsWith("station9-") && !ACTIVE_CACHES.includes(k))
          .map((k) => caches.delete(k))
      )
    ).then(() => self.clients.claim())
  );
});

function isHtmlRequest(request, url) {
  if (request.mode === "navigate") return true;
  const accept = request.headers.get("accept") || "";
  if (accept.includes("text/html")) return true;
  return url.pathname.endsWith("/") || url.pathname.endsWith(".html");
}

function isImmutableLiteOrMediaAsset(url) {
  const p = url.pathname;
  // Never cache giant 135 MB desktop chunks in mobile CacheStorage
  if (p.includes("/play/index.pck.part") || (p.includes("/play/index.wasm") && !p.includes("/play/lite/"))) {
    return false;
  }
  if (p.includes("/play/lite/")) {
    return /\.(wasm|pck|js|png|webp|svg|ico)$/i.test(p);
  }
  if (p.includes("/media/")) {
    return /\.(jpg|jpeg|png|webp|gif|svg)$/i.test(p);
  }
  return /\.(png|webmanifest|ico|svg)$/i.test(p);
}

async function networkFirstHtml(request) {
  const cache = await caches.open(HTML_CACHE);
  try {
    const resp = await fetch(request);
    if (resp && resp.ok && resp.type === "basic") {
      cache.put(request, resp.clone()).catch(() => {});
    }
    return resp;
  } catch (_err) {
    const cached = await cache.match(request, { ignoreSearch: true });
    if (cached) return cached;
    const fallback = await cache.match("./index.html");
    if (fallback) return fallback;
    throw _err;
  }
}

async function cacheFirstAsset(request) {
  const cache = await caches.open(ASSET_CACHE);
  const cached = await cache.match(request, { ignoreSearch: true });
  if (cached) {
    return cached;
  }
  const resp = await fetch(request);
  if (resp && resp.ok && resp.type === "basic") {
    cache.put(request, resp.clone()).catch(() => {});
  }
  return resp;
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (isHtmlRequest(request, url)) {
    event.respondWith(networkFirstHtml(request));
    return;
  }

  if (isImmutableLiteOrMediaAsset(url)) {
    event.respondWith(cacheFirstAsset(request));
  }
});
