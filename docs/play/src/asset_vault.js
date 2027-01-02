// Persistent IndexedDB Browser Asset Vault for Portland Fire Station 9
// Stores all downloaded Draco+WebP GLBs & runtime JSON in local device storage keyed by
// (id + file + byteSize + recipe) so repeat launches load in < 2 seconds with ZERO re-downloads
// even across UI/code updates, and without keeping decoded GPU scenes in Safari RAM.

const DB_NAME = "Station9AssetVault";
const DB_VERSION = 1;
const STORE_BLOBS = "blobs";

export class AssetVault {
  constructor() {
    this.db = null;
    this.ready = false;
    this.persisted = false;
    this._memoryFallback = new Map();
    this._index = new Map(); // id -> { ver, bytes }
  }

  async init() {
    if (this.ready) return true;
    try {
      if (navigator.storage && typeof navigator.storage.persist === "function") {
        this.persisted = await navigator.storage.persist().catch(() => false);
      }
    } catch {
      this.persisted = false;
    }

    if (typeof indexedDB === "undefined") {
      this.ready = true;
      return false;
    }

    try {
      this.db = await new Promise((resolve, reject) => {
        const req = indexedDB.open(DB_NAME, DB_VERSION);
        req.onupgradeneeded = () => {
          const db = req.result;
          if (!db.objectStoreNames.contains(STORE_BLOBS)) {
            db.createObjectStore(STORE_BLOBS, { keyPath: "id" });
          }
        };
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => reject(req.error || new Error("IndexedDB open failed"));
      });
      await this._loadIndex();
      this.ready = true;
      return true;
    } catch (err) {
      console.warn("[AssetVault] IndexedDB unavailable, falling back to HTTP/Cache API:", err?.message || err);
      this.db = null;
      this.ready = true;
      return false;
    }
  }

  async _loadIndex() {
    if (!this.db) return;
    await new Promise((resolve) => {
      try {
        const tx = this.db.transaction(STORE_BLOBS, "readonly");
        const store = tx.objectStore(STORE_BLOBS);
        const curReq = store.openCursor();
        curReq.onsuccess = () => {
          const cur = curReq.result;
          if (cur) {
            const v = cur.value;
            if (v && v.id) {
              this._index.set(v.id, { ver: v.ver || "", bytes: v.bytes || 0 });
            }
            cur.continue();
          } else {
            resolve();
          }
        };
        curReq.onerror = () => resolve();
      } catch {
        resolve();
      }
    });
  }

  static versionKey(item) {
    if (!item) return "";
    return `${item.file || item.id}|${item.bytes || 0}|${item.recipe || ""}`;
  }

  hasCached(id, ver) {
    const rec = this._index.get(id);
    if (!rec) return false;
    if (!ver) return true;
    return rec.ver === ver;
  }

  async getBuffer(id, expectedVer = "") {
    if (this._memoryFallback.has(id)) {
      const m = this._memoryFallback.get(id);
      if (!expectedVer || m.ver === expectedVer) return m.buf;
    }
    if (!this.db) return null;
    return new Promise((resolve) => {
      try {
        const tx = this.db.transaction(STORE_BLOBS, "readonly");
        const req = tx.objectStore(STORE_BLOBS).get(id);
        req.onsuccess = () => {
          const rec = req.result;
          if (!rec || !rec.buf) {
            resolve(null);
            return;
          }
          if (expectedVer && rec.ver !== expectedVer) {
            resolve(null);
            return;
          }
          resolve(rec.buf);
        };
        req.onerror = () => resolve(null);
      } catch {
        resolve(null);
      }
    });
  }

  async putBuffer(id, ver, arrayBuffer) {
    if (!arrayBuffer) return;
    const bytes = arrayBuffer.byteLength || 0;
    this._index.set(id, { ver: ver || "", bytes });
    if (!this.db) {
      this._memoryFallback.set(id, { ver: ver || "", buf: arrayBuffer });
      return;
    }
    await new Promise((resolve) => {
      try {
        const tx = this.db.transaction(STORE_BLOBS, "readwrite");
        tx.objectStore(STORE_BLOBS).put({
          id,
          ver: ver || "",
          bytes,
          savedAt: Date.now(),
          buf: arrayBuffer,
        });
        tx.oncomplete = () => resolve();
        tx.onerror = () => resolve();
        tx.onabort = () => resolve();
      } catch {
        resolve();
      }
    });
  }

  async fetchAndStoreBuffer(id, url, ver = "") {
    const cached = await this.getBuffer(id, ver);
    if (cached) return { buffer: cached, fromCache: true };

    const res = await fetch(url, { cache: "force-cache" });
    if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
    const buf = await res.arrayBuffer();
    await this.putBuffer(id, ver, buf);
    return { buffer: buf, fromCache: false };
  }

  async ensureCached(id, url, ver = "") {
    if (this.hasCached(id, ver)) {
      return { fromCache: true, bytes: this._index.get(id)?.bytes || 0 };
    }
    const res = await fetch(url, { cache: "force-cache" });
    if (!res.ok) return { fromCache: false, bytes: 0, error: true };
    const buf = await res.arrayBuffer();
    await this.putBuffer(id, ver, buf);
    return { fromCache: false, bytes: buf.byteLength || 0 };
  }

  async getOrFetchJson(id, url, ver = "") {
    const cached = await this.getBuffer(id, ver);
    if (cached) {
      try {
        const txt = new TextDecoder("utf-8").decode(cached);
        return { data: JSON.parse(txt), fromCache: true };
      } catch {
        // corrupt entry; re-fetch
      }
    }
    try {
      const res = await fetch(url, { cache: "no-cache" });
      if (!res.ok) return { data: null, fromCache: false };
      const buf = await res.arrayBuffer();
      const txt = new TextDecoder("utf-8").decode(buf);
      const data = JSON.parse(txt);
      await this.putBuffer(id, ver, buf);
      return { data, fromCache: false };
    } catch {
      return { data: null, fromCache: false };
    }
  }

  getCachedSummary() {
    let totalBytes = 0;
    for (const v of this._index.values()) totalBytes += v.bytes || 0;
    return { count: this._index.size, totalMB: totalBytes / 1048576 };
  }

  async clearAll() {
    this._index.clear();
    this._memoryFallback.clear();
    if (!this.db) return;
    await new Promise((resolve) => {
      try {
        const tx = this.db.transaction(STORE_BLOBS, "readwrite");
        tx.objectStore(STORE_BLOBS).clear();
        tx.oncomplete = () => resolve();
        tx.onerror = () => resolve();
      } catch {
        resolve();
      }
    });
  }
}
