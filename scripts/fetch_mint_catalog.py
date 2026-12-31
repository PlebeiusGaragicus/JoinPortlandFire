#!/usr/bin/env python3
"""Download Mint.gg CC0 catalog.json locally so all filtering/searching runs offline inside sandbox."""
import json, ssl, urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "aaa_assets" / "mint_catalog_full.json"
OUT.parent.mkdir(parents=True, exist_ok=True)
req = urllib.request.Request(
    "https://raw.githubusercontent.com/mintdotgg/free-3d-models/main/catalog.json",
    headers={"User-Agent": "Station9FMA/4.0"},
)
with urllib.request.urlopen(req, timeout=45, context=ssl.create_default_context()) as r:
    data = r.read()
OUT.write_bytes(data)
cat = json.loads(data.decode("utf-8"))
items = cat if isinstance(cat, list) else (cat.get("models") or cat.get("items") or list(cat.values()))
print(f"Saved {OUT} ({len(data)/1e6:.2f} MB, {len(items)} CC0 models)", flush=True)
styles = {}
for it in items:
    if isinstance(it, dict):
        s = str(it.get("style", ""))
        styles[s] = styles.get(s, 0) + 1
print("Styles distribution:", styles, flush=True)
