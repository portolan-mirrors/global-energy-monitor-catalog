#!/usr/bin/env python3
"""Build the `gas-pipelines` collection: GEM Global Gas Infrastructure Tracker, gas pipelines.

    python3 tools/collections/build_gas-pipelines.py

Regenerates, from sources/ and staging/raw/ only: the GeoParquet, the PMTiles,
the map styles, collection.json, README.md, AGENTS.md and the thumbnail.
Every number quoted in the prose is computed here at build time.
"""
from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
import zipfile
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from gemcommon import coll_path  # noqa: E402
from gemcommon import catalog_dir, coll_url, publish_dir  # noqa: E402
from gemcommon import (  # noqa: E402
    ownership_dir, PUBLIC_BASE, PUBLISH, RAW, browser_url, snake, source_file, theme, tracker,
    write_collection, write_readme,
)

ID = "gas-pipelines"
T = tracker(ID)
BIN = Path(sys.executable).parent
OUT_DIR = publish_dir(ID)
PARQUET = OUT_DIR / f"{ID}.parquet"
PMTILES = OUT_DIR / f"{ID}.pmtiles"
COLL = catalog_dir(ID)
TMP = ROOT / "staging" / "tmp" / ID
RAW_DIR = RAW / Path(T["workbook"]).stem.replace("-", "-")
PUBLIC_URL = f"{coll_url(ID)}/{ID}.parquet"
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"
# `--max-zoom auto:N` stops at z4 for this layer (the sample is sparse), too coarse to inspect single
# pipelines, so the finest zoom is fixed. Maplibre overzooms past it.
MAX_ZOOM = 9
TYLERTOO_ATTRS = [
    "project_id", "pipeline_name", "segment_name", "status", "countries_or_areas",
    "start_year1", "capacity_bcm_y", "diameter", "diameter_max_mm", "length_merged_km",
    "route_accuracy", "parent", "crosses_border", "wiki",
]

# Typing decisions. Every other column stays text, exactly as GEM wrote it.
# '--' is GEM's "not available" placeholder in numeric columns; it becomes NULL.
NUM = {
    "LastUpdated": "date", "StartYear1": "int", "StartYear2": "int", "StartYear3": "int",
    "ShelvedYear": "int", "CancelledYear": "int", "StopYear": "int", "Capacity": "double",
    "CapacityBcm/y": "double", "CapacityBOEd": "double", "LengthKnownKm": "double",
    "LengthEstimateKm": "double", "LengthMergedKm": "double", "ProjectLevelCost": "double",
    "CostUSD": "double", "FIDYear": "int",
}
PLACEHOLDERS = ("--",)
RENAME = {"ParentEntityIDs": "parent_entity_ids", "OwnerEntityIDs": "owner_entity_ids", "CapacityBOEd": "capacity_boed"}
SQLTYPE = {"int": "int32", "double": "float64", "date": "date"}


def colname(header: str) -> str:
    if header in RENAME:
        return RENAME[header]
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", header)
    spaced = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", spaced)
    return snake(spaced)


def run(cmd: list, **kw) -> subprocess.CompletedProcess:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, text=True, **kw)


def con_spatial() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")
    return con


def gpkg_path() -> str:
    zpath = source_file(ID)
    with zipfile.ZipFile(zpath) as z:
        names = [n for n in z.namelist() if n.endswith(".gpkg") and not n.startswith("__MACOSX")]
    if len(names) != 1:
        raise SystemExit(f"expected one gpkg in {zpath}, found {names}")
    return f"/vsizip/{zpath}/{names[0]}"


def q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


