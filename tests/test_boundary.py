#!/usr/bin/env python3
"""Catalog-wide integrity and publish-boundary rules.

The other gates each check one property of one kind of file. This one walks the
whole catalog and checks the properties that only hold across it:

- Every asset's recorded `file:size` and `file:checksum` match the bytes on
  disk. A stale checksum publishes metadata that describes a file the bucket
  does not have.
- No asset href points at a source format. GEM's workbooks are never
  redistributed, so an `.xlsx`, `.zip` or `.gpkg` href is a leak of the rule,
  even when the file itself never reaches the bucket.
- No asset carries the `source` role, for the same reason.
- Every collection has at least three styles and exactly one default.
- Every collection is CC-BY-4.0.
- No data file sits inside `catalog/`. Data is staged outside it and uploaded
  separately, so a `.parquet` under `catalog/` means someone moved a file to
  make it publish.
- Every collection is reachable: each one has a `child` link from its theme
  catalog, and each theme catalog has a `child` link from the root.
- Every `rel: "icon"` link resolves to a PNG that exists.

Needs the staged data on disk to check data checksums. Set CI_LIGHT=1 where the
bytes are not in the clone; the structural checks still run.

Run: python3 tests/test_boundary.py
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from publish import load_config  # noqa: E402

config = load_config()
CAT = ROOT / config["publish_dir"]
PUB = (ROOT / config["data_dir"]).resolve() if config.get("data_dir") else None
CI_LIGHT = os.environ.get("CI_LIGHT") == "1"

# Source formats, by suffix and nothing else. A path rule widens on its own as
# the catalog grows; this does not.
FORBIDDEN = re.compile(r"\.(xlsx|xls|zip|gpkg|shp|tif|tiff)$", re.I)
DATA_SUFFIXES = (".parquet", ".pmtiles")

problems: list[str] = []
rows_total = 0
skipped = 0


def checksum(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return "1220" + h.hexdigest()


def asset_path(coll_json: Path, href: str, cid: str) -> Path:
    """Where an asset's bytes live: beside collection.json, or in the staging tree."""
    if href.endswith(DATA_SUFFIXES) and PUB:
        return PUB / cid / Path(href).name
    return coll_json.parent / href


collections = sorted(CAT.rglob("collection.json"))
print(f"{'collection':<46} {'rows':>9} {'styles':>6} {'assets':>6}  status")

for cp in collections:
    coll = json.loads(cp.read_text())
    cid = coll["id"]
    local: list[str] = []

    styles = [k for k, v in coll["assets"].items() if "style" in v.get("roles", [])]
    defaults = [k for k, v in coll["assets"].items() if "default" in v.get("roles", [])]
    if len(styles) < 3:
        local.append(f"only {len(styles)} style(s); the catalog floor is 3")
    if len(defaults) != 1:
        local.append(f"{len(defaults)} default styles, need exactly 1")
    if coll.get("license") != "CC-BY-4.0":
        local.append(f"license is {coll.get('license')}, not CC-BY-4.0")

    for key, asset in coll["assets"].items():
        href = asset.get("href", "")
        if FORBIDDEN.search(href):
            local.append(f"{key}: href points at a source format ({href})")
        if "source" in asset.get("roles", []):
            local.append(f"{key}: carries the source role ({href})")
        if "file:checksum" not in asset:
            continue
        path = asset_path(cp, href, cid)
        if not path.exists():
            if CI_LIGHT and href.endswith(DATA_SUFFIXES):
                skipped += 1
            else:
                local.append(f"{key}: {path.name} does not exist")
            continue
        if checksum(path) != asset["file:checksum"]:
            local.append(f"{key}: checksum does not match {path.name}")
        elif path.stat().st_size != asset.get("file:size"):
            local.append(f"{key}: file:size does not match {path.name}")

    for link in coll.get("links", []):
        if link.get("rel") != "icon":
            continue
        if link.get("type") != "image/png":
            local.append(f"icon link type is {link.get('type')}, not image/png")
        if not (cp.parent / link["href"]).resolve().exists():
            local.append(f"icon link -> {link['href']} does not exist")

    rows_total += coll.get("table:row_count") or 0
    status = "OK" if not local else "; ".join(local)
    print(f"{cid:<46} {coll.get('table:row_count', 0):>9,} "
          f"{len(styles):>6} {len(coll['assets']):>6}  {status}")
    problems += [f"{cid}: {m}" for m in local]

# Every collection reachable from the root through exactly one theme catalog.
root = json.loads((CAT / "catalog.json").read_text())
theme_links = [link for link in root["links"] if link["rel"] == "child"]
reachable: set[str] = set()
for link in theme_links:
    sub_path = (CAT / link["href"]).resolve()
    if not sub_path.exists():
        problems.append(f"catalog.json: child -> {link['href']} does not exist")
        continue
    sub = json.loads(sub_path.read_text())
    for child in (c for c in sub["links"] if c["rel"] == "child"):
        target = (sub_path.parent / child["href"]).resolve()
        if not target.exists():
            problems.append(f"{sub['id']}: child -> {child['href']} does not exist")
        else:
            reachable.add(target.as_posix())

found = {c.resolve().as_posix() for c in collections}
for orphan in sorted(found - reachable):
    problems.append(f"{Path(orphan).parent.name}: no theme catalog links to it")
for ghost in sorted(reachable - found):
    problems.append(f"{ghost}: linked as a child but is not a collection")

stray = [p for p in CAT.rglob("*")
         if p.is_file() and p.suffix.lower() in {".parquet", ".pmtiles", ".xlsx", ".zip"}]
if stray:
    problems.append("data files inside the published directory: "
                    + ", ".join(str(p.relative_to(ROOT)) for p in stray))

print(f"\n{len(collections)} collection(s) in {len(theme_links)} subcatalog(s), "
      f"{rows_total:,} rows")
if skipped:
    print(f"note   {skipped} data checksum(s) not checked: CI_LIGHT is set")

if problems:
    print("\n" + "\n".join(f"error  {p}" for p in problems))
    raise SystemExit(1)
print("OK: catalog integrity and publish boundary hold")
