#!/usr/bin/env python3
"""Render a collection's thumbnail from its own default style.

    python3 tools/thumbnail.py <collection-id> [--window minx,miny,maxx,maxy]

Reads catalog/<id>/styles/<default>.json, takes the colour expression of its
first circle, line or fill layer (a `match`, `step` or plain colour), and
colours every feature in the published GeoParquet by it, over Natural Earth
1:50m land. The image therefore agrees with the legend the browser derives
from the same expression. It is a matplotlib render, not MapLibre: no
basemap tiles, and point sizes and line widths are approximations.

Output: catalog/<id>/thumbnail.png, 3:2 to match the browser card.
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import geopandas as gpd  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gemcommon import CATALOG, PUBLISH, TOOLS, coll_path  # noqa: E402

LAND_ZIP = TOOLS / ".cache" / "ne_land.zip"
LAND_URL = "https://naciscdn.org/naturalearth/50m/physical/ne_50m_land.zip"


def land() -> gpd.GeoDataFrame:
    if not LAND_ZIP.exists():
        import urllib.request
        LAND_ZIP.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(LAND_URL, LAND_ZIP)
    with zipfile.ZipFile(LAND_ZIP):
        pass
    return gpd.read_file(f"zip://{LAND_ZIP}!ne_50m_land.shp")


def colour_for(expr, props: dict) -> str:
    """Evaluate the subset of MapLibre expressions the styles use."""
    if isinstance(expr, str):
        return expr
    op = expr[0]
    if op == "match":
        value = getter(expr[1], props)
        pairs = expr[2:-1]
        for i in range(0, len(pairs), 2):
            keys = pairs[i] if isinstance(pairs[i], list) else [pairs[i]]
            if value in keys:
                return pairs[i + 1]
        return expr[-1]
    if op == "step" and expr[1] == ["zoom"]:
        # zoom-wrapped ramps: render the finest branch
        return colour_for(expr[-1], props)
    if op == "step":
        value = getter(expr[1], props)
        out = expr[2]
        if value is None:
            return out
        for i in range(3, len(expr) - 1, 2):
            if value >= expr[i]:
                out = expr[i + 1]
        return out
    if op == "case":
        return expr[-1] if isinstance(expr[-1], str) else "#888888"
    return "#888888"


def getter(g, props):
    if isinstance(g, list):
        if g[0] == "get":
            return props.get(g[1])
        if g[0] == "coalesce":
            for x in g[1:]:
                v = getter(x, props)
                if v is not None:
                    return v
            return None
        if g[0] in ("to-number", "number"):
            v = getter(g[1], props)
            try:
                return float(v)
            except (TypeError, ValueError):
                return None
        return None
    return g


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("collection")
    ap.add_argument("--window", default="-180,-60,180,80")
    ap.add_argument("--size", type=float, default=1.2, help="point size")
    args = ap.parse_args()

    # A builder passes the short collection id; the files live under the theme.
    cid = args.collection if "/" in args.collection else coll_path(args.collection)

    coll = json.loads((CATALOG / cid / "collection.json").read_text())
    default = next(a for a in coll["assets"].values() if "default" in a.get("roles", []))
    style = json.loads((CATALOG / cid / default["href"]).read_text())
    layer = next(lyr for lyr in style["layers"] if lyr["type"] in ("circle", "line", "fill"))
    key = {"circle": "circle-color", "line": "line-color", "fill": "fill-color"}[layer["type"]]
    expr = layer["paint"][key]

    data = PUBLISH / cid / Path(coll["assets"]["data"]["href"]).name
    gdf = gpd.read_parquet(data)
    if "filter" in layer:
        pass  # thumbnails draw everything the default layer colours
    cols = [c for c in gdf.columns if c != "geometry"]
    gdf["_c"] = [colour_for(expr, dict(zip(cols, row))) for row in gdf[cols].itertuples(index=False)]

    minx, miny, maxx, maxy = map(float, args.window.split(","))
    fig = plt.figure(figsize=(6, 4), dpi=150)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_facecolor("#dfe6ec")
    land().plot(ax=ax, color="#f6f4ef", edgecolor="#c9c4b8", linewidth=0.2)
    gtype = gdf.geometry.geom_type.iloc[0] if len(gdf) else "Point"
    if "Line" in gtype:
        gdf.plot(ax=ax, color=gdf["_c"], linewidth=0.5)
    elif "Polygon" in gtype:
        gdf.plot(ax=ax, color=gdf["_c"], linewidth=0)
    else:
        gdf.plot(ax=ax, color=gdf["_c"], markersize=args.size, linewidth=0)
    w, h = maxx - minx, maxy - miny
    if w / h > 1.5:
        cy = (miny + maxy) / 2
        miny, maxy = cy - w / 3, cy + w / 3
    else:
        cx = (minx + maxx) / 2
        minx, maxx = cx - h * 0.75, cx + h * 0.75
    ax.set_xlim(minx, maxx)
    ax.set_ylim(miny, maxy)
    ax.set_axis_off()
    out = CATALOG / cid / "thumbnail.png"
    fig.savefig(out, dpi=150)
    print(f"wrote {out} ({out.stat().st_size // 1024} KB) from {default['href']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