# ---------------------------------------------------------------------------
# 1. GeoParquet
# ---------------------------------------------------------------------------
def build_parquet() -> dict:
    """Write the GeoParquet; return the facts the prose and tests quote."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    con = con_spatial()
    con.execute(f"CREATE TABLE s AS SELECT * FROM ST_Read({q(gpkg_path())})")
    desc = con.execute("DESCRIBE s").fetchall()
    headers = [r[0] for r in desc if r[0] not in ("fid", "geom")]
    facts: dict = {"headers": headers}
    n_src = con.execute("SELECT count(*) FROM s").fetchone()[0]
    facts["rows"] = n_src

    # --- geometry census -----------------------------------------------------
    facts["geom_types_src"] = dict(con.execute(
        "SELECT ST_GeometryType(geom), count(*) FROM s GROUP BY 1").fetchall())
    facts["empty_geom"] = con.execute("SELECT count(*) FROM s WHERE ST_IsEmpty(geom)").fetchone()[0]
    facts["null_geom_src"] = con.execute("SELECT count(*) FROM s WHERE geom IS NULL").fetchone()[0]
    facts["invalid_geom"] = con.execute(
        "SELECT count(*) FROM s WHERE NOT ST_IsEmpty(geom) AND NOT ST_IsValid(geom)").fetchone()[0]
    facts["has_z"] = con.execute("SELECT count(*) FROM s WHERE ST_HasZ(geom)").fetchone()[0]
    facts["repaired_to_empty"] = con.execute(
        "SELECT count(*) FROM s WHERE NOT ST_IsEmpty(geom) "
        "AND ST_IsEmpty(ST_CollectionExtract(ST_MakeValid(geom), 2))").fetchone()[0]
    facts["dropped_bad_coords"] = con.execute(
        "SELECT count(*) FROM s WHERE NOT ST_IsEmpty(geom) AND (ST_XMin(geom) < -180 OR ST_XMax(geom) > 180 "
        "OR ST_YMin(geom) < -90 OR ST_YMax(geom) > 90)").fetchone()[0]

    # --- which columns need a companion text column --------------------------
    def cast_expr(h: str, kind: str) -> str:
        col = f'"{h}"'
        base = f"nullif(nullif(trim({col}), ''), '--')"
        if kind == "date":
            return f"try_cast({base} AS DATE)"
        if kind == "int":
            return f"try_cast({base} AS INTEGER)"
        return f"try_cast({base} AS DOUBLE)"

    companions: dict[str, int] = {}
    for h, kind in NUM.items():
        n = con.execute(
            f'SELECT count(*) FROM s WHERE nullif(nullif(trim("{h}"), \'\'), \'--\') IS NOT NULL '
            f"AND {cast_expr(h, kind)} IS NULL").fetchone()[0]
        if n:
            companions[h] = n
    facts["companions"] = companions
    facts["placeholder_counts"] = {
        h: con.execute(f'SELECT count(*) FROM s WHERE trim("{h}") = \'--\'').fetchone()[0]
        for h in NUM}

    # --- column list ---------------------------------------------------------
    sel, colmap = [], []  # colmap: (published, source header, kind, derived?)
    for h in headers:
        name = colname(h)
        if h in NUM:
            sel.append(f'{cast_expr(h, NUM[h])} AS "{name}"')
            colmap.append((name, h, SQLTYPE[NUM[h]], False))
            if h in companions:
                sel.append(
                    f"CASE WHEN {cast_expr(h, NUM[h])} IS NULL "
                    f"THEN nullif(nullif(trim(\"{h}\"), ''), '--') END AS \"{name}_text\"")
                colmap.append((f"{name}_text", h, "string", False))
        else:
            sel.append(f'nullif("{h}", \'\') AS "{name}"')
            colmap.append((name, h, "string", False))
    dm = ("regexp_extract_all(\"Diameter\", '[0-9]+(?:[.][0-9]+)?')")
    sel.append(
        f"CASE WHEN lower(trim(\"DiameterUnits\")) IN ('in','mm') AND len({dm}) > 0 THEN "
        f"list_max(list_transform({dm}, x -> try_cast(x AS DOUBLE))) * "
        f"(CASE WHEN lower(trim(\"DiameterUnits\")) = 'in' THEN 25.4 ELSE 1.0 END) END AS diameter_max_mm")
    sel.append(
        "CASE WHEN \"CountriesOrAreas\" IS NULL OR trim(\"CountriesOrAreas\") = '' THEN NULL "
        "ELSE position(',' IN \"CountriesOrAreas\") > 0 END AS crosses_border")
    sel.append(
        "CASE WHEN ST_IsEmpty(geom) THEN NULL ELSE "
        "ST_Multi(ST_Force2D(ST_CollectionExtract(ST_MakeValid(geom), 2))) END AS geometry")

    raw_out = TMP / "unsorted.parquet"
    con.execute(f"COPY (SELECT {', '.join(sel)} FROM s ORDER BY fid) TO {q(str(raw_out))} "
                "(FORMAT parquet, COMPRESSION zstd)")
    PARQUET.unlink(missing_ok=True)
    run([BIN / "gpio", "sort", "hilbert", "--add-bbox", raw_out, PARQUET])
    raw_out.unlink(missing_ok=True)
    facts["colmap"] = colmap

    # --- comparison with the Data sheet of the workbook -------------------
    facts["workbook"] = compare_with_workbook(con, headers)
    return facts


def compare_with_workbook(con, headers: list[str]) -> dict:
    """Attribute differences between the gpkg and the Data sheet (workbook)."""
    sheet = RAW_DIR / "Data.parquet"
    if not sheet.exists():
        return {"available": False}
    w = duckdb.connect()
    w.execute(f"CREATE TABLE w AS SELECT * FROM read_parquet({q(str(sheet))})")
    wcols = [r[0] for r in w.execute("DESCRIBE w").fetchall()]
    out: dict = {"available": True, "rows_sheet": w.execute("SELECT count(*) FROM w").fetchone()[0],
                 "missing_in_sheet": [h for h in headers if h not in wcols],
                 "missing_in_gpkg": [c for c in wcols if c not in headers]}
    ids_g = {r[0] for r in con.execute("SELECT ProjectID FROM s").fetchall()}
    ids_w = {r[0] for r in w.execute("SELECT ProjectID FROM w").fetchall()}
    out["ids_only_gpkg"] = len(ids_g - ids_w)
    out["ids_only_sheet"] = len(ids_w - ids_g)
    # Compare every shared column by project id, normalising blanks, CR/LF and
    # numeric formatting (the gpkg stores numbers as text, e.g. 1350.0 vs 1350).
    con.execute("ATTACH ':memory:' AS x") if False else None
    gdf = con.execute(
        "SELECT * EXCLUDE (fid, geom) FROM s").df()
    wdf = w.execute("SELECT * FROM w").df()
    gdf = gdf.set_index("ProjectID")
    wdf = wdf.set_index("ProjectID")
    diffs: dict[str, dict] = {}
    for c in headers:
        if c == "ProjectID" or c not in wdf.columns:
            continue
        n = 0
        ex = None
        for pid, gv in gdf[c].items():
            if pid not in wdf.index:
                continue
            wv = wdf.at[pid, c]
            if not same(gv, wv):
                n += 1
                ex = ex or (pid, gv, None if wv != wv else wv)
        if n:
            diffs[c] = {"n": n, "example": ex}
    out["differences"] = diffs
    return out


def norm(v):
    if v is None or (isinstance(v, float) and v != v):
        return None
    s = str(v).replace("\r", "").strip()
    return s or None


def same(a, b) -> bool:
    a, b = norm(a), norm(b)
    if a == b:
        return True
    if a is None or b is None:
        return False
    try:
        return abs(float(a) - float(b)) < 1e-6
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# 2. PMTiles
# ---------------------------------------------------------------------------
def tylertoo_cmd() -> list:
    cmd = [BIN / "tylertoo", "tiles", PARQUET, PMTILES, "--layer-name", ID,
           "--max-zoom", str(MAX_ZOOM),
           # Lines are coloured by attribute, and merged lines keep one feature's attributes.
           "--no-coalesce-lines",
           # The bigger pipeline wins each thinning cell at low zoom.
           "--sort-key", "capacity_bcm_y", "--sort-direction", "desc",
           "--name", T["tracker_name"] + ", " + T["release"],
           "--description", "Gas transmission pipeline routes with status, capacity, diameter and route accuracy.",
           "--attribution", ATTRIBUTION,
           "--keep-overview", TMP / "overview.parquet",
           "--spill-dir", TMP / "spill", "--memory-limit", "700MB", "-f", "-q"]
    for a in TYLERTOO_ATTRS:
        cmd += ["--include-property", a]
    return cmd


def build_pmtiles() -> dict:
    (TMP / "spill").mkdir(parents=True, exist_ok=True)
    PMTILES.unlink(missing_ok=True)
    cmd = tylertoo_cmd()
    run(cmd)
    stats = json.loads(subprocess.run(
        [str(BIN / "tylertoo"), "stats", str(PMTILES), "--json"],
        check=True, capture_output=True, text=True).stdout)
    per_zoom = {z["z"]: z for z in stats["per_zoom"]}
    zs = sorted(per_zoom)
    # features in tiles per zoom
    layers_txt = subprocess.run([str(BIN / "tylertoo"), "stats", str(PMTILES), "--layers"],
                                check=True, capture_output=True, text=True).stdout
    feats = {}
    for line in layers_txt.split("Per layer:")[-1].splitlines():
        m = re.match(r"\s*(\d+)\s+\S+\s+([\d,]+)\s", line)
        if m:
            feats[int(m.group(1))] = int(m.group(2).replace(",", ""))

    ov = TMP / "overview.parquet"
    present = {}
    if ov.exists():
        present = dict(duckdb.connect().execute(
            f"SELECT level, count(DISTINCT project_id) FROM read_parquet({q(str(ov))}) GROUP BY 1").fetchall())
        ov.unlink()
    cmdline = "tylertoo " + " ".join(
        (a.name if isinstance(a, Path) and a.parent == BIN else
         ("<spill-dir>" if a == TMP / "spill" else
          ("<tmp>/overview.parquet" if a == TMP / "overview.parquet" else
          (f"{ID}.parquet" if a == PARQUET else (f"{ID}.pmtiles" if a == PMTILES else shlex.quote(str(a)))))))
        for a in cmd[1:])
    return {"zmin": zs[0], "zmax": zs[-1], "per_zoom": per_zoom, "feats": feats, "present": present,
            "size": PMTILES.stat().st_size, "cmdline": cmdline}


# ---------------------------------------------------------------------------
# 3. Styles
# ---------------------------------------------------------------------------
GREY = "#9aa5b1"
CAP = ["coalesce", ["get", "capacity_bcm_y"], 0]


def width_expr(scale: list | float = 1.0, base=None):
    """Zoom-interpolated width. Capacity (bcm/y) makes the strong trunk lines thicker."""
    k = base or ["step", CAP, 1.0, 1, 1.25, 10, 1.6, 30, 2.0]
    return ["interpolate", ["linear"], ["zoom"],
            1, ["*", 0.35, k], 5, ["*", 0.9, k], 8, ["*", 1.7, k], 12, ["*", 3.2, k]]


def nodata_layer(field: str) -> dict:
    """Thin grey lines for rows with no value in `field`, drawn under the classed lines,
    so the classed step starts at its first real band and the legend has no '< 0' entry."""
    return {"id": "pipelines-no-value", "type": "line", "source": "pipelines", "source-layer": ID,
            "filter": ["!", ["has", field]],
            "layout": {"line-cap": "round", "line-join": "round"},
            "paint": {"line-color": GREY, "line-opacity": 0.55,
                      "line-width": ["interpolate", ["linear"], ["zoom"], 1, 0.3, 5, 0.7, 8, 1.2, 12, 2.2]}}


def style_doc(title: str, color, *, sort_key=None, opacity=0.9, width=None, filt=None,
              extra_layers: list | None = None, dash=None, under: list | None = None) -> dict:
    src = {"type": "vector", "url": f"pmtiles://../{PMTILES.name}", "attribution": ATTRIBUTION}
    w = width or width_expr()
    casing_w = ["interpolate", ["linear"], ["zoom"], 1, 0.9, 5, 1.8, 8, 3.2, 12, 5.5]
    layout = {"line-cap": "round", "line-join": "round"}
    if sort_key is not None:
        layout["line-sort-key"] = sort_key
    # Casing is a soft halo in the same colour (not white): it works on light and dark basemaps,
    # and tools/thumbnail.py, which reads the first line layer's colour, then sees the real palette.
    casing = {"id": "pipelines-casing", "type": "line", "source": "pipelines", "source-layer": ID,
              "layout": {"line-cap": "round", "line-join": "round"},
              "paint": {"line-color": color, "line-opacity": (["*", 0.3, opacity] if isinstance(opacity, list) else 0.28),
                        "line-width": casing_w}}
    main = {"id": "pipelines", "type": "line", "source": "pipelines", "source-layer": ID,
            "layout": layout, "paint": {"line-color": color, "line-opacity": opacity, "line-width": w}}
    if dash:
        main["paint"]["line-dasharray"] = dash
    if filt:
        casing["filter"] = filt
        main["filter"] = filt
    layers = (under or []) + [casing, main] + (extra_layers or [])
    return {"version": 8, "name": title, "sources": {"pipelines": src}, "layers": layers}


def status_color():
    return ["match", ["get", "status"],
            "operating", "#2a7fb8", "construction", "#e03a1e", "proposed", "#ff9f1c",
            "shelved", "#8e9aaf", "cancelled", "#c3cad5", "mothballed", "#4fb3bf",
            "idled", "#86c9cf", "retired", "#52607a", "#e5e1d8"]


def stepped(field_expr, base, stops_colors):
    out = ["step", field_expr, base]
    for s, c in stops_colors:
        out += [s, c]
    return out


def make_styles() -> list[dict]:
    """Write the style JSON files; return write_collection style entries."""
    sd = COLL / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    for old in sd.glob("*.json"):
        old.unlink()
    sort_status = ["match", ["get", "status"], "operating", 0, "retired", 0, "mothballed", 1, "idled", 1,
                   "cancelled", 1, "shelved", 2, "proposed", 3, "construction", 4, 0]
    docs = []

    # 1. status (default)
    docs.append(("pipeline-status.json", "Pipeline status", True,
                 "Colour is project status: blue operating, red under construction, orange proposed, "
                 "slate grey shelved or cancelled, teal mothballed or idled, dark slate retired; "
                 "projects under development are drawn on top.",
                 style_doc("Pipeline status", status_color(), sort_key=sort_status)))

    # 2. capacity
    cap_colors = [(0, "#9ecae1"), (1, "#4eb3d3"), (3, "#2b8cbe"), (10, "#0868ac"), (30, "#08306b")]
    docs.append(("capacity.json", "Capacity (billion cubic metres per year)", False,
                 "Colour is capacity in bcm/y: light blue under 1, then 1 to 3, 3 to 10, 10 to 30, and "
                 "dark navy 30 or more; grey means GEM gives no capacity in bcm/y.",
                 style_doc("Capacity (billion cubic metres per year)",
                           stepped(["get", "capacity_bcm_y"], cap_colors[0][1], cap_colors[1:]),
                           sort_key=CAP, opacity=0.92, filt=["has", "capacity_bcm_y"],
                           under=[nodata_layer("capacity_bcm_y")])))

    # 3. diameter
    dia = ["get", "diameter_max_mm"]
    dia_colors = [(0, "#99d8c9"), (300, "#66c2a4"), (600, "#2ca25f"), (900, "#006d2c"), (1200, "#00441b")]
    dia_width = ["step", dia, 0.8, 300, 1.0, 600, 1.3, 900, 1.7, 1200, 2.1]
    docs.append(("diameter.json", "Pipe diameter (millimetres)", False,
                 "Colour is the largest diameter GEM lists, in mm: pale green under 300, then 300 to 600, "
                 "600 to 900, 900 to 1200, and dark green 1200 or more; grey means no usable diameter.",
                 style_doc("Pipe diameter (millimetres)", stepped(dia, dia_colors[0][1], dia_colors[1:]),
                           sort_key=dia, width=width_expr(base=dia_width), opacity=0.92,
                           filt=["has", "diameter_max_mm"], under=[nodata_layer("diameter_max_mm")])))

    # 4. era
    yr = ["get", "start_year1"]
    era_colors = [(1900, "#00204d"), (1970, "#31446b"), (1990, "#666970"), (2005, "#958f78"),
                  (2015, "#cbba69"), (2025, "#ffd21f")]
    docs.append(("start-year.json", "Start year (era)", False,
                 "Colour is the first start year: navy before 1970, then 1970 to 1989, 1990 to 2004, "
                 "2005 to 2014, 2015 to 2024, and bright yellow 2025 or later (planned or just started); "
                 "grey means no start year.",
                 style_doc("Start year (era)", stepped(yr, era_colors[0][1], era_colors[1:]), sort_key=yr,
                           opacity=0.92, filt=["has", "start_year1"], under=[nodata_layer("start_year1")])))

    # 5. route accuracy
    acc = ["match", ["get", "route_accuracy"],
           "very high (within meters)", "#08306b", "high", "#2171b5", "medium", "#6baed6",
           "low", "#f28e2b", "very low (straight line/schematic)", "#d7301f", "no route", GREY, GREY]
    acc_w = ["match", ["get", "route_accuracy"], "very low (straight line/schematic)", 0.6,
             "low", 0.8, "medium", 0.9, 1.1]
    docs.append(("route-accuracy.json", "How well is the route known?", False,
                 "Colour is GEM's route accuracy: navy and blue are traced in GIS or from a reliable source, "
                 "light blue is not a straight line but untraced, orange is a basic point-to-point connection, "
                 "and red is a straight line or schematic with no real alignment.",
                 style_doc("How well is the route known?", acc, width=width_expr(base=acc_w),
                           sort_key=["match", ["get", "route_accuracy"],
                                     "very low (straight line/schematic)", 0, "low", 1, "medium", 2, "high", 3, 4])))

    # 6. cross-border
    cb = ["case", ["==", ["get", "crosses_border"], True], "#e8590c", "#2f7f9d"]
    cb_w = ["case", ["==", ["get", "crosses_border"], True], 1.6, 1.0]
    docs.append(("cross-border.json", "Cross-border or domestic", False,
                 "Derived from GEM's countries column: orange pipelines list more than one country or area, "
                 "teal pipelines list a single one.",
                 style_doc("Cross-border or domestic", cb, width=width_expr(base=cb_w),
                           sort_key=["case", ["==", ["get", "crosses_border"], True], 1, 0], opacity=0.92)))

    # 7. development pipeline over faded operating context
    dev_col = ["match", ["get", "status"], "construction", "#d7261e", "proposed", "#ff9f1c", "#9fb4c4"]
    dev_w = ["match", ["get", "status"], "construction", 1.8, "proposed", 1.5, 0.8]
    dev_op = ["match", ["get", "status"], "construction", 1.0, "proposed", 0.95, 0.35]
    docs.append(("in-development.json", "What is being built or planned", False,
                 "Red lines are under construction and orange lines are proposed, drawn over pale blue-grey "
                 "context for every other status.",
                 style_doc("What is being built or planned", dev_col, width=width_expr(base=dev_w),
                           opacity=dev_op,
                           sort_key=["match", ["get", "status"], "construction", 2, "proposed", 1, 0])))

    entries = []
    for fname, title, default, desc, doc in docs:
        (sd / fname).write_text(json.dumps(doc, indent=2) + "\n")
        entries.append({"file": fname, "title": title, "description": desc, "default": default})
    return entries


def CAP_NULL():
    return ["coalesce", ["get", "capacity_bcm_y"], -1]


# ---------------------------------------------------------------------------
# 4. Column descriptions
# ---------------------------------------------------------------------------
# GEM's own definitions come from the Data_dictionary sheet at build time. These
# notes only record what the data shows or how this mirror stored the column.
NOTES = {
    "Wiki": "Link to the project's GEM.wiki page.",
    "StartYear1": "A few rows hold a range or phrase instead of a year; those are kept verbatim in start_year1_text.",
    "ShelvedYear": "Some rows hold a field name instead of a year in GEM's data; those are kept verbatim in shelved_year_text.",
    "Capacity": "Number as reported, in the unit given by capacity_units; a few rows hold text such as a range, kept verbatim in capacity_text.",
    "CapacityUnits": "Units are mixed (for example bcm/y, MMcf/d, MMSCMD, TJ/d); compare capacity_bcm_y, not capacity.",
    "CapacityBcm/y": "GEM writes -- where no conversion is possible; stored here as NULL.",
    "CapacityBOEd": "GEM writes -- where no conversion is possible; stored here as NULL.",
    "LengthKnownKm": "GEM writes -- where no published length is known; stored here as NULL.",
    "LengthEstimateKm": "GEM writes -- where there is no route to measure; stored here as NULL.",
    "LengthMergedKm": "GEM writes -- where neither length exists; stored here as NULL.",
    "CostUSD": "GEM writes -- where no cost is known; stored here as NULL.",
    "Diameter": "Text, because it can hold several values (separated by comma or slash) or a range; use diameter_max_mm for a single number.",
    "LastUpdated": "Stored as a date; one row has a malformed value that is kept verbatim in last_updated_text.",
    "ParentEntityIDs": "Separated by semicolons; a few rows hold the text unknown instead of an ID.",
    "OwnerEntityIDs": "Separated by semicolons; a few rows hold the text unknown instead of an ID.",
    "CountriesOrAreas": "Separated by commas, with inconsistent spacing.",
    "Status": "Lower case in the data.",
    "RouteAccuracy": "Lower case in the data.",
    "FIDStatus": "Vocabulary varies by release (seen: Pre-FID, FID, Yes, or free text); not a fixed enum, check the real values before filtering.",
    "PCI3": "Empty or yes.", "PCI4": "Empty or yes.", "PCI5": "Empty or yes.", "PCI6": "Empty or yes.",
}


def dictionary() -> dict[str, str]:
    path = RAW_DIR / "Data_dictionary.parquet"
    if not path.exists():
        return {}
    rows = duckdb.connect().execute(
        f"SELECT VariableName, Definition FROM read_parquet({q(str(path))})").fetchall()
    return {r[0]: re.sub(r"\s+", " ", (r[1] or "")).strip() for r in rows}


def columns_meta(facts: dict) -> list[dict]:
    d = dictionary()
    cols = []
    for name, header, typ, _ in facts["colmap"]:
        base = d.get(header)
        if name.endswith("_text") and name != colname(header):
            desc = (f"Text as written by GEM when the value in {colname(header)} is not a plain number or date "
                    f"(NULL otherwise). {facts['companions'].get(header, 0)} row(s).")
        else:
            desc = base if base else "GEM does not define this column in its data dictionary."
            if header in NOTES:
                desc += " " + NOTES[header]
        cols.append({"name": name, "type": typ, "description": f'{desc} Source column: "{header}".'})
    cols += [
        {"name": "diameter_max_mm", "type": "float64", "description":
         "Derived. The largest number found in diameter, converted to millimetres (inches times 25.4) when "
         "diameter_units is in or mm; NULL otherwise, including when units are blank. Source column: \"Diameter\" with \"DiameterUnits\"."},
        {"name": "crosses_border", "type": "bool", "description":
         "Derived. True when countries_or_areas lists more than one country or area (it contains a comma), "
         "false when it lists one. GEM does not publish this flag. Source column: \"CountriesOrAreas\"."},
        {"name": "geometry", "type": "geometry", "description":
         "Pipeline route as a MultiLineString in CRS84 (longitude, latitude). NULL where GEM supplies no route. "
         "Source: the geometry of the GEM GeoPackage; not a column of the workbook."},
        {"name": "bbox", "type": "struct", "description":
         "Bounding box covering column (xmin, ymin, xmax, ymax) of geometry, for spatial filtering. "
         "Derived. NULL where geometry is NULL."},
    ]
    return cols


# ---------------------------------------------------------------------------
# 5. Facts used in prose
# ---------------------------------------------------------------------------
def measure() -> dict:
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")
    f = q(str(PARQUET))
    m: dict = {}
    m["rows"], m["with_geom"] = con.execute(
        f"SELECT count(*), count(geometry) FROM read_parquet({f})").fetchone()
    m["no_geom"] = m["rows"] - m["with_geom"]
    m["projects"] = con.execute(f"SELECT count(DISTINCT project_id) FROM read_parquet({f})").fetchone()[0]
    m["status"] = dict(con.execute(
        f"SELECT status, count(*) FROM read_parquet({f}) GROUP BY 1 ORDER BY 2 DESC").fetchall())
    m["status_nogeom"] = dict(con.execute(
        f"SELECT status, count(*) FROM read_parquet({f}) WHERE geometry IS NULL GROUP BY 1 ORDER BY 2 DESC").fetchall())
    m["accuracy"] = dict(con.execute(
        f"SELECT route_accuracy, count(*) FROM read_parquet({f}) GROUP BY 1 ORDER BY 2 DESC").fetchall())
    m["accuracy_geom"] = dict(con.execute(
        f"SELECT route_accuracy, count(*) FROM read_parquet({f}) WHERE geometry IS NOT NULL GROUP BY 1").fetchall())
    m["no_route_with_geom"] = con.execute(
        f"SELECT count(*) FROM read_parquet({f}) WHERE route_accuracy = 'no route' AND geometry IS NOT NULL").fetchone()[0]
    m["route_type"] = dict(con.execute(
        f"SELECT route_type, count(*) FROM read_parquet({f}) WHERE geometry IS NULL GROUP BY 1 ORDER BY 2 DESC").fetchall())
    m["units"] = dict(con.execute(
        f"SELECT coalesce(capacity_units,'(blank)'), count(*) FROM read_parquet({f}) GROUP BY 1 ORDER BY 2 DESC").fetchall())
    m["cap_null"] = con.execute(f"SELECT count(*) FROM read_parquet({f}) WHERE capacity_bcm_y IS NULL").fetchone()[0]
    m["cap_max"] = con.execute(
        f"SELECT project_id, pipeline_name, capacity_bcm_y FROM read_parquet({f}) ORDER BY capacity_bcm_y DESC NULLS LAST LIMIT 1").fetchone()
    m["cap_q"] = con.execute(
        f"SELECT quantile_cont(capacity_bcm_y, [0.5, 0.9]) FROM read_parquet({f})").fetchone()[0]
    m["dia_n"] = con.execute(f"SELECT count(diameter_max_mm) FROM read_parquet({f})").fetchone()[0]
    m["dia_text_n"] = con.execute(f"SELECT count(*) FROM read_parquet({f}) WHERE diameter IS NOT NULL AND diameter_max_mm IS NULL").fetchone()[0]
    m["year_n"] = con.execute(f"SELECT count(start_year1) FROM read_parquet({f})").fetchone()[0]
    m["year_range"] = con.execute(f"SELECT min(start_year1), max(start_year1) FROM read_parquet({f})").fetchone()
    m["cross"] = con.execute(f"SELECT count(*) FROM read_parquet({f}) WHERE crosses_border").fetchone()[0]
    m["countries"] = con.execute(
        f"SELECT count(DISTINCT c) FROM (SELECT trim(unnest(string_split(countries_or_areas, ','))) c FROM read_parquet({f}))").fetchone()[0]
    m["fuel"] = dict(con.execute(f"SELECT fuel, count(*) FROM read_parquet({f}) GROUP BY 1").fetchall())
    m["km_operating"] = con.execute(
        f"SELECT round(sum(length_merged_km)) FROM read_parquet({f}) WHERE status = 'operating'").fetchone()[0]
    m["bbox"] = con.execute(
        f"SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) FROM read_parquet({f})").fetchone()
    m["updated_range"] = con.execute(
        f"SELECT min(last_updated), max(last_updated) FROM read_parquet({f})").fetchone()
    m["geom_types"] = dict(con.execute(
        f"SELECT ST_GeometryType(geometry), count(*) FROM read_parquet({f}) WHERE geometry IS NOT NULL GROUP BY 1").fetchall())
    own = ownership_dir() / "Gas_Pipeline_Ownership.parquet"
    m["ownership_join"] = None
    m["own_release"] = own.parent.name
    if own.exists():
        m["ownership_join"] = con.execute(
            f"SELECT count(DISTINCT p.project_id) FROM read_parquet({f}) p JOIN read_parquet({q(str(own))}) o "
            "ON o.ProjectID = p.project_id").fetchone()[0]
    return m


def pct(n, d):
    return f"{100 * n / d:.0f}%"


# ---------------------------------------------------------------------------
# 6. SQL recipes (run at build time against the local copy)
# ---------------------------------------------------------------------------
U = PUBLIC_URL
OWN_NOTE = ("GEM Entity IDs join to the Global Energy Ownership Tracker's `All_Entities` sheet "
            "(`Entity ID`); `ProjectID` joins to its `Gas_Pipeline_Ownership` sheet.")
RECIPES = [
    ("Pipeline length by status",
     "Kilometres and number of rows per status, using GEM's merged length (known length where published, "
     "otherwise the length measured on the route).",
     f"""SELECT status,
       count(*)                         AS rows,
       round(sum(length_merged_km))     AS km
