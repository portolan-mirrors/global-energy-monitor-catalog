#!/usr/bin/env python3
"""Detect new GEM tracker releases. No data is downloaded.

GEM's downloads sit behind a registration form (a Supabase presigned URL per
submission), so a scheduled job cannot fetch the workbooks itself. What it can
read without a form is each tracker page's sentence "The most recent release of
this data was in <Month Year>". This script compares that against the release
recorded in tools/sources.json for every built collection.

    python3 tools/check_releases.py            # human-readable report
    python3 tools/check_releases.py --json     # machine-readable, for CI

Exit 0 when every built collection is current, 3 when at least one is behind,
1 on a fetch or parse failure. The scheduled workflow opens (or updates) one
issue listing what is behind; a maintainer downloads the new file from the
linked page, drops it in sources/, and runs tools/refresh.py.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gemcommon import registry  # noqa: E402

SENTENCE = re.compile(r"most recent release of this data was in ([^<]{3,200})", re.I)
MONTH_YEAR = re.compile(
    r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})"
)
MONTHS = {m: i for i, m in enumerate(
    "January February March April May June July August September October November December".split(), 1)}


def month_key(text: str) -> tuple[int, int] | None:
    m = MONTH_YEAR.search(text)
    return (int(m.group(2)), MONTHS[m.group(1)]) if m else None


def page_release(html: str, key: str | None) -> str | None:
    m = SENTENCE.search(html)
    if not m:
        return None
    sentence = m.group(1)
    if key:
        # "October 2026 for pipelines, October 2026 for LNG terminals, ..."
        part = re.search(r"(\w+ \d{4}) for " + re.escape(key), sentence, re.I)
        if part:
            return part.group(1)
    mm = MONTH_YEAR.search(sentence)
    return mm.group(0) if mm else None


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "portolan-mirrors-gem-release-check"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--all", action="store_true", help="also check trackers not yet built")
    args = ap.parse_args()

    pages: dict[str, str] = {}
    results, failed = [], False
    for t in registry()["collections"]:
        if not (t.get("built") or args.all):
            continue
        url = t["tracker_page"]
        try:
            pages.setdefault(url, fetch(url))
        except Exception as exc:  # noqa: BLE001
            results.append({"id": t["id"], "error": f"fetch failed: {exc}"})
            failed = True
            continue
        live = page_release(pages[url], t.get("page_release_key"))
        mirrored = t["release"]
        if live is None:
            results.append({"id": t["id"], "mirrored": mirrored, "error": "release sentence not found"})
            failed = True
            continue
        behind = (month_key(live) or (0, 0)) > (month_key(mirrored) or (0, 0))
        results.append({"id": t["id"], "tracker": t["tracker_name"], "page": url,
                        "mirrored": mirrored, "live": live, "behind": behind,
                        "built": bool(t.get("built"))})

    if args.json:
        print(json.dumps({"checked": dt.datetime.now(dt.timezone.utc).isoformat(),
                          "results": results}, indent=2))
    else:
        for r in results:
            if "error" in r:
                print(f"ERROR   {r['id']}: {r['error']}")
            else:
                flag = "BEHIND " if r["behind"] else "current"
                print(f"{flag} {r['id']}: mirrored {r['mirrored']}, GEM page says {r['live']}")
    if failed:
        return 1
    return 3 if any(r.get("behind") and r.get("built") for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
