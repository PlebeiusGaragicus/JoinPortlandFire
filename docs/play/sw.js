/* Portland Fire Station 9 & FMA 09 — V16 Unified Adaptive Web Service Worker
 *
 * Scope: docs/play/ (served at /play/ on GitHub Pages).
 * Engineered for the V16 unified adaptive web shell (desktop / iPad / iPhone / Amazon
 * VegaOS Firestick) with the chunk-streamed Godot 4.8 WebGL2 build:
 *
 *   - NETWORK-FIRST for the engine runtime (index.html, index.js, index.wasm,
 *     *.worklet.js, boot_core.pck, legacy index.pck.part*) so Safari NEVER loads a
 *     stale cached index.js paired with a newer PCK/WASM across re-exports.
 *   - CACHE-FIRST + IMMUTABLE for the content-addressed V16 spatial chunks
 *     (chunks/chunk_*.pck and chunks/chunk_*.glb) so repeat neighborhood visits hit
 *     CacheStorage instantly without re-fetching 2-6 MB packs.
 *   - BYTE-RANGE PASSTHROUGH: byte-range requests (HTTP 206, video scrubbing,
 *     partial PCK slice streaming) are never intercepted — the browser reads the
 *     network directly.
 *   - Strict response validation: ONLY full HTTP 200 basic responses enter the
 *     cache (never 206 partial, never opaque, never 4xx/5xx errors).
 *   - Clean cache-bust on activate: every older `station9-play-v*` cache is purged.
 *   - Cross-origin isolation: SW passes through the origin's COOP/COEP headers if
 *     the server (GitHub Pages _headers / Netlify _headers) emits them; SW does NOT
 *     forge headers it didn't receive.
 *   - Message-driven: host page can post {type: "PURGE_CACHES"} or
 *     {type: "SKIP_WAITING"} to force refresh.
 */

"use strict";

var CACHE_VERSION = "station9-play-v16-unified";
var RUNTIME_CACHE = CACHE_VERSION + "-runtime";
var CHUNK_CACHE = CACHE_VERSION + "-chunks";
var ACTIVE_CACHES = [RUNTIME_CACHE, CHUNK_CACHE];

/* Install-time precache: only the lightweight shell (HTML + loader JS + worklets).
 * The heavy WASM + boot_core PCK are lazily cached on first successful load so install
 * never stalls on multi-MB downloads (kills iPhone Safari under bad networks). */
var PRECACHE_SHELL = [
  "./index.html",
  "./index.js",
  "./index.audio.worklet.js",
  "./index.audio.position.worklet.js",
  "./index.png"
];

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(RUNTIME_CACHE).then(function (cache) {
      return Promise.allSettled(
        PRECACHE_SHELL.map(function (url) {
          return cache.add(new Request(url, { cache: "reload" })).catch(function () { return null; });
        })
      );
    }).then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(
        keys.filter(function (k) {
          return (k.indexOf("station9-play-") === 0 || k.indexOf("station9-v") === 0) && ACTIVE_CACHES.indexOf(k) === -1;
        }).map(function (k) { return caches.delete(k); })
      );
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener("message", function (event) {
  var data = event && event.data;
  if (!data || typeof data !== "object") return;
  if (data.type === "SKIP_WAITING") {
    self.skipWaiting();
  } else if (data.type === "PURGE_CACHES") {
    event.waitUntil(
      caches.keys().then(function (keys) {
        return Promise.all(
          keys.filter(function (k) {
            return k.indexOf("station9-play-") === 0 || k.indexOf("station9-v") === 0;
          }).map(function (k) { return caches.delete(k); })
        );
      })
    );
  } else if (data.type === "PING") {
    if (event.source && event.source.postMessage) {
      event.source.postMessage({ type: "PONG", cacheVersion: CACHE_VERSION });
    }
  }
});

function isCacheableFullResponse(resp) {
  if (!resp || !resp.ok) return false;
  if (resp.status !== 200) return false;
  if (resp.type !== "basic" && resp.type !== "default") return false;
  var contentRange = resp.headers && resp.headers.get ? resp.headers.get("Content-Range") : null;
  if (contentRange) return false;
  return true;
}

function isRuntimeShell(pathname) {
  if (pathname.endsWith("/index.html") || pathname.endsWith("/") || pathname.endsWith("/play")) return true;
  if (pathname.endsWith("/index.js")) return true;
  if (pathname.endsWith("/index.wasm")) return true;
  if (pathname.endsWith("/boot_core.pck")) return true;
  if (/\/index\.pck(\.part\d+)?$/.test(pathname)) return true;
  if (/\/index\.audio(\.position)?\.worklet\.js$/.test(pathname)) return true;
  if (pathname.endsWith("/sw.js")) return true;
  if (pathname.endsWith("/manifest.webmanifest")) return true;
  return false;
}

function isImmutableChunk(pathname) {
  /* Content-addressed V16 spatial chunks live under chunks/chunk_*.pck or chunks/chunk_*.glb.
   * These are immutable: every new build gets a new content-hashed filename. */
  if (/\/chunks\/chunk_[A-Za-z0-9_\-]+\.(pck|glb)$/.test(pathname)) return true;
  return false;
}

async function networkFirst(request, cacheName, allowHtmlFallback) {
  var cache = await caches.open(cacheName);
  try {
    /* no-cache on network fetch so Safari HTTP cache never returns a stale mismatched pair */
    var freshReq = new Request(request, { cache: "no-cache" });
    var resp = await fetch(freshReq);
    if (isCacheableFullResponse(resp)) {
      cache.put(request, resp.clone()).catch(function () {});
    }
    return resp;
  } catch (err) {
    var cached = await cache.match(request, { ignoreSearch: true });
    if (cached) return cached;
    if (allowHtmlFallback) {
      var fallback = await cache.match("./index.html");
      if (fallback) return fallback;
    }
    throw err;
  }
}

async function cacheFirstImmutable(request) {
  var cache = await caches.open(CHUNK_CACHE);
  var cached = await cache.match(request, { ignoreSearch: true });
  if (cached) return cached;
  var resp = await fetch(request);
  if (isCacheableFullResponse(resp)) {
    cache.put(request, resp.clone()).catch(function () {});
  }
  return resp;
}

self.addEventListener("fetch", function (event) {
  var request = event.request;
  if (request.method !== "GET") return;
  /* NEVER intercept byte-range requests (HTTP 206 partial PCK slice streaming / video scrubbing) */
  if (request.headers.has("range")) return;

  var url;
  try { url = new URL(request.url); } catch (_e) { return; }
  if (url.origin !== self.location.origin) return;

  if (isImmutableChunk(url.pathname)) {
    event.respondWith(cacheFirstImmutable(request));
    return;
  }

  if (isRuntimeShell(url.pathname) || request.mode === "navigate") {
    var isHtml = request.mode === "navigate" || url.pathname.endsWith(".html") || url.pathname.endsWith("/") || url.pathname.endsWith("/play");
    event.respondWith(networkFirst(request, RUNTIME_CACHE, isHtml));
    return;
  }
});