FROM read_parquet('{U}')
GROUP BY status
ORDER BY km DESC NULLS LAST;"""),
    ("Pipelines in a bounding box (uses the bbox covering column)",
     "Everything whose route touches a box around the Mediterranean and central Europe. The comparison "
     "on `bbox` lets the reader skip row groups; the exact test follows.",
     f"""INSTALL spatial; LOAD spatial;
SELECT project_id, pipeline_name, status, countries_or_areas, capacity_bcm_y
FROM read_parquet('{U}')
WHERE bbox.xmin <= 20 AND bbox.xmax >= -10
  AND bbox.ymin <= 50 AND bbox.ymax >= 30
  AND ST_Intersects(geometry, ST_MakeEnvelope(-10, 30, 20, 50))
ORDER BY capacity_bcm_y DESC NULLS LAST
LIMIT 15;"""),
    ("Capacity in development, by country",
     "Planned and under-construction capacity in bcm/y, summed over the countries a project starts in. "
     "Projects with no bcm/y value are counted but add nothing to the sum.",
     f"""SELECT start_country_or_area,
       count(*)                          AS projects,
       count(capacity_bcm_y)             AS with_capacity,
       round(sum(capacity_bcm_y), 1)     AS bcm_per_year
FROM read_parquet('{U}')
WHERE status IN ('proposed', 'construction')
GROUP BY 1
ORDER BY bcm_per_year DESC NULLS LAST
LIMIT 15;"""),
    ("Join to GEM's owner entities",
     "Split `parent_entity_ids` (semicolon separated GEM Entity IDs, ordered like `parent`) into one row per "
     "parent entity, then rank the entities by operating pipeline length. " + OWN_NOTE,
     f"""WITH parents AS (
  SELECT project_id, length_merged_km, status,
         trim(unnest(string_split(parent_entity_ids, ';'))) AS entity_id
  FROM read_parquet('{U}')
  WHERE parent_entity_ids IS NOT NULL
)
SELECT entity_id, count(*) AS projects, round(sum(length_merged_km)) AS km
FROM parents
WHERE status = 'operating' AND entity_id LIKE 'E%'
GROUP BY 1
ORDER BY km DESC NULLS LAST
LIMIT 10;"""),
    ("How trustworthy are the routes in development?",
     "Rows per route accuracy for proposed and under-construction projects, with and without a drawn route. "
     "Low accuracy means a point-to-point line, not the real alignment.",
     f"""SELECT route_accuracy,
       count(*)                                   AS rows,
       count(*) FILTER (WHERE geometry IS NULL)   AS without_route
