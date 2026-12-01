#!/usr/bin/env python3
"""Rebuild the catalog after a new GEM download lands in sources/.

    python3 tools/refresh.py                 # every built collection
    python3 tools/refresh.py coal-mines      # one collection

For each built collection in tools/sources.json:

1. Find the newest file in sources/ matching its `file_pattern`. If it differs
   from `file`, read the release month from the workbook's About sheet (or the
   file name), and update `file`, `release`, `release_date` and `citation` in
   tools/sources.json. Review that diff before committing.
2. Re-extract raw Parquet for that workbook (tools/extract_raw.py --only).
3. Run tools/collections/build_<id>.py, which rewrites the GeoParquet, PMTiles,
   styles, collection.json, README.md, AGENTS.md and thumbnail.
4. Rebuild the root catalog, then run every gate (tests/run_all.py), including
   the legend-vs-data check and the documented queries.

It never uploads. After the gates pass: commit, open a pull request, and the
publish workflow uploads data and metadata on merge (see AGENTS.md).

A style that no longer matches the data (a new status value, an empty band)
fails tests/test_styles.py; fix the builder's style definitions and rerun.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gemcommon import REGISTRY, ROOT, SOURCES  # noqa: E402

PY = sys.executable
MONTHS = "January February March April May June July August September October November December".split()


def detect_release(path: Path) -> tuple[str, str] | None:
    m = re.search(r"(" + "|".join(MONTHS) + r")[ ,_-]*(\d{4})", path.name)
    if m:
        return f"{m.group(1)} {m.group(2)}", f"{m.group(2)}-{MONTHS.index(m.group(1)) + 1:02d}-01"
    m = re.search(r"(\d{4})-(\d{2})", path.name)
    if m:
        return f"{MONTHS[int(m.group(2)) - 1]} {m.group(1)}", f"{m.group(1)}-{m.group(2)}-01"
    return None


def run(*cmd: str) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)


def main(argv: list[str]) -> int:
    reg = json.loads(REGISTRY.read_text())
    wanted = set(argv)
    changed = False
    for t in reg["collections"]:
        if not t.get("built") or (wanted and t["id"] not in wanted):
            continue
        pattern = t.get("file_pattern")
        if pattern:
            matches = sorted(SOURCES.glob(pattern), key=lambda p: p.stat().st_mtime)
            if matches and matches[-1].name != t["file"]:
                new = matches[-1]
                rel = detect_release(new)
                print(f"{t['id']}: new source {new.name} (was {t['file']})")
                t["file"] = new.name
                if rel:
                    old = t["release"]
                    t["release"], t["release_date"] = rel
                    if t.get("citation"):
                        t["citation"] = t["citation"].replace(old, rel[0])
                if "workbook" in t:
                    wb = sorted(SOURCES.glob(pattern.replace(".zip", ".xlsx")), key=lambda p: p.stat().st_mtime)
                    if wb:
                        t["workbook"] = wb[-1].name
                changed = True
        stem = Path(t.get("workbook") or t["file"]).stem
        if (SOURCES / f"{stem}.xlsx").exists():
            run(PY, "tools/extract_raw.py", "--only", stem, "--force")
        builder = next((ROOT / "tools" / "collections").glob(f"build_{t['id'].replace('-', '[-_]')}.py"), None)
        if builder is None:
            print(f"error  no builder for {t['id']}")
            return 1
        run(PY, str(builder.relative_to(ROOT)))
    if changed:
        REGISTRY.write_text(json.dumps(reg, indent=2, ensure_ascii=False) + "\n")
        print("updated tools/sources.json; review the diff")
    run(PY, "tools/make_catalog.py")
    run(PY, "tests/run_all.py")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
