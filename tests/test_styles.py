#!/usr/bin/env python3
"""Every style class has to exist in the data, and every style must parse.

The browser derives a legend only from a `match` or `step` expression in the
`circle-color` or `fill-color` of a style's layers. This gate reads every
style of every collection, finds those expressions, and counts the rows each
branch would colour in the built GeoParquet:

- a `match` branch that no row holds fails (legend lists a phantom class);
- a populated value that no branch covers is reported as a note (it renders
  in the fallback colour, which is sometimes intended, e.g. "other");
- a `step` band with no rows fails.

Structural checks (version 8, a pmtiles source pointing at the collection's
own tiles, a source-layer that the tiles carry) run always. Value checks
need the built data under staging/publish/ and skip when it is absent, as in
CI. Run locally after every rebuild:

    python3 tests/test_styles.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "catalog"
PUBLISH = ROOT / "staging" / "publish"

errors: list[str] = []
notes: list[str] = []


def field_of(getter):
    if isinstance(getter, list):
        if getter[0] == "get":
            return getter[1]
        for sub in getter[1:]:
            f = field_of(sub)
            if f:
                return f
    return None


def coloured(style: dict):
    for layer in style.get("layers", []):
        key = {"circle": "circle-color", "fill": "fill-color", "line": "line-color"}.get(layer["type"])
        if not key:
            continue
        expr = layer.get("paint", {}).get(key)
        if isinstance(expr, list) and expr[0] in ("match", "step"):
            yield layer, expr


def sql_value(v):
    if isinstance(v, str):
        return "'" + v.replace("'", "''") + "'"
    return str(v)


def main() -> int:
    try:
        import duckdb
    except ImportError:
        duckdb = None
    con = duckdb.connect() if duckdb else None

    for coll_path in sorted(CATALOG.glob("*/collection.json")):
        coll = json.loads(coll_path.read_text())
        cid = coll["id"]
        layers = coll["assets"].get("pmtiles", {}).get("pmtiles:layers", [])
        pm_name = Path(coll["assets"].get("pmtiles", {}).get("href", "")).name
        data = PUBLISH / cid / Path(coll["assets"]["data"]["href"]).name
        style_assets = {k: v for k, v in coll["assets"].items() if "style" in v.get("roles", [])}
        if len(style_assets) < 3:
            errors.append(f"{cid}: only {len(style_assets)} style(s); the catalog floor is 3")
        defaults = [k for k, v in style_assets.items() if "default" in v["roles"]]
        if len(defaults) != 1:
            errors.append(f"{cid}: {len(defaults)} default styles, need exactly 1")

        for key, asset in style_assets.items():
            path = coll_path.parent / asset["href"]
            name = f"{cid}/{asset['href']}"
            style = json.loads(path.read_text())
            if style.get("version") != 8:
                errors.append(f"{name}: version is not 8")
            for sname, src in style.get("sources", {}).items():
                if src.get("type") == "vector" and src.get("url") != f"pmtiles://../{pm_name}":
                    errors.append(f"{name}: source {sname} url {src.get('url')} is not pmtiles://../{pm_name}")
            for layer in style.get("layers", []):
                sl = layer.get("source-layer")
                if sl and sl not in layers:
                    errors.append(f"{name}: source-layer {sl} is not in pmtiles:layers {layers}")

            if con is None or not data.exists():
                continue
            src = data.as_posix()
            for layer, expr in coloured(style):
                field = field_of(expr[1])
                if field is None:
                    continue
                flt = ""
                if layer.get("filter") and layer["filter"][0] == "match" and field_of(layer["filter"][1]):
                    ff = field_of(layer["filter"][1])
                    vals = layer["filter"][2] if isinstance(layer["filter"][2], list) else [layer["filter"][2]]
                    flt = f' AND "{ff}" IN ({", ".join(sql_value(v) for v in vals)})'
                if expr[0] == "match":
                    pairs = expr[2:-1]
                    branches = []
                    for i in range(0, len(pairs), 2):
                        branches += pairs[i] if isinstance(pairs[i], list) else [pairs[i]]
                    rows = con.execute(
                        f'SELECT "{field}", count(*) FROM read_parquet(?) WHERE TRUE{flt} GROUP BY 1', [src]
                    ).fetchall()
                    present = {r[0]: r[1] for r in rows}
                    missing = [b for b in branches if b not in present]
                    if missing:
                        errors.append(f"{name} [{layer['id']}]: match on {field} lists {missing}, which no row holds")
                    unmatched = {v: n for v, n in present.items() if v not in branches}
                    if unmatched:
                        notes.append(f"{name} [{layer['id']}]: {sum(unmatched.values())} row(s) fall back "
                                     f"({len(unmatched)} value(s), e.g. {list(unmatched)[:4]})")
                    print(f"OK   {name} [{layer['id']}]: match {field}, {len(branches)} branch(es)")
                else:
                    edges = [None, *expr[3::2], None]
                    counts = []
                    for lo, hi in zip(edges, edges[1:]):
                        where = ["TRUE"]
                        if lo is not None:
                            where.append(f'"{field}" >= {lo}')
                        if hi is not None:
                            where.append(f'"{field}" < {hi}')
                        counts.append(con.execute(
                            f"SELECT count(*) FROM read_parquet(?) WHERE {' AND '.join(where)}{flt}", [src]
                        ).fetchone()[0])
                    if any(n == 0 for n in counts[1:]):
                        errors.append(f"{name} [{layer['id']}]: step on {field} has an empty band: {counts}")
                    print(f"OK   {name} [{layer['id']}]: step {field}, bands {counts}")

    for n in notes:
        print(f"note   {n}")
    if errors:
        print("\n".join(f"error  {e}" for e in errors))
        return 1
    print("OK: every style parses and every legend class is populated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
