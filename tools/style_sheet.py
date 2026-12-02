#!/usr/bin/env python3
"""Render a contact sheet of every style of every collection, on light and dark grounds.

    python3 tools/style_sheet.py [--out staging/style-sheet.png]

A review aid, not a published artifact. Each tile colours the published
GeoParquet by the style's first circle/line/fill colour expression and strokes
circles with the style's own circle-stroke-color, so palette ends that vanish
on a basemap show up here before they do in the browser.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import geopandas as gpd  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gemcommon import CATALOG, PUBLISH, ROOT  # noqa: E402
from thumbnail import colour_for, land  # noqa: E402

WINDOWS = {
    "power-plants": (-11, 35, 30, 60),
    "coal-mines": (95, 20, 125, 45),
    "gas-pipelines": (-11, 35, 45, 65),
    "lng-terminals": (-100, 15, 0, 55),
}


def rgba(c):
    if not isinstance(c, str):
        return "#888888"
    if c.startswith("rgba"):
        r, g, b, a = [float(x) for x in c[5:-1].split(",")]
        return (r / 255, g / 255, b / 255, a)
    return c


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "staging" / "style-sheet.png"))
    args = ap.parse_args()
    lnd = land()
    rows = []
    for coll_path in sorted(CATALOG.rglob("collection.json")):
        coll = json.loads(coll_path.read_text())
        styles = [a for a in coll["assets"].values() if "style" in a.get("roles", [])]
        rows.append((coll, styles))
    ncols = max(len(s) for _, s in rows)
    fig, axes = plt.subplots(len(rows) * 2, ncols, figsize=(3.2 * ncols, 2.3 * len(rows) * 2), dpi=110)
    for r, (coll, styles) in enumerate(rows):
        cid = coll["id"]
        gdf = gpd.read_parquet(PUBLISH / cid / Path(coll["assets"]["data"]["href"]).name)
        minx, miny, maxx, maxy = WINDOWS.get(cid.rsplit("/", 1)[-1], (-180, -60, 180, 80))
        gdf = gdf.cx[minx:maxx, miny:maxy]
        cols = [c for c in gdf.columns if c != "geometry"]
        props = [dict(zip(cols, row)) for row in gdf[cols].itertuples(index=False)]
        for c in range(ncols):
            for k, (bg, landc) in enumerate((("#e9edf0", "#fbfaf7"), ("#1d2329", "#2c343c"))):
                ax = axes[r * 2 + k][c]
                ax.set_axis_off()
                if c >= len(styles):
                    continue
                st = json.loads((CATALOG / cid / styles[c]["href"]).read_text())
                lyr = next((x for x in st["layers"] if x["type"] in ("circle", "line", "fill")
                            and isinstance(x["paint"].get({"circle": "circle-color", "line": "line-color",
                                                           "fill": "fill-color"}[x["type"]]), list)),
                           next(x for x in st["layers"] if x["type"] in ("circle", "line", "fill")))
                key = {"circle": "circle-color", "line": "line-color", "fill": "fill-color"}[lyr["type"]]
                expr = lyr["paint"][key]
                fc = [rgba(colour_for(expr, p)) for p in props]
                ax.set_facecolor(bg)
                lnd.plot(ax=ax, color=landc, linewidth=0)
                g = gdf.geometry
                if lyr["type"] == "line":
                    gdf.plot(ax=ax, color=fc, linewidth=0.7)
                elif "Point" in (g.geom_type.iloc[0] if len(g) else "Point"):
                    sc = lyr["paint"].get("circle-stroke-color")
                    ec = [rgba(colour_for(sc, p)) for p in props] if sc else "none"
                    ax.scatter(g.x, g.y, s=5, c=fc, edgecolors=ec, linewidths=0.35)
                else:
                    gdf.plot(ax=ax, color=fc, linewidth=0)
                ax.set_xlim(minx, maxx)
                ax.set_ylim(miny, maxy)
                if k == 0:
                    ax.set_title(f"{cid}\n{styles[c]['title'][:38]}", fontsize=7)
    fig.tight_layout()
    fig.savefig(args.out)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