FROM read_parquet('{U}')
WHERE status IN ('proposed', 'construction')
GROUP BY 1
ORDER BY rows DESC;"""),
    ("Cross-border pipelines (derived flag)",
     "Operating pipelines that list more than one country or area, largest capacity first.",
     f"""SELECT project_id, pipeline_name, countries_or_areas, capacity_bcm_y, diameter, diameter_units
FROM read_parquet('{U}')
WHERE crosses_border AND status = 'operating'
ORDER BY capacity_bcm_y DESC NULLS LAST
LIMIT 10;"""),
    ("Rows with no route",
     "Projects GEM tracks without a route. They carry NULL geometry and bbox, so spatial queries skip them; "
     "list them with a plain filter.",
     f"""SELECT route_type, status, count(*) AS rows
FROM read_parquet('{U}')
WHERE geometry IS NULL
GROUP BY ALL
ORDER BY rows DESC;"""),
    ("Measured length against GEM's length",
     "Geodesic length of the drawn route against `length_estimate_km`. Flip coordinates because DuckDB "
     "spheroid functions expect latitude first.",
     f"""INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT project_id, pipeline_name, route_accuracy,
       round(ST_Length_Spheroid(ST_FlipCoordinates(geometry)) / 1000, 1) AS km_measured,
       length_estimate_km
