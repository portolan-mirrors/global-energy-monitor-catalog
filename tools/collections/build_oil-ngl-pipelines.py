#!/usr/bin/env python3
"""Build the `oil-ngl-pipelines` collection: GEM Global Oil Infrastructure Tracker, oil and NGL pipelines.

    python3 tools/collections/build_oil-ngl-pipelines.py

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
    ownership_dir, PUBLIC_BASE, PUBLISH, browser_url, raw_dir, snake, source_file, theme,
    tracker, write_collection, write_readme,
)

ID = "oil-ngl-pipelines"
T = tracker(ID)
BIN = Path(sys.executable).parent
OUT_DIR = publish_dir(ID)
PARQUET = OUT_DIR / f"{ID}.parquet"
PMTILES = OUT_DIR / f"{ID}.pmtiles"
COLL = catalog_dir(ID)
TMP = ROOT / "staging" / "tmp" / ID
RAW_DIR = raw_dir(ID)
PUBLIC_URL = f"{coll_url(ID)}/{ID}.parquet"
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"
# `--max-zoom auto:N` stops too coarse to inspect single pipelines, so the finest zoom is fixed.
# MapLibre overzooms past it.
MAX_ZOOM = 9
TYLERTOO_ATTRS = [
    "project_id", "pipeline_name", "segment_name", "fuel", "status", "countries_or_areas",
    "start_year1", "capacity_boed", "diameter", "diameter_max_mm", "length_merged_km",
    "route_accuracy", "owner", "owner_entity_ids", "crosses_border", "wiki",
]

# Typing decisions. Every other column stays text, exactly as GEM wrote it.
# '--' is GEM's "not available" placeholder in numeric columns; it becomes NULL. Commas are
# GEM's thousands separator in Capacity and Cost; they are stripped before casting.
NUM = {
    "LastUpdated": "date", "ProposalYear": "int", "ConstructionYear": "int",
    "StartYear1": "int", "StartYear2": "int", "StartYear3": "int",
    "CancelledYear": "int", "StopYear": "int", "ShelvedYear": "int",
    "Capacity": "double", "CapacityBOEd": "double",
    "LengthKnown": "double", "LengthKnownKm": "double",
    "LengthEstimateKm": "double", "LengthMergedKm": "double",
    "CostUSD": "double", "CostEuro": "double", "Cost": "double",
}
PLACEHOLDERS = ("--",)
RENAME = {"OwnerEntityIDs": "owner_entity_ids", "CapacityBOEd": "capacity_boed"}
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
    """Path, inside the zip, to the single GeoPackage member that holds the geometry.

    Never extracted to disk: DuckDB spatial (via GDAL's /vsizip/) reads straight out of
    sources/<zip>, so the GPKG is never copied, committed or published.
    """
    zpath = source_file(ID)
    with zipfile.ZipFile(zpath) as z:
        names = [n for n in z.namelist() if n.endswith(".gpkg") and not n.startswith("__MACOSX")]
    if len(names) != 1:
        raise SystemExit(f"expected one gpkg in {zpath}, found {names}")
    if names[0] != T["gpkg_member"]:
        raise SystemExit(f"gpkg member {names[0]} does not match sources.json gpkg_member {T['gpkg_member']}")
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
    facts["empty_geom"] = con.execute("SELECT count(*) FROM s WHERE NOT geom IS NULL AND ST_IsEmpty(geom)").fetchone()[0]
    facts["null_geom_src"] = con.execute("SELECT count(*) FROM s WHERE geom IS NULL").fetchone()[0]
    facts["invalid_geom"] = con.execute(
        "SELECT count(*) FROM s WHERE geom IS NOT NULL AND NOT ST_IsEmpty(geom) AND NOT ST_IsValid(geom)").fetchone()[0]
    facts["has_z"] = con.execute("SELECT count(*) FROM s WHERE geom IS NOT NULL AND ST_HasZ(geom)").fetchone()[0]
    facts["repaired_to_empty"] = con.execute(
        "SELECT count(*) FROM s WHERE geom IS NOT NULL AND NOT ST_IsEmpty(geom) "
        "AND ST_IsEmpty(ST_CollectionExtract(ST_MakeValid(geom), 2))").fetchone()[0]
    facts["dropped_bad_coords"] = con.execute(
        "SELECT count(*) FROM s WHERE geom IS NOT NULL AND NOT ST_IsEmpty(geom) AND (ST_XMin(geom) < -180 "
        "OR ST_XMax(geom) > 180 OR ST_YMin(geom) < -90 OR ST_YMax(geom) > 90)").fetchone()[0]

    # --- which columns need a companion text column --------------------------
    def cast_expr(h: str, kind: str) -> str:
        col = f'"{h}"'
        base = f"nullif(nullif(trim(replace({col}, ',', '')), ''), '--')"
        if kind == "date":
            return f"try_cast({base} AS DATE)"
        if kind == "int":
            return f"try_cast({base} AS INTEGER)"
        return f"try_cast({base} AS DOUBLE)"

    companions: dict[str, int] = {}
    for h, kind in NUM.items():
        n = con.execute(
            f"SELECT count(*) FROM s WHERE nullif(nullif(trim(replace(\"{h}\", ',', '')), ''), '--') IS NOT NULL "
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
                    f"THEN nullif(nullif(trim(replace(\"{h}\", ',', '')), ''), '--') END AS \"{name}_text\"")
                colmap.append((f"{name}_text", h, "string", False))
        else:
            sel.append(f'nullif("{h}", \'\') AS "{name}"')
            colmap.append((name, h, "string", False))
    dm = "regexp_extract_all(\"Diameter\", '[0-9]+(?:[.][0-9]+)?')"
    sel.append(
        f"CASE WHEN lower(trim(\"DiameterUnits\")) IN ('in','mm') AND len({dm}) > 0 THEN "
        f"list_max(list_transform({dm}, x -> try_cast(x AS DOUBLE))) * "
        f"(CASE WHEN lower(trim(\"DiameterUnits\")) = 'in' THEN 25.4 ELSE 1.0 END) END AS diameter_max_mm")
    sel.append(
        "CASE WHEN \"CountriesOrAreas\" IS NULL OR trim(\"CountriesOrAreas\") = '' THEN NULL "
        "ELSE position(',' IN \"CountriesOrAreas\") > 0 END AS crosses_border")
    sel.append(
        "CASE WHEN geom IS NULL OR ST_IsEmpty(geom) THEN NULL ELSE "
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
    gdf = con.execute("SELECT * EXCLUDE (fid, geom) FROM s").df()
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
        return abs(float(a.replace(",", "")) - float(b.replace(",", ""))) < 1e-6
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
           # The bigger pipeline (by BOE/d capacity) wins each thinning cell at low zoom.
           "--sort-key", "capacity_boed", "--sort-direction", "desc",
           "--name", T["tracker_name"] + ", " + T["release"],
           "--description", "Oil and NGL pipeline routes with status, fuel, capacity, diameter and route accuracy.",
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
# Burnt orange to maroon: deliberately distinct from gas-pipelines' blue/red palette.
RAMP = ["#fee0b6", "#fdbe85", "#f1a340", "#d2691e", "#a63603", "#6b1d00"]
GREY = "#9c8a7b"
CAP = ["coalesce", ["get", "capacity_boed"], 0]


def width_expr(scale: list | float = 1.0, base=None):
    """Zoom-interpolated width. Capacity (BOE/d) makes the strong trunk lines thicker."""
    k = base or ["step", CAP, 1.0, 50000, 1.25, 150000, 1.6, 350000, 2.0, 750000, 2.5]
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
            "cancelled", RAMP[0], "idle", RAMP[1], "shelved", RAMP[2], "proposed", "#e8923a",
            "operating", RAMP[3], "construction", RAMP[4], "mothballed", RAMP[5], "retired", "#3d0f00",
            GREY]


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
    sort_status = ["match", ["get", "status"], "operating", 0, "retired", 0, "cancelled", 0,
                   "mothballed", 1, "idle", 1, "shelved", 2, "proposed", 3, "construction", 4, 0]
    docs = []

    # 1. status (default)
    docs.append(("pipeline-status.json", "Pipeline status", True,
                 "Colour is project status: pale tan cancelled, light peach idle, tan shelved, orange "
                 "proposed, burnt orange operating, dark orange-brown construction, maroon mothballed, "
                 "near-black maroon retired; projects under development are drawn on top.",
                 style_doc("Pipeline status", status_color(), sort_key=sort_status)))

    # 2. fuel
    fuel_color = ["match", ["get", "fuel"], "Oil", RAMP[4], "NGL", RAMP[1], GREY]
    docs.append(("fuel.json", "Fuel: oil or NGL", False,
                 "Colour is the fuel GEM assigns the pipeline: dark maroon-brown for oil, light peach for "
                 "natural gas liquids (NGL).",
                 style_doc("Fuel: oil or NGL", fuel_color,
                           sort_key=["match", ["get", "fuel"], "NGL", 1, 0])))

    # 3. capacity
    cap_colors = [(50000, RAMP[1]), (150000, RAMP[2]), (350000, RAMP[3]), (750000, RAMP[4])]
    docs.append(("capacity.json", "Capacity (barrels of oil equivalent per day)", False,
                 "Colour is capacity in BOE/d: pale tan under 50,000, then 50,000 to 150,000, 150,000 to "
                 "350,000, 350,000 to 750,000, and dark orange-brown 750,000 or more; grey means GEM gives "
                 "no BOE/d figure.",
                 style_doc("Capacity (barrels of oil equivalent per day)",
                           stepped(["get", "capacity_boed"], RAMP[0], cap_colors),
                           sort_key=CAP, opacity=0.92, filt=["has", "capacity_boed"],
                           under=[nodata_layer("capacity_boed")])))

    # 4. diameter
    dia = ["get", "diameter_max_mm"]
    dia_colors = [(400, RAMP[1]), (600, RAMP[2]), (900, RAMP[3]), (1200, RAMP[4])]
    dia_width = ["step", dia, 0.8, 400, 1.0, 600, 1.3, 900, 1.7, 1200, 2.1]
    docs.append(("diameter.json", "Pipe diameter (millimetres)", False,
                 "Colour is the largest diameter GEM lists, in mm: pale tan under 400, then 400 to 600, "
                 "600 to 900, 900 to 1200, and dark orange-brown 1200 or more; grey means no usable diameter.",
                 style_doc("Pipe diameter (millimetres)", stepped(dia, RAMP[0], dia_colors),
                           sort_key=dia, width=width_expr(base=dia_width), opacity=0.92,
                           filt=["has", "diameter_max_mm"], under=[nodata_layer("diameter_max_mm")])))

    # 5. route accuracy
    acc = ["match", ["get", "route_accuracy"],
           "very high (within meters)", RAMP[5], "high", RAMP[4], "medium", RAMP[3],
           "low", RAMP[1], "no route", GREY, GREY]
    acc_w = ["match", ["get", "route_accuracy"], "low", 0.7, "medium", 0.9, 1.1]
    docs.append(("route-accuracy.json", "How well is the route known?", False,
                 "Colour is GEM's route accuracy: maroon and dark orange-brown are traced in GIS or from a "
                 "reliable source, orange is not a straight line but untraced, and pale tan is a basic "
                 "point-to-point connection.",
                 style_doc("How well is the route known?", acc, width=width_expr(base=acc_w),
                           sort_key=["match", ["get", "route_accuracy"], "low", 0, "medium", 1, "high", 2, 3])))

    entries = []
    for fname, title, default, desc, doc in docs:
        (sd / fname).write_text(json.dumps(doc, indent=2) + "\n")
        entries.append({"file": fname, "title": title, "description": desc, "default": default})
    return entries


# ---------------------------------------------------------------------------
# 4. Column descriptions
# ---------------------------------------------------------------------------
# GEM's own definitions come from the Data_dictionary sheet at build time. These
# notes only record what the data shows or how this mirror stored the column.
NOTES = {
    "Wiki": "Link to the project's GEM.wiki page.",
    "Status": "Lower case in the data.",
    "RouteAccuracy": "Lower case in the data.",
    "OwnerEntityIDs": "Separated by semicolons; a few rows hold text such as unknown or a government "
        "ministry name instead of an ID.",
    "Capacity": "Number as reported, in the unit given by capacity_units; GEM's thousands-separator "
        "commas are stripped before casting.",
    "CapacityUnits": "Units are mixed (for example bpd, mtpa, Mb/d, bph, Tn/d); compare capacity_boed, "
        "not capacity.",
    "CapacityBOEd": "GEM writes -- where no conversion is possible; stored here as NULL.",
    "LengthKnownKm": "GEM writes -- where no published length is known; stored here as NULL.",
    "LengthEstimateKm": "GEM writes -- where there is no route to measure; stored here as NULL.",
    "LengthMergedKm": "GEM writes -- where neither length exists; stored here as NULL.",
    "CostUSD": "GEM writes -- where no cost is known; stored here as NULL.",
    "CostEuro": "GEM writes -- where no cost is known; stored here as NULL.",
    "Cost": "Number as reported, in the currency given by cost_units; GEM's thousands-separator commas "
        "are stripped before casting.",
    "Diameter": "Text, because it can hold several values separated by a comma; use diameter_max_mm for "
        "a single number.",
    "CountriesOrAreas": "Separated by commas, in order from the pipeline's start to its end.",
    "StopYear": "GEM's dictionary says this can hold the text presumed instead of a year for some "
        "4-year-rule cancellations; this release has none.",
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
    m["fuel"] = dict(con.execute(
        f"SELECT fuel, count(*) FROM read_parquet({f}) GROUP BY 1 ORDER BY 2 DESC").fetchall())
    m["accuracy"] = dict(con.execute(
        f"SELECT route_accuracy, count(*) FROM read_parquet({f}) GROUP BY 1 ORDER BY 2 DESC").fetchall())
    m["accuracy_geom"] = dict(con.execute(
        f"SELECT route_accuracy, count(*) FROM read_parquet({f}) WHERE geometry IS NOT NULL GROUP BY 1").fetchall())
    m["route_type"] = dict(con.execute(
        f"SELECT route_type, count(*) FROM read_parquet({f}) WHERE geometry IS NULL GROUP BY 1 ORDER BY 2 DESC").fetchall())
    m["inconsistent_nogeom"] = con.execute(
        f"SELECT count(*) FROM read_parquet({f}) WHERE geometry IS NULL AND route_accuracy <> 'no route'").fetchone()[0]
    m["units"] = dict(con.execute(
        f"SELECT coalesce(capacity_units,'(blank)'), count(*) FROM read_parquet({f}) GROUP BY 1 ORDER BY 2 DESC").fetchall())
    m["cap_null"] = con.execute(f"SELECT count(*) FROM read_parquet({f}) WHERE capacity_boed IS NULL").fetchone()[0]
    m["cap_max"] = con.execute(
        f"SELECT project_id, pipeline_name, capacity_boed FROM read_parquet({f}) ORDER BY capacity_boed DESC NULLS LAST LIMIT 1").fetchone()
    m["cap_q"] = con.execute(
        f"SELECT quantile_cont(capacity_boed, [0.5, 0.9]) FROM read_parquet({f})").fetchone()[0]
    m["dia_n"] = con.execute(f"SELECT count(diameter_max_mm) FROM read_parquet({f})").fetchone()[0]
    m["dia_text_n"] = con.execute(f"SELECT count(*) FROM read_parquet({f}) WHERE diameter IS NOT NULL AND diameter_max_mm IS NULL").fetchone()[0]
    m["year_n"] = con.execute(f"SELECT count(start_year1) FROM read_parquet({f})").fetchone()[0]
    m["year_range"] = con.execute(f"SELECT min(start_year1), max(start_year1) FROM read_parquet({f})").fetchone()
    m["cross"] = con.execute(f"SELECT count(*) FROM read_parquet({f}) WHERE crosses_border").fetchone()[0]
    m["km_operating"] = con.execute(
        f"SELECT round(sum(length_merged_km)) FROM read_parquet({f}) WHERE status = 'operating'").fetchone()[0]
    m["bbox"] = con.execute(
        f"SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) FROM read_parquet({f})").fetchone()
    m["updated_range"] = con.execute(
        f"SELECT min(last_updated), max(last_updated) FROM read_parquet({f})").fetchone()
    m["geom_types"] = dict(con.execute(
        f"SELECT ST_GeometryType(geometry), count(*) FROM read_parquet({f}) WHERE geometry IS NOT NULL GROUP BY 1").fetchall())
    own = ownership_dir() / "Oil_NGL_Pipeline_Ownership.parquet"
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
            "(`Entity ID`); `ProjectID` joins to its `Oil_NGL_Pipeline_Ownership` sheet.")
RECIPES = [
    ("Pipeline length by status and fuel",
     "Kilometres and number of rows per status and fuel, using GEM's merged length (known length where "
     "published, otherwise the length measured on the route).",
     f"""SELECT status, fuel,
       count(*)                         AS rows,
       round(sum(length_merged_km))     AS km
FROM read_parquet('{U}')
GROUP BY status, fuel
ORDER BY km DESC NULLS LAST
LIMIT 15;"""),
    ("Pipelines in a bounding box (uses the bbox covering column)",
     "Everything whose route touches a box around the Persian Gulf and the Middle East. The comparison "
     "on `bbox` lets the reader skip row groups; the exact test follows.",
     f"""INSTALL spatial; LOAD spatial;
SELECT project_id, pipeline_name, fuel, status, countries_or_areas, capacity_boed
FROM read_parquet('{U}')
WHERE bbox.xmin <= 60 AND bbox.xmax >= 30
  AND bbox.ymin <= 40 AND bbox.ymax >= 15
  AND ST_Intersects(geometry, ST_MakeEnvelope(30, 15, 60, 40))
ORDER BY capacity_boed DESC NULLS LAST
LIMIT 15;"""),
    ("Capacity in development, by country",
     "Planned and under-construction capacity in BOE/d, summed over the countries a project starts in. "
     "Projects with no BOE/d value are counted but add nothing to the sum.",
     f"""SELECT start_country_or_area,
       count(*)                          AS projects,
       count(capacity_boed)              AS with_capacity,
       round(sum(capacity_boed))         AS boed
FROM read_parquet('{U}')
WHERE status IN ('proposed', 'construction')
GROUP BY 1
ORDER BY boed DESC NULLS LAST
LIMIT 15;"""),
    ("Join to GEM's owner entities",
     "Split `owner_entity_ids` (semicolon separated GEM Entity IDs, ordered like `owner`) into one row per "
     "owner entity, then rank the entities by operating pipeline length. " + OWN_NOTE,
     f"""WITH owners AS (
  SELECT project_id, length_merged_km, status,
         trim(unnest(string_split(owner_entity_ids, ';'))) AS entity_id
  FROM read_parquet('{U}')
  WHERE owner_entity_ids IS NOT NULL
)
SELECT entity_id, count(*) AS projects, round(sum(length_merged_km)) AS km
FROM owners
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
     f"""SELECT project_id, pipeline_name, fuel, countries_or_areas, capacity_boed, diameter, diameter_units
FROM read_parquet('{U}')
WHERE crosses_border AND status = 'operating'
ORDER BY capacity_boed DESC NULLS LAST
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
     "Geodesic length of the drawn route against `length_known_km`. Flip coordinates because DuckDB "
     "spheroid functions expect latitude first.",
     f"""INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT project_id, pipeline_name, route_accuracy,
       round(ST_Length_Spheroid(ST_FlipCoordinates(geometry)) / 1000, 1) AS km_measured,
       length_known_km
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
    return (base + f"GEM updates this tracker periodically; check the [tracker page]({T['tracker_page']}) "
            "for a newer release. The repository's weekly release check opens an issue when one appears.")


def write_collection_json(facts, m, tiles, entries, page) -> None:
    n, g = m["rows"], m["with_geom"]
    desc = f"""Oil and NGL pipelines, mirrored from [Global Energy Monitor's]({T['tracker_page']}) Global Oil Infrastructure Tracker, {T['release']} release. GEM's tracker catalogs midstream oil and natural gas liquids transmission pipeline infrastructure, with asset-level data and routes for operating and in-development projects worldwide, in a tracker separate from the gas pipelines, LNG terminals and LNG carriers GEM groups into its Global Gas Infrastructure Tracker. Each row is one pipeline project or segment ({n:,} rows); {g:,} have a drawn route and {n - g:,} do not, because GEM tracks projects whose route is unavailable. Columns carry status, fuel (oil or NGL), capacity (reported unit and BOE/d), length, diameter, owners and parents, start and end places, and GEM's route accuracy. Use `project_id` to join to GEM's ownership data. Route precision varies from traced alignments to straight lines between endpoints. Open it in the [data browser]({browser_url(f'{coll_path(ID)}/collection.json')}). Read [AGENTS.md](AGENTS.md) before querying: it lists the quirks and tested DuckDB queries. {release_caveat(page)}"""
    kw = ["oil", "NGL", "natural gas liquids", "pipelines", "crude oil", "midstream", "GOIT",
          "Global Oil Infrastructure Tracker", "status", "operating", "proposed", "construction",
          "shelved", "cancelled", "mothballed", "retired", "idle", "route accuracy",
          "capacity", "barrels of oil equivalent", "Global Energy Monitor"]
    write_collection(
        collection_id=ID,
        title=f"Global Oil Infrastructure Tracker: oil and NGL pipelines ({T['release']})",
        description=desc, keywords=kw, bbox=list(m["bbox"]),
        release_date=T["release_date"], row_count=n, columns=columns_meta(facts),
        data_path=PARQUET, data_title="Oil and NGL pipelines (GeoParquet)",
        pmtiles_path=PMTILES, pmtiles_title="Oil and NGL pipelines (PMTiles vector tiles)",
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
    if wb.get("available"):
        if dif:
            diff_txt = "; ".join(
                f"`{colname(c)}` differs in {v['n']} row(s)" for c, v in dif.items())
            wb_line = (f"The GeoPackage and the Data sheet of the workbook hold the same {wb['rows_sheet']:,} "
                       f"`ProjectID`s and the same columns. Values match after ignoring blanks, line endings and "
                       f"number formatting, except: {diff_txt}. This mirror keeps the GeoPackage text.")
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
    return f"""# Agent guide: oil and NGL pipelines

{release_caveat(page)}

## What a row is

One row is one **pipeline project or segment** tracked by GEM, {n:,} rows and {m['projects']:,} distinct `project_id` values (so `project_id` is a unique key here). GEM says `project_id` is "a unique ID for each project"; phases, segments and expansions of one pipeline system get their own `project_id` but share `pipeline_name`. Group on `pipeline_name` to roll a system up, but expect near-duplicate names.

Join keys:

- `project_id` joins to the `ProjectID` column of the `Oil_NGL_Pipeline_Ownership` sheet of GEM's Global Energy Ownership Tracker ({m['ownership_join']:,} of these projects appear in the `{m['own_release']}` ownership workbook staged at build time; the Ownership Tracker is a different release from this file, so some projects will not match).
- `owner_entity_ids` holds GEM Entity IDs (`E100...`, separated by `;`) for the direct owners, in the same order as the names in `owner`. They join to `Entity ID` in the Ownership Tracker's `All_Entities` sheet, published in this catalog as [energy ownership](../../finance-and-corporates/energy-ownership/README.md). A few rows hold text such as `unknown` or a ministry name instead of an ID; filter with `LIKE 'E%'`.
- `wiki` links the project's GEM.wiki page. GEM does not publish IDs that link oil and NGL pipelines to its other trackers (power, gas pipelines, LNG, coal), so there is no row-level join to this catalog's [oil and gas extraction](../oil-gas-extraction/README.md), [gas pipelines](../gas-pipelines/README.md), [LNG terminals](../lng-terminals/README.md) or [LNG carriers](../lng-carriers/README.md) collections.

## Geometry and CRS

- CRS is OGC:CRS84 (longitude, latitude, WGS 84). The GeoParquet column is `geometry`, WKB, normalised to **MultiLineString** ({fmt_counts(m['geom_types'])}). The GeoPackage already stored every route as a MultiLineString; this mirror still runs the same validity repair as the sibling gas-pipelines collection in case a future release needs it.
- **{m['no_geom']:,} of {n:,} rows have NULL `geometry` and NULL `bbox`.** In the source these were empty geometries. GEM tracks them without a route: `route_accuracy` is `no route` for {m['accuracy'].get('no route', 0):,} rows in all (route type for the null-geometry rows: {ng_type}). Status of the null-geometry rows: {ng_status}. They are kept so counts and attribute totals match GEM's workbook; the tiles carry only the {m['with_geom']:,} rows that have a route. GeoParquet 1.1, gpio and tylertoo all accept null geometry rows (tylertoo skips them with a warning).
- {facts['invalid_geom']} source geometries were invalid; {facts['has_z']} carried a Z coordinate. Rows dropped for missing or invalid coordinates: **{facts['dropped_bad_coords']}** (none; the {m['no_geom']:,} null-geometry rows are kept).
- {m['inconsistent_nogeom']} null-geometry row(s) carry a `route_accuracy` other than `no route` (GEM's source data is inconsistent on this one row; kept as GEM wrote it).
- Routes are not surveyed centrelines. GEM traces maps in QGIS where it can find them and otherwise draws a straight line or a curve with a few midpoints. Read `route_accuracy`: {acc_txt}. Definitions from GEM: `low` is a basic point A to point B connection, `medium` is not straight but not traced, `high` was traced in GIS or taken from a reliable shapefile, `very high (within meters)` is the best class, `no route` means there is no route (unavailable, or a capacity or directionality expansion).

## Quirks

- **Status vocabulary** (lower case): {fmt_counts(m['status'])}. GEM's definitions: Proposed (announced), Construction (site work begun), Shelved (two years without development), Cancelled (four years without development, or formally announced), Operating, Idle (once operating, unused, not formally mothballed), Mothballed (formally offline, not decommissioned), Retired (decommissioned).
- **Fuel**: {fmt_counts(m['fuel'])}. GEM's dictionary also allows Gas and other fuel types, but this release only has Oil and NGL rows.
- **Mixed capacity units.** `capacity` is in the unit named by `capacity_units` ({unit_txt}). Compare `capacity_boed`, GEM's conversion to barrels of oil equivalent per day; it is NULL for {m['cap_null']:,} rows (GEM wrote `--`). The largest value is {cap[1]} ({cap[0]}) at {cap[2]:,.0f} BOE/d; check its reported `capacity` and `capacity_units` against GEM's wiki page before using it (the median is {m['cap_q'][0]:,.0f} BOE/d and the 90th percentile {m['cap_q'][1]:,.0f}).
- **Text in numeric columns.** GEM's `--` becomes NULL in `capacity_boed`, `length_*_km` and `cost_usd`/`cost_euro`. `capacity` and `cost` hold GEM's thousands-separator commas, stripped before casting; no row in this release needed a text companion column.
- **Diameter** is text (several values separated by a comma). `diameter_units` is `in` or `mm`, or blank. `diameter_max_mm` is a **derived** number, available for {m['dia_n']:,} rows; {m['dia_text_n']:,} rows have a diameter but no usable unit.
- **Start year**: `start_year1` is populated for {m['year_n']:,} rows, from {lo} to {hi}. Planned years in the future are targets, not facts.
- **Cross-border** (`crosses_border`) is derived from the comma in `countries_or_areas`; spellings are not normalised. {m['cross']:,} rows are flagged.
- **Comparison with the workbook.** {wb_line}
- **Dates**: `last_updated` ranges from {m['updated_range'][0]} to {m['updated_range'][1]}; it is the researcher's check date, not a build date.
- **Browser limitation.** Lines are drawn with `line` layers, and the Portolan data browser derives a legend only from `circle` or `fill` layers. No style here shows an automatic legend. The colour key for each style is in its description (see the README "Map styles" table and the style `description` in `collection.json`).
- Tiles carry only: {', '.join(f'`{a}`' for a in TYLERTOO_ATTRS)}. For anything else query the GeoParquet.

## Recipes

All run as written in DuckDB. They read the public URL of the data.

{recipes}

## How this was built

`python tools/collections/build_{ID}.py` regenerates everything from `sources/{T['file']}` and the workbook's data dictionary. Steps: read the GeoPackage member `{T['gpkg_member']}` straight out of the zip with DuckDB spatial through `/vsizip/` (never extracted to disk); cast numeric columns with `try_cast` after stripping commas (blank and `--` become NULL, odd text would go to `*_text`, none needed this release); `ST_MakeValid`, keep lines, `ST_Multi`; write with zstd; `gpio sort hilbert --add-bbox`; then tiles with

```
{tiles['cmdline']}
```

Result: zoom {tiles['zmin']} to {tiles['zmax']}, {tiles['size'] / 1e6:.1f} MB. Tile sizes at z0 to z3 (largest tile, gzip): {', '.join(f"z{z} {tiles['per_zoom'][z]['max_bytes'] / 1024:.0f} KB" for z in range(4))}. `--no-coalesce-lines` keeps each pipeline's own attributes (merged lines would keep only one feature's); `--sort-key capacity_boed` lets the bigger pipeline win each thinning cell at low zoom. At z0 to z3 tylertoo thins to {tiles['feats'].get(0, 0):,} to {tiles['feats'].get(3, 0):,} line features; distinct pipelines present per zoom (of {m['with_geom']:,} routes): {', '.join(f"z{z} {c:,}" for z, c in sorted(tiles['present'].items()))}.

## Citation and license

{T.get('citation') or ''} Licensed CC BY 4.0. Attribute Global Energy Monitor. This is a mirror; the authoritative source is the [tracker page]({T['tracker_page']}).
"""


# ---------------------------------------------------------------------------
# 8. Main
# ---------------------------------------------------------------------------
def readme_body(facts, m, page) -> str:
    n, g = m["rows"], m["with_geom"]
    dev = m["status"].get("proposed", 0) + m["status"].get("construction", 0)
    op = m["status"].get("operating", 0)
    th = theme(ID)
    return f"""Oil and NGL pipelines from Global Energy Monitor's Global Oil Infrastructure Tracker, for anyone who wants to map where oil and natural gas liquids pipelines run, which are operating, being built or only proposed, and who owns them. A row is one pipeline project or segment: {n:,} rows, of which {op:,} are operating and {dev:,} are proposed or under construction. {g:,} rows have a drawn route as a line; {m['no_geom']:,} are tracked without one and keep a NULL geometry, so they appear in the table but not on the map. Columns give status, fuel (oil or NGL), capacity in the reported unit and in BOE/d, length, diameter, owners, parent companies and GEM's route accuracy. `project_id` and `owner_entity_ids` join to GEM's ownership data.

GEM describes the [Global Oil Infrastructure Tracker]({T['tracker_page']}) (GOIT) as cataloging midstream oil and natural gas liquids transmission pipeline infrastructure, with asset-level data and routes for operating and in-development projects worldwide, and states no capacity or geographic inclusion threshold. GOIT is a separate tracker from GEM's [Global Gas Infrastructure Tracker]({tracker('gas-pipelines')['tracker_page']}), which groups gas pipelines, LNG terminals and LNG carriers together; this catalog mirrors that split and publishes [gas pipelines](../gas-pipelines/README.md), [LNG terminals](../lng-terminals/README.md) and [LNG carriers](../lng-carriers/README.md) as separate collections by geometry and row unit.

**Caveats.**

- {release_caveat(page)}
- Route quality varies: {m['accuracy_geom'].get('low', 0):,} of the drawn routes are rated `low`, meaning a straight or lightly curved connection between endpoints, not the real alignment. See `route_accuracy`.
- Capacity is given in mixed units; use `capacity_boed`, which is empty for {m['cap_null']:,} rows.
- Line layers have no automatic legend in the data browser; each style's colour key is written in the table below.
- Read the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

Related collections in this catalog: pipelines carry oil and NGLs from the fields in
[oil and gas extraction](../oil-gas-extraction/README.md), and `owner_entity_ids` joins to the
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) collection's entity IDs.

## More from GEM

- [Global Oil Infrastructure Tracker]({T['tracker_page']}) — GEM's tracker page, with the interactive
  map, dashboard, methodology and release notes.
- [{th['title']}]({th['gem_page']}) — GEM's theme page for oil and gas.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual pipeline projects.
- Related GEM trackers: [Global Gas Infrastructure Tracker]({tracker('gas-pipelines')['tracker_page']}),
  [Global Oil and Gas Extraction Tracker]({tracker('oil-gas-extraction')['tracker_page']}),
  [Global Oil and Gas Plant Tracker]({tracker('oil-gas-plants')['tracker_page']}).
"""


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
    # Thumbnail: needs the default style; global extent, oil and NGL pipelines are worldwide.
    run([sys.executable, ROOT / "tools" / "thumbnail.py", ID])
    write_collection_json(facts, m, tiles, entries, page)  # registers the thumbnail asset
    (COLL / "AGENTS.md").write_text(agents_md(facts, m, tiles, page))
    write_readme(ID, readme_body(facts, m, page))
    test_recipes()
    print(json.dumps({"rows": m["rows"], "with_geom": m["with_geom"], "parquet_bytes": PARQUET.stat().st_size,
                      "pmtiles_bytes": tiles["size"], "zoom": [tiles["zmin"], tiles["zmax"]],
                      "z0_3_max_bytes": [tiles["per_zoom"][z]["max_bytes"] for z in range(4)],
                      "present": tiles["present"], "page_release": page}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
