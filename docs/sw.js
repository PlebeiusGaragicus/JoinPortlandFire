/* Portland Fire Station 9 & FMA 09 — Zero-Stale-Cache PWA Service Worker (station9-v14p-mobile)
 *
 * Caching strategy engineered specifically for iPhone Safari & GitHub Pages:
 *   - NETWORK-FIRST (with offline cache fallback) for ALL engine runtime & shell files:
 *     `index.html`, `index.js`, `index.pck`, `index.wasm`, `*.worklet.js`, and `manifest.webmanifest`.
 *     Guarantees iPhone Safari NEVER loads a stale cached `index.js` paired with a newer `index.pck`
 *     or `index.wasm` across re-exports!
 *   - Strict response validation: ONLY caches complete HTTP 200 `basic` responses (never caches
 *     206 partial ranges, opaque responses, or 4xx/5xx errors).
 *   - Cache-first for static showcase media & PWA icons (`media/*`, `icon-*.png`, `apple-touch-icon.png`).
 *   - Skips giant 135 MB desktop chunks (`/play/index.pck.part*`, `/play/index.wasm`) to protect
 *     iOS Safari's mobile CacheStorage quota.
 *   - Precaches the Lite page and its loader on install, so the Home Screen app opens offline. The .wasm and .pck are
 *     cached the first time the Lite edition runs under this worker.
 *   - Cleanly purges ALL older `station9-*` caches on activate.
 */

const CACHE_VERSION = "station9-v14p-mobile";
const RUNTIME_CACHE = `${CACHE_VERSION}-runtime`;
const MEDIA_CACHE = `${CACHE_VERSION}-media`;
const ACTIVE_CACHES = [RUNTIME_CACHE, MEDIA_CACHE];

const PRECACHE_CORE = [
  "./",
  "./index.html",
  "./play/lite/index.html",
  "./play/lite/index.js",
  "./manifest.webmanifest",
  "./icon-192.png",
  "./icon-512.png",
  "./apple-touch-icon.png"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(RUNTIME_CACHE).then(async (cache) => {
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

self.addEventListener("message", (event) => {
  const data = event && event.data;
  if (!data || typeof data !== "object") return;
  if (data.type === "SKIP_WAITING") {
    self.skipWaiting();
  } else if (data.type === "PURGE_CACHES") {
    event.waitUntil(
      caches.keys().then((keys) =>
        Promise.all(
          keys
            .filter((k) => k.startsWith("station9-"))
            .map((k) => caches.delete(k))
        )
      )
    );
  }
});

function isCacheableFullResponse(resp) {
  if (!resp || !resp.ok) return false;
  if (resp.status !== 200) return false;
  if (resp.type !== "basic") return false;
  const contentRange = resp.headers && resp.headers.get("Content-Range");
  if (contentRange) return false;
  return true;
}

function isDesktopHeavyChunk(pathname) {
  if (pathname.includes("/play/index.pck.part")) return true;
  if (pathname.includes("/play/index.wasm") && !pathname.includes("/play/lite/")) return true;
  if (pathname.includes("/play/index.pck") && !pathname.includes("/play/lite/")) return true;
  return false;
}

function isNetworkFirstEngineOrHtml(request, url) {
  const p = url.pathname;
  if (request.mode === "navigate") return true;
  const accept = request.headers.get("accept") || "";
  if (accept.includes("text/html")) return true;
  if (p.endsWith("/") || p.endsWith(".html") || p.endsWith(".webmanifest")) return true;
  // Critical: ALWAYS network-first for Godot runtime artifacts so .js/.pck/.wasm never mismatch!
  if (p.includes("/play/lite/") && /\.(js|pck|wasm)$/i.test(p)) return true;
  if (p.includes("/play/") && /index\.js$/i.test(p)) return true;
  return false;
}

function isStaticMediaOrIcon(url) {
  const p = url.pathname;
  if (p.includes("/media/")) {
    return /\.(jpg|jpeg|png|webp|gif|svg)$/i.test(p);
  }
  return /\.(png|ico|svg)$/i.test(p);
}

async function networkFirst(request, cacheName, allowHtmlFallback) {
  const cache = await caches.open(cacheName);
  try {
    // Use no-cache on network fetch so Safari HTTP cache never returns a stale mismatched pair
    const freshReq = new Request(request, { cache: "no-cache" });
    const resp = await fetch(freshReq);
    if (isCacheableFullResponse(resp)) {
      cache.put(request, resp.clone()).catch(() => {});
    }
    return resp;
  } catch (err) {
    const cached = await cache.match(request, { ignoreSearch: true });
    if (cached) return cached;
    if (allowHtmlFallback) {
      const lite = new URL(request.url).pathname.includes("/play/lite/");
      const fallback = await cache.match(lite ? "./play/lite/index.html" : "./index.html");
      if (fallback) return fallback;
    }
    throw err;
  }
}

async function cacheFirstMedia(request) {
  const cache = await caches.open(MEDIA_CACHE);
  const cached = await cache.match(request, { ignoreSearch: true });
  if (cached) return cached;
  const resp = await fetch(request);
  if (isCacheableFullResponse(resp)) {
    cache.put(request, resp.clone()).catch(() => {});
  }
  return resp;
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  // Never intercept byte-range requests (video scrubbing / partial chunks)
  if (request.headers.has("range")) return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (isDesktopHeavyChunk(url.pathname)) return;

  if (isNetworkFirstEngineOrHtml(request, url)) {
    const isHtml = request.mode === "navigate" || url.pathname.endsWith(".html") || url.pathname.endsWith("/");
    event.respondWith(networkFirst(request, RUNTIME_CACHE, isHtml));
    return;
  }

  if (isStaticMediaOrIcon(url)) {
    event.respondWith(cacheFirstMedia(request));
  }
});
