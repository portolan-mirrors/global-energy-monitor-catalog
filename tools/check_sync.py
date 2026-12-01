#!/usr/bin/env python3
"""Compare the published catalog with this checkout.

    python3 tools/check_sync.py              # metadata and data
    python3 tools/check_sync.py --data-only  # only: is every data asset live?

Metadata: every collection.json and catalog.json under catalog/ must be
byte-identical to the published object under public_base. A difference means
main moved and was not published, or the bucket was written outside the
publish workflow. Before the first publish (catalog.json returns 404) the
metadata check reports "not published yet" and passes.

Data: every data asset's published object must exist and match the
file:size recorded in collection.json. The publish workflow runs this with
--data-only before it uploads metadata, so the bucket never serves a
collection.json pointing at a missing or stale GeoParquet or PMTiles file.

Needs network access to public_base. Exit 1 on any mismatch.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from publish import ROOT, load_config  # noqa: E402

DATA_SUFFIXES = (".parquet", ".pmtiles")
UA = {"User-Agent": "portolan-mirrors-gem-check-sync"}


def head(url: str) -> int | None:
    req = urllib.request.Request(url, method="HEAD", headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return int(r.headers.get("Content-Length", -1))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def get(url: str) -> bytes | None:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
            return r.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-only", action="store_true")
    args = ap.parse_args()
    config = load_config()
    catalog = ROOT / config["publish_dir"]
    base = config["public_base"].rstrip("/")
    errors: list[str] = []

    if not args.data_only:
        if get(f"{base}/catalog.json") is None:
            print("note   catalog not published yet; skipping the metadata comparison")
        else:
            for path in sorted(catalog.rglob("*.json")):
                if "styles" in path.parts and path.parent.name == "styles":
                    pass
                rel = path.relative_to(catalog).as_posix()
                remote = get(f"{base}/{rel}")
                if remote is None:
                    errors.append(f"{rel}: not published")
                elif remote != path.read_bytes():
                    errors.append(f"{rel}: published copy differs from main")

    for coll_path in sorted(catalog.glob("*/collection.json")):
        coll = json.loads(coll_path.read_text())
        for key, asset in coll.get("assets", {}).items():
            href = asset.get("href", "")
            if "://" in href or not href.endswith(DATA_SUFFIXES):
                continue
            rel = (coll_path.parent / href).resolve().relative_to(catalog.resolve()).as_posix()
            size = head(f"{base}/{rel}")
            if size is None:
                errors.append(f"{rel}: data asset {key} is not in the bucket")
            elif asset.get("file:size") not in (None, size):
                errors.append(f"{rel}: bucket has {size} bytes, collection.json says {asset['file:size']}")

    if errors:
        print("\n".join(f"error  {e}" for e in errors), file=sys.stderr)
        return 1
    print("OK: the bucket matches this checkout")
    return 0


if __name__ == "__main__":
    sys.exit(main())