FROM read_parquet('{U}')
WHERE geometry IS NOT NULL AND status = 'operating'
ORDER BY km_measured DESC
LIMIT 10;"""),
]


def local(sql: str) -> str:
    return sql.replace(PUBLIC_BASE + "/", PUBLISH.as_posix() + "/")


def test_recipes() -> None:
    for title, _, sql in RECIPES:
        con = duckdb.connect()
        # DuckDB runs a multi-statement string and returns the last result.
        rows = con.execute(local(sql)).fetchall()
        if not rows:
            raise SystemExit(f"recipe returned no rows: {title}")
        print(f"recipe ok ({len(rows)} rows): {title}")


# ---------------------------------------------------------------------------
# 7. Prose
# ---------------------------------------------------------------------------
def fmt_counts(d: dict, sep="; ") -> str:
    return sep.join(f"{k} {v:,}" for k, v in d.items())


def release_caveat(page: str | None) -> str:
    base = (f"This mirror holds the **{T['release']}** release of the pipeline data. ")
    page = T.get("page_release_at_build")
    if page and page != T["release"]:
        return (base + f"GEM's [tracker page]({T['tracker_page']}) lists a newer pipeline release ({page}), "
                "so this is **not the latest**; a refresh is pending.")
    return (base + f"GEM updates pipelines about once a year; check the [tracker page]({T['tracker_page']}) "
            "for a newer release. The repository's weekly release check opens an issue when one appears.")


def write_collection_json(facts, m, tiles, entries, page) -> None:
    n, g = m["rows"], m["with_geom"]
    lo, hi = m["year_range"]
    desc = f"""Gas transmission pipelines, mirrored from [Global Energy Monitor's]({T['tracker_page']}) Global Gas Infrastructure Tracker, {T['release']} release. GEM runs pipelines, LNG terminals and LNG carriers as one tracker (GGIT); this collection mirrors only the pipelines, each row one pipeline project or segment ({n:,} rows); {g:,} have a drawn route and {n - g:,} do not, because GEM tracks projects whose route is unavailable. Columns carry status, capacity (reported unit and bcm/y), length, diameter, owners and parents, start and end places, and GEM's route accuracy. Use `project_id` to join to GEM's ownership data. Route precision varies from traced alignments to straight lines between endpoints. Open it in the [data browser]({browser_url(f'{coll_path(ID)}/collection.json')}). Read [AGENTS.md](AGENTS.md) before querying: it lists the quirks and tested DuckDB queries. {release_caveat(page)}"""
    kw = ["gas", "pipelines", "natural gas", "transmission pipelines", "midstream", "GGIT",
          "Global Gas Infrastructure Tracker", "status", "operating", "proposed", "construction",
          "shelved", "cancelled", "mothballed", "retired", "idled", "route accuracy",
          "capacity", "bcm/y", "Projects of Common Interest", "final investment decision",
          "Global Energy Monitor"]
    write_collection(
        collection_id=ID,
        title=f"Global Gas Infrastructure Tracker: gas pipelines ({T['release']})",
        description=desc, keywords=kw, bbox=list(m["bbox"]),
        release_date=T["release_date"], row_count=n, columns=columns_meta(facts),
        data_path=PARQUET, data_title="Gas pipelines (GeoParquet)",
        pmtiles_path=PMTILES, pmtiles_title="Gas pipelines (PMTiles vector tiles)",
        styles=entries)
    patch_collection_json(m)


def patch_collection_json(m) -> None:
    """Post-process what the shared writer cannot express: asset descriptions and the
    web-map-links extension that the rel:'pmtiles' link needs."""
    path = catalog_dir(ID) / "collection.json"
    coll = json.loads(path.read_text())
    ext = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"
    if ext not in coll["stac_extensions"]:
        coll["stac_extensions"].append(ext)
    a = coll["assets"]
    a["data"]["description"] = (
        f"GeoParquet 1.1 table of all {m['rows']:,} pipeline rows (CRS84, WKB MultiLineString, bbox covering "
        f"column, zstd, Hilbert-sorted). Rows without a drawn route have NULL geometry. Use this for analysis.")
    a["pmtiles"]["description"] = (
        f"Vector tiles of the {m['with_geom']:,} rows that have a route, layer `{ID}`, for map display. "
        "Carries a subset of columns; query the GeoParquet for the rest.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "Preview image rendered from the default map style."
    path.write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")


def agents_md(facts, m, tiles, page) -> str:
    wb = facts["workbook"]
    n = m["rows"]
    lo, hi = m["year_range"]
    cap = m["cap_max"]
    dif = wb.get("differences", {})
    # GEM's Data_dictionary sheet still documents this dropdown (checked at build time against
    # the raw sheet, not hardcoded as a count): proposed, construction, operating, shelved,
    # cancelled, idle, mothballed, retired, N/A, mixed status. Flag any status value this
    # release actually holds that falls outside that documented list, with its measured count.
    STD_STATUS = {"proposed", "construction", "operating", "shelved", "cancelled", "idle",
                  "mothballed", "retired", "n/a", "mixed status"}
    extra_status = {k: v for k, v in m["status"].items() if k not in STD_STATUS}
    extra_status_txt = (
        f" This release holds {fmt_counts(extra_status)} that GEM's own dropdown list does not "
        "name (it still lists `idle` and `mixed status`, not `idled`); treat the vocabulary as "
        "release-specific, not a fixed enum." if extra_status else "")
    if wb.get("available"):
        if dif:
            diff_txt = "; ".join(
                f"`{colname(c)}` differs in {v['n']} row(s)" for c, v in dif.items())
            wb_line = (f"The GeoPackage and the Data sheet of the workbook hold the same {wb['rows_sheet']:,} "
                       f"`ProjectID`s and the same columns. Values match after ignoring blanks, line endings and "
                       f"number formatting, except: {diff_txt} (GeoPackage text `N/A` where the workbook is blank; "
                       "a carriage return where the workbook has a newline). This mirror keeps the GeoPackage text.")
        else:
            wb_line = f"The GeoPackage and the Data sheet hold identical values for all {wb['rows_sheet']:,} rows."
    else:
        wb_line = "The workbook was not available at build time, so the GeoPackage was not compared with it."
    unit_txt = ", ".join(f"`{k}` {v:,}" for k, v in list(m["units"].items())[:8])
    acc_txt = "; ".join(f"`{k}` {v:,}" for k, v in m["accuracy"].items())
    ng_status = ", ".join(f"{k} {v:,}" for k, v in m["status_nogeom"].items())
    ng_type = ", ".join(f"`{k}` {v:,}" for k, v in m["route_type"].items())
    recipes = "\n\n".join(
        f"### {t}\n\n{d}\n\n```sql\n{sql}\n```" for t, d, sql in RECIPES)
    comp_txt = ", ".join(f"`{colname(h)}_text` ({c} row(s))" for h, c in facts["companions"].items())
    return f"""# Agent guide: gas pipelines

{release_caveat(page)}

## What a row is

One row is one **pipeline project or segment** tracked by GEM, {n:,} rows and {m['projects']:,} distinct `project_id` values (so `project_id` is a unique key here). GEM says `project_id` is "a unique ID for each project"; phases, segments and expansions of one pipeline system get their own `project_id` but share `pipeline_name`. Group on `pipeline_name` to roll a system up, but expect near-duplicate names.

Join keys:

- `project_id` joins to the `ProjectID` column of the `Gas_Pipeline_Ownership` sheet of GEM's [Global Energy Ownership Tracker](../../finance-and-corporates/energy-ownership/README.md) ({m['ownership_join']:,} of these projects appear in the `{m['own_release']}` ownership workbook staged at build time; the Ownership Tracker is a different release from this file, so some projects will not match). The [gas finance](../../finance-and-corporates/gas-finance/README.md) collection also carries financing data keyed to GEM entities.
- `parent_entity_ids` and `owner_entity_ids` hold GEM Entity IDs (`E100...`, separated by `;`) for the parent and owner companies, in the same order as the names in `parent` and `owner`. They join to `Entity ID` in the Ownership Tracker's `All_Entities` sheet. The text `unknown` appears instead of an ID in some rows; filter with `LIKE 'E%'`.
- `wiki` links the project's [GEM.Wiki](https://www.gem.wiki/) page. GEM does not publish IDs that link pipelines to its other trackers (power, LNG, coal); the [LNG terminals](../lng-terminals/README.md) and [LNG carriers](../lng-carriers/README.md) collections, GGIT's other two parts, each have their own `ProjectID` series that does not cross-reference this one.

## Geometry and CRS

- CRS is OGC:CRS84 (longitude, latitude, WGS 84). The GeoParquet column is `geometry`, WKB, normalised to **MultiLineString** ({fmt_counts(m['geom_types'])}). The GeoPackage held LineString, MultiLineString and empty geometry collections; every line was wrapped as a MultiLineString without moving a vertex.
- **{m['no_geom']:,} of {n:,} rows have NULL `geometry` and NULL `bbox`.** In the source these were empty GeometryCollections. GEM tracks them without a route: `route_accuracy` is `no route` for {m['accuracy'].get('no route', 0):,} rows in all (route type for the null-geometry rows: {ng_type}). Status of the null-geometry rows: {ng_status}. They are kept so counts and attribute totals match GEM's workbook; the tiles carry only the {m['with_geom']:,} rows that have a route. GeoParquet 1.1, gpio, tylertoo and rashid all accept null geometry rows (tylertoo skips them with a warning).
- {facts['invalid_geom']} source geometries were invalid ("too few points in geometry component": single-vertex parts). `ST_MakeValid` turned them into geometry collections of points and lines; the points were dropped with `ST_CollectionExtract(..., 2)` so only the line parts remain. No feature became empty ({facts['repaired_to_empty']}). {facts['has_z']} feature carried a Z coordinate that was all zero; Z is dropped.
- Rows dropped for missing or invalid coordinates: **{facts['dropped_bad_coords']}** (none; the {m['no_geom']:,} null-geometry rows are kept).
- Routes are not surveyed centrelines. GEM traces maps in QGIS where it can find them and otherwise draws a straight line or a curve with a few midpoints. Read `route_accuracy`: {acc_txt}. Definitions from GEM: `very low (straight line/schematic)` is a basic point A to point B connection with no real alignment, `low` follows the general path of the real alignment but is only coarsely or partially traced, `medium` is not straight but not traced, `high` was traced in GIS or taken from a reliable shapefile, `very high (within meters)` is the best class, `no route` means there is no route (unavailable, or a capacity or directionality expansion). GEM caps unbuilt pipelines (proposed, shelved, cancelled or under construction) at `medium`; `high` and `very high` are reserved for routes that are built or traceable from satellite imagery.

## Quirks

- **Status vocabulary** (lower case): {fmt_counts(m['status'])}. GEM's definitions: Proposed (announced), Construction (site work begun), Shelved (two years without development, or announced shelved), Cancelled (four years without development, or announced), Operating, Idled (once operating, unused, not formally mothballed), Mothballed (formally offline, not decommissioned), Retired (decommissioned).{extra_status_txt}
- **Mixed capacity units.** `capacity` is in the unit named by `capacity_units` ({unit_txt}). Compare `capacity_bcm_y`, GEM's conversion to billion cubic metres per year; it is NULL for {m['cap_null']:,} rows (GEM wrote `--`). The largest value is {cap[1]} ({cap[0]}) at {cap[2]:,.0f} bcm/y; check its reported `capacity` and `capacity_units` against GEM's wiki page before using it, because it is far above every other row (the median is {m['cap_q'][0]:.1f} bcm/y and the 90th percentile {m['cap_q'][1]:.1f}).
- **Text in numeric columns.** GEM's `--` becomes NULL in `capacity_bcm_y`, `capacity_boed`, `length_*_km` and `cost_usd`. Values that were neither numbers nor `--` are kept as text in companion columns: {comp_txt}.
- **Diameter** is text (several values, ranges, `a/b`). `diameter_units` is `in` or `mm`, or blank. `diameter_max_mm` is a **derived** number, available for {m['dia_n']:,} rows; {m['dia_text_n']:,} rows have a diameter but no usable unit.
- **Start year**: `start_year1` is populated for {m['year_n']:,} rows, from {lo} to {hi}. Planned years in the future are targets, not facts.
- **Fuel**: {fmt_counts(m['fuel'])}. GEM's dictionary also lists Hydrogen and Gas and Hydrogen, but this release has no such rows.
- **Cross-border** (`crosses_border`) is derived from the comma in `countries_or_areas`; spellings are not normalised (for example `Egypt,Cyprus` has no space). {m['cross']:,} rows are flagged.
- **Length totals**: per GEM's dictionary, rows whose `route_type` is `Included in other ProjectID` have a route that is part of another project, and their length is not included in GEM's overall totals; exclude them when summing length. This file may not match the totals on GEM's tracker page if that page describes a newer release.
- **Comparison with the workbook.** {wb_line}
- **Dates**: `last_updated` ranges from {m['updated_range'][0]} to {m['updated_range'][1]}; it is the researcher's check date, not a build date.
- **Browser limitation.** Lines are drawn with `line` layers, and the Portolan data browser derives a legend only from `circle` or `fill` layers. No style here shows an automatic legend. The colour key for each style is in its description (see the README "Map styles" table and the style `description` in `collection.json`).
- Tiles carry only: {', '.join(f'`{a}`' for a in TYLERTOO_ATTRS)}. For anything else query the GeoParquet.

## Recipes

All run as written in DuckDB. They read the public URL of the data.

{recipes}

## How this was built

`python tools/collections/build_{ID}.py` regenerates everything from `sources/{T['file']}` and the workbook's data dictionary. Steps: read the GeoPackage layer with DuckDB spatial through `/vsizip/`; cast numeric columns with `try_cast` (blank and `--` become NULL, odd text goes to `*_text`); `ST_MakeValid`, keep lines, `ST_Multi`; write with zstd; `gpio sort hilbert --add-bbox`; then tiles with

```
{tiles['cmdline']}
```

Result: zoom {tiles['zmin']} to {tiles['zmax']}, {tiles['size'] / 1e6:.1f} MB. Tile sizes at z0 to z3 (largest tile, gzip): {', '.join(f"z{z} {tiles['per_zoom'][z]['max_bytes'] / 1024:.0f} KB" for z in range(4))}. `--no-coalesce-lines` keeps each pipeline's own attributes (merged lines would keep only one feature's); `--sort-key capacity_bcm_y` lets the bigger pipeline win each thinning cell at low zoom. At z0 to z3 tylertoo thins to {tiles['feats'].get(0, 0):,} to {tiles['feats'].get(3, 0):,} line features; distinct pipelines present per zoom (of {m['with_geom']:,} routes): {', '.join(f"z{z} {c:,}" for z, c in sorted(tiles['present'].items()))}.

## Citation and license

{T.get('citation') or ''} Licensed CC BY 4.0. Attribute Global Energy Monitor. This is a mirror; the authoritative source is the [tracker page]({T['tracker_page']}).
"""


# ---------------------------------------------------------------------------
# 8. Main
# ---------------------------------------------------------------------------
def readme_body(facts, m, page) -> str:
    th = theme(ID)
    n, g = m["rows"], m["with_geom"]
    dev = m["status"].get("proposed", 0) + m["status"].get("construction", 0)
    op = m["status"].get("operating", 0)
    return f"""Gas transmission pipelines from Global Energy Monitor's Global Gas Infrastructure Tracker, for anyone who wants to map where gas pipelines run, which are operating, being built or only proposed, and who owns them. A row is one pipeline project or segment: {n:,} rows, of which {op:,} are operating and {dev:,} are proposed or under construction. {g:,} rows have a drawn route as a line; {m['no_geom']:,} are tracked without one and keep a NULL geometry, so they appear in the table but not on the map. Columns give status, capacity in the reported unit and in bcm/y, length, diameter, owners, parent companies and GEM's route accuracy. `project_id`, `owner_entity_ids` and `parent_entity_ids` join to GEM's ownership data.

GEM runs pipelines, LNG terminals and LNG carriers as one research effort, the [Global Gas Infrastructure Tracker]({T['tracker_page']}) (GGIT): a shared lede describes it as gathering asset-level data on gas transmission pipeline projects and liquefied natural gas import and export terminals, with LNG carriers tracked as a distinct sub-tracker. This catalog mirrors GGIT as three separate collections, because each has its own geometry and its own row unit: a pipeline route is a line, a terminal is a point, and a carrier is a vessel, not a place. This collection holds only the pipelines; see [LNG terminals](../lng-terminals/README.md) and [LNG carriers](../lng-carriers/README.md) for the rest of GGIT. GEM does not publish a capacity or length cutoff for which pipeline projects it includes; it follows transmission pipelines from proposal through retirement wherever it can document one.

**Caveats.**

- {release_caveat(page)}
- Route quality varies: {m['accuracy_geom'].get('low', 0):,} of the drawn routes are rated `low`, meaning a straight or lightly curved connection between endpoints, not the real alignment. See `route_accuracy`.
- Capacity is given in mixed units; use `capacity_bcm_y`, which is empty for {m['cap_null']:,} rows.
- Line layers have no automatic legend in the data browser; each style's colour key is written in the table below.
- Read the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

Related collections in this catalog: [LNG terminals](../lng-terminals/README.md) and [LNG carriers](../lng-carriers/README.md)
(the rest of GGIT), [oil and NGL pipelines](../oil-ngl-pipelines/README.md) (the other midstream route collection),
[oil and gas extraction](../oil-gas-extraction/README.md) (the fields this gas comes from) and
[oil and gas plants](../oil-gas-plants/README.md) (the plants that burn it), and the
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) and
[gas finance](../../finance-and-corporates/gas-finance/README.md) collections that `owner_entity_ids` and
`parent_entity_ids` join to.

## More from GEM

- [Global Gas Infrastructure Tracker]({T['tracker_page']}) — GEM's tracker page, with the interactive map,
  dashboard, methodology and release notes.
- [{th['title']}]({th['gem_page']}) — GEM's theme page for oil and gas.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual pipelines and companies.
- Related GEM trackers: [Global Oil and Gas Plant Tracker]({tracker('oil-gas-plants')['tracker_page']}),
  [Global Oil and Gas Extraction Tracker]({tracker('oil-gas-extraction')['tracker_page']}),
  [Global Oil Infrastructure Tracker]({tracker('oil-ngl-pipelines')['tracker_page']})."""


def main() -> int:
    for p in (COLL, OUT_DIR, TMP):
        p.mkdir(parents=True, exist_ok=True)
    facts = build_parquet()
    tiles = build_pmtiles()
    entries = make_styles()
    m = measure()
    page = T.get("page_release_at_build")
    (COLL / "thumbnail.png").unlink(missing_ok=True)
    write_collection_json(facts, m, tiles, entries, page)
    # Thumbnail: needs the default style; framed on Eurasia where the network is densest.
    run([sys.executable, ROOT / "tools" / "thumbnail.py", ID, "--window=-20,0,140,62"])
    write_collection_json(facts, m, tiles, entries, page)  # registers the thumbnail asset
    (COLL / "AGENTS.md").write_text(agents_md(facts, m, tiles, page))
    write_readme(ID, readme_body(facts, m, page))
    test_recipes()
    run([sys.executable, ROOT / "tools" / "make_catalog.py"])
    print(json.dumps({"rows": m["rows"], "with_geom": m["with_geom"], "parquet_bytes": PARQUET.stat().st_size,
                      "pmtiles_bytes": tiles["size"], "zoom": [tiles["zmin"], tiles["zmax"]],
                      "z0_3_max_bytes": [tiles["per_zoom"][z]["max_bytes"] for z in range(4)],
                      "present": tiles["present"], "page_release": page}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
