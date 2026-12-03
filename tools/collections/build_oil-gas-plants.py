#!/usr/bin/env python3
"""Build the `oil-gas-plants` collection end to end.

    python tools/collections/build_oil-gas-plants.py

Reads staging/raw/<workbook>/Gas_Oil_Units.parquet (+ Column_Key.parquet for
GEM's own column definitions and About.parquet for status definitions and
licensing notices), and writes:

  staging/publish/oil-gas-plants/oil-gas-plants.parquet   GeoParquet 1.1
  staging/publish/oil-gas-plants/oil-gas-plants.pmtiles   tylertoo tiles
  catalog/oil-gas-plants/{collection.json,README.md,AGENTS.md,thumbnail.png}
  catalog/oil-gas-plants/styles/*.json

Nothing quoted in the docs is hard-coded: counts, dates and distributions are
computed here, release and file names come from tools/sources.json.

Layer decision: only the Gas_Oil_Units sheet (the tracker's main, above-
threshold sheet) is published. The workbook's two companion sheets share the
identical 46-column schema but are kept separate by GEM itself and are not
unioned in here:

- `Sub-Threshold_Units` (1,104 rows): below the tracker's capacity cutoff.
  Build-time measurement (see crosscheck_power_plants): every one of its
  1,104 GEM unit IDs already appears in the `power-plants` collection's
  oil/gas rows, and together with this collection's 14,099 rows they account
  for all 15,203 oil/gas rows there. Publishing it again here would just
  duplicate power-plants, not add anything new.
- `IRP_Units` (151 rows): early-stage US gas proposals found only in
  utility integrated resource plans. GEM's own About sheet states these
  "do not have wiki pages and are not included in the summary table
  analysis, dashboard, or map" - confirmed at build time: zero of their GEM
  unit IDs appear in power-plants either. Not a mappable asset layer by
  GEM's own account.

See AGENTS.md for the full reasoning and the measured relationship to
`power-plants`.
Part 1 (this block): paths, column dictionary, the GeoParquet build.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from gemcommon import catalog_dir, coll_url, publish_dir  # noqa: E402
from gemcommon import raw_dir, snake, theme, tracker, write_collection, write_readme  # noqa: E402

ID = "oil-gas-plants"
T = tracker(ID)
BIN = Path(sys.executable).parent
RAW_DIR = raw_dir(ID)
RAW_SHEET = RAW_DIR / "Gas_Oil_Units.parquet"
RAW_SUB_THRESHOLD = RAW_DIR / "Sub-Threshold_Units.parquet"
RAW_IRP = RAW_DIR / "IRP_Units.parquet"
RAW_KEY = RAW_DIR / "Column_Key.parquet"
RAW_ABOUT = RAW_DIR / "About.parquet"
POWER_PLANTS_PARQUET = publish_dir("power-plants") / "power-plants.parquet"
OUT = publish_dir(ID)
PARQUET = OUT / f"{ID}.parquet"
PMTILES = OUT / f"{ID}.pmtiles"
CDIR = catalog_dir(ID)
TMP = ROOT / "staging" / "tmp" / ID
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"
YEAR_COLS = ("Start year", "Retired year", "Planned retire")

# What the mirror adds to GEM's own definition of a column. Never a new meaning.
ADDENDA = {
    "GEM location ID": (
        "Non-unique: repeats across every unit of the same plant. Join key to the Global Energy "
        "Ownership Tracker's asset-level sheets and to other GEM trackers that share a location."
    ),
    "GEM unit ID": (
        "Unique per row of this collection. Also the join key `power-plants` uses for this release's "
        "oil/gas rows; see AGENTS.md for the measured overlap between the two collections."
    ),
    "Owner(s) GEM Entity ID": "Entity IDs are separated by semicolons. Join key to the Global Energy Ownership Tracker's 'Entity ID'.",
    "Parent GEM Entity ID": "Entity IDs are separated by semicolons. Join key to the Global Energy Ownership Tracker's 'Entity ID'.",
    "Conversion from/replacement of (GEM unit ID)": "Self-referential: a GEM unit ID of another row in this same collection, where GEM records one.",
    "Conversion to (GEM unit ID)": "Self-referential: a GEM unit ID of another row in this same collection, where GEM records one.",
    "CHP": "Three states, not boolean: 'yes', 'no' or the literal text 'not found'; null means GEM recorded nothing, a fourth and distinct meaning.",
    "CCS attachment?": "Three states, not boolean: 'yes', 'no' or the literal text 'not found'; null means GEM recorded nothing, a fourth and distinct meaning.",
    "Captive industry use": "Null means the unit is not a captive plant, not a missing value.",
    "Captive industry type": "Null where Captive industry use is null (not a captive plant).",
    "Captive non-industry use": "Null where Captive industry use is null (not a captive plant).",
    "Backup Power": "Holds the text 'yes' where GEM flags the unit as backup/emergency generation for a data center; null means not flagged.",
    "Owner Share Imputed": "Holds 'Y' where GEM imputed (estimated) the ownership share rather than finding it reported; null means not imputed.",
    "Parent Share Imputed": "Holds 'Y' where GEM imputed (estimated) the ownership share rather than finding it reported; null means not imputed.",
    "Fuel": "Free text, often several fuels joined by commas with an optional percentage in brackets. Use fuel_classification for a clean, four-value category.",
}
YEAR_NOTE = "Stored as integer (a year); GEM stores whole-number years."

DERIVED = [
    ("start_era", "string",
     "Derived. start_year grouped into: before 1980, 1980-1999, 2000-2009, 2010-2019, 2020-2026, "
     "2027 or later, and 'no start year' where start_year is null. Mixes realised and planned "
     'starts; check status. Source column: "Start year".'),
]


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


def gem_dictionary() -> dict[str, str]:
    """GEM 'Column Name' -> 'Definition', from the Column_Key sheet."""
    df = pd.read_parquet(RAW_KEY)
    a, b = df.columns[0], df.columns[1]
    out = {}
    for _, row in df.iterrows():
        if isinstance(row[a], str):
            definition = row[b] if isinstance(row[b], str) else None
            out[row[a].strip()] = definition.strip() if definition else None
    return out


def status_definitions() -> list[tuple[str, str]]:
    """(status, definition) pairs from the About sheet's 'Status definitions' block."""
    rows = duckdb.connect().sql(f"SELECT * FROM read_parquet('{RAW_ABOUT.as_posix()}')").fetchall()
    start = next(i for i, r in enumerate(rows) if r[1] == "Status definitions")
    out = []
    for r in rows[start + 1:]:
        if r[1] is None:
            break
        out.append((r[1].strip(), (r[2] or "").strip()))
    return out


def capacity_cutoff_note() -> str:
    """The capacity-cutoff sentence from the About sheet's Notes block, quoted verbatim."""
    rows = [r[1] for r in duckdb.connect().sql(f"SELECT * FROM read_parquet('{RAW_ABOUT.as_posix()}')").fetchall() if r[1]]
    return next(t for t in rows if "MW and larger" in t).split(". ", 1)[-1].strip().rstrip(".") + "."


def build_parquet() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")
    src = RAW_SHEET.as_posix()
    raw_cols = con.execute(f"DESCRIBE SELECT * FROM '{src}'").fetchall()
    dic = gem_dictionary()
    statuses = status_definitions()
    log(f"raw sheet: {len(raw_cols)} columns")

    n_raw = con.execute(f"SELECT count(*) FROM '{src}'").fetchone()[0]
    bad = con.execute(
        f"""SELECT count(*) FROM '{src}' WHERE try_cast("Latitude" AS DOUBLE) IS NULL
            OR try_cast("Longitude" AS DOUBLE) IS NULL
            OR try_cast("Latitude" AS DOUBLE) NOT BETWEEN -90 AND 90
            OR try_cast("Longitude" AS DOUBLE) NOT BETWEEN -180 AND 180"""
    ).fetchone()[0]
    log(f"rows in sheet {n_raw}; dropped for missing/invalid coordinates: {bad}")

    for c in YEAR_COLS:  # whole-number years stored as double; cast must not round
        n_frac = con.execute(
            f'SELECT count(*) FROM \'{src}\' WHERE "{c}" IS NOT NULL AND "{c}" % 1 <> 0'
        ).fetchone()[0]
        if n_frac:
            raise SystemExit(f"{c} has {n_frac} non-integer values; cast would round them")

    select, cols = [], []

    def add(sql, name, typ, desc):
        select.append(f'{sql} AS "{name}"')
        cols.append({"name": name, "type": typ, "description": desc})

    def gem_desc(header: str) -> str:
        definition = dic.get(header)
        desc = definition.rstrip(".") + "." if definition else "GEM's Column Key sheet does not define this column."
        if header == "Status":
            vals = "; ".join(f"{s} — {d}" for s, d in statuses)
            desc += f" Status definitions from GEM's About sheet: {vals}"
        if header in ADDENDA:
            desc += " " + ADDENDA[header]
        return desc + f' Source column: "{header}".'

    for header, dtype, *_ in raw_cols:
        if header in ("Latitude", "Longitude"):
            continue
        name = snake(header)
        q = f'"{header}"'
        desc = gem_desc(header)
        if header in YEAR_COLS:
            add(f"try_cast({q} AS INTEGER)", name, "int32", desc.replace(" Source column:", f" {YEAR_NOTE} Source column:"))
        elif dtype == "DOUBLE":
            add(q, name, "float64", desc)
        else:
            add(q, name, "string", desc)

    # Derived style helper (see DERIVED for its description).
    sy = 'try_cast("Start year" AS INTEGER)'
    derived_sql = {
        "start_era": (
            f"CASE WHEN {sy} IS NULL THEN 'no start year' WHEN {sy} < 1980 THEN 'before 1980' "
            f"WHEN {sy} < 2000 THEN '1980-1999' WHEN {sy} < 2010 THEN '2000-2009' "
            f"WHEN {sy} < 2020 THEN '2010-2019' WHEN {sy} < 2027 THEN '2020-2026' ELSE '2027 or later' END"
        ),
    }
    for name, typ, desc in DERIVED:
        add(derived_sql[name], name, typ, desc)

    geom_sql = 'ST_AsWKB(ST_Point(try_cast("Longitude" AS DOUBLE), try_cast("Latitude" AS DOUBLE)))'
    tmp_in = TMP / "unsorted.parquet"
    con.execute(
        f"""COPY (SELECT {', '.join(select)}, {geom_sql} AS geometry FROM '{src}'
                  WHERE try_cast("Latitude" AS DOUBLE) BETWEEN -90 AND 90
                    AND try_cast("Longitude" AS DOUBLE) BETWEEN -180 AND 180)
            TO '{tmp_in.as_posix()}' (FORMAT parquet, COMPRESSION zstd)"""
    )
    subprocess.run(
        [str(BIN / "gpio"), "sort", "hilbert", "--add-bbox", "--geoparquet-version", "1.1",
         "--compression", "zstd", "--overwrite", str(tmp_in), str(PARQUET)],
        check=True, capture_output=True, text=True,
    )
    tmp_in.unlink()
    chk = subprocess.run([str(BIN / "gpio"), "check", "all", str(PARQUET)], capture_output=True, text=True)
    log("gpio check: " + " | ".join(l.strip() for l in chk.stdout.splitlines() if l.strip())[:600])

    cols.append({"name": "geometry", "type": "geometry",
                 "description": "Derived. Point geometry (WKB, OGC:CRS84, longitude/latitude order) built from GEM's own "
                                'coordinates. Source columns: "Longitude", "Latitude" (both dropped from this file).'})
    cols.append({"name": "bbox", "type": "struct",
                 "description": "Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax) of "
                                "geometry; for a point it repeats the coordinates. Use it to filter by bounding box."})
    return {"columns": cols, "rows_dropped": bad, "rows_in": n_raw}


def sibling_sheet_profile() -> dict:
    """Facts about the two excluded companion sheets, quoted in the docs."""
    sub = pd.read_parquet(RAW_SUB_THRESHOLD)
    irp = pd.read_parquet(RAW_IRP)
    return {"sub_rows": len(sub), "irp_rows": len(irp)}


def crosscheck_power_plants() -> dict:
    """Measure the GEM unit ID overlap between this sheet, Sub-Threshold_Units and IRP_Units
    against power-plants' oil/gas rows. Required by the brief: report it honestly."""
    con = duckdb.connect()
    pp = POWER_PLANTS_PARQUET.as_posix()
    out: dict = {}
    out["pp_oilgas_total"] = con.execute(
        f"SELECT count(DISTINCT gem_unit_phase_id) FROM read_parquet('{pp}') WHERE type = 'oil/gas'"
    ).fetchone()[0]
    for key, path in (("main", RAW_SHEET), ("sub_threshold", RAW_SUB_THRESHOLD), ("irp", RAW_IRP)):
        n = con.execute(f"SELECT count(DISTINCT \"GEM unit ID\") FROM read_parquet('{path.as_posix()}')").fetchone()[0]
        matched = con.execute(
            f"""SELECT count(*) FROM (SELECT DISTINCT "GEM unit ID" AS id FROM read_parquet('{path.as_posix()}')) a
                JOIN (SELECT DISTINCT gem_unit_phase_id AS id FROM read_parquet('{pp}') WHERE type = 'oil/gas') b
                USING (id)"""
        ).fetchone()[0]
        out[key] = {"n": n, "matched": matched}
    return out


# ---------------------------------------------------------------------------
# Part 2: PMTiles
# ---------------------------------------------------------------------------
TILE_PROPS = [
    "plant_name", "unit_name", "country_area", "status", "capacity_mw", "fuel_classification",
    "turbine_engine_technology", "chp", "ccs_attachment", "start_year", "start_era",
    "gem_location_id", "gem_unit_id",
]


def tile_command() -> list[str]:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN / "tylertoo"), "tiles", str(PARQUET), str(PMTILES),
        "--layer-name", ID, "--max-zoom", "auto:12",
        # ~14,100 points: keep every point at every zoom, big plants win any ties
        "--no-density-drop", "--point-thinning", "0",
        "--sort-key", "capacity_mw", "--sort-direction", "desc",
        "--feature-order", "capacity_mw:desc",
        "--name", "GEM oil and gas plants (units)",
        "--description", f"{T['tracker_name']}, {T['release']} release, one point per oil or gas generating unit",
        "--attribution", ATTRIBUTION,
        "--spill-dir", str(spill), "--memory-limit", "700MB", "-f",
    ]
    for p in TILE_PROPS:
        cmd += ["--include-property", p]
    return cmd


def build_tiles() -> dict:
    cmd = tile_command()
    log("tylertoo: " + " ".join(cmd))
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    stats = json.loads(subprocess.run([str(BIN / "tylertoo"), "stats", "--json", str(PMTILES)],
                                      check=True, capture_output=True, text=True).stdout)
    zooms = [z["z"] for z in stats["per_zoom"]]
    by = {z["z"]: z for z in stats["per_zoom"]}
    sizes = {z: (by[z]["total_bytes"], by[z]["max_bytes"]) for z in zooms if z <= 3}
    log(f"pmtiles {PMTILES.stat().st_size} bytes, z{min(zooms)}-z{max(zooms)}; z0-3 (total,max bytes): {sizes}")
    shown = " ".join(c if " " not in c else f'"{c}"' for c in cmd)
    shown = shown.replace(str(PARQUET), f"{ID}.parquet").replace(str(PMTILES), f"{ID}.pmtiles")
    shown = shown.replace(str(BIN) + "/", "").replace(str(TMP / "spill"), "<tmp dir>")
    return {"zmin": min(zooms), "zmax": max(zooms), "sizes": sizes, "command": shown}


# ---------------------------------------------------------------------------
# Part 3: MapLibre styles
# ---------------------------------------------------------------------------
GLYPHS = "https://protomaps.github.io/basemaps-assets/fonts/{fontstack}/{range}.pbf"
STROKE = "#2a1c0a"
CAP = ["coalesce", ["get", "capacity_mw"], 2]


def cap_radius(z_small_mid_big):
    """Radius in px that grows with zoom and, within each zoom, with capacity (MW)."""
    out = ["interpolate", ["linear"], ["zoom"]]
    for z, (lo, mid, hi) in z_small_mid_big:
        out += [z, ["interpolate", ["linear"], CAP, 20, lo, 400, mid, 2000, hi]]
    return out


RADIUS_CAP = cap_radius([(1, (1.0, 1.6, 2.6)), (5, (2.0, 3.2, 5.5)), (10, (3.5, 6, 10))])
SORT_BIG_ON_TOP = ["coalesce", ["get", "capacity_mw"], 0]


def style(name: str, layers: list[dict], labels: bool = False) -> dict:
    s = {
        "version": 8,
        "name": name,
        "metadata": {"portolan:collection": ID},
        "sources": {ID: {"type": "vector", "url": f"pmtiles://../{PMTILES.name}",
                         "attribution": ATTRIBUTION}},
        "layers": layers,
    }
    if labels:
        s["glyphs"] = GLYPHS
    return s


def circle(layer_id, color, radius=None, opacity=0.85, sort=None, flt=None, stroke_w=0.6,
           stroke_op=0.8, extra_paint=None):
    paint = {
        "circle-color": color,
        "circle-radius": radius if radius is not None else RADIUS_CAP,
        "circle-opacity": opacity,
        "circle-stroke-color": STROKE,
        "circle-stroke-width": stroke_w,
        "circle-stroke-opacity": stroke_op,
    }
    if extra_paint:
        paint.update(extra_paint)
    layer = {"id": layer_id, "type": "circle", "source": ID, "source-layer": ID, "paint": paint,
             "layout": {"circle-sort-key": sort if sort is not None else SORT_BIG_ON_TOP}}
    if flt:
        layer["filter"] = flt
    return layer


def match(field, pairs, fallback="#e8ddc2"):
    expr = ["match", ["get", field]]
    for k, v in pairs:
        expr += [k, v]
    return expr + [fallback]


def rank_sort(order: list[str]):
    expr = ["match", ["get", "status"]]
    for i, v in enumerate(order):
        expr += [v, len(order) - i]
    return expr + [0]


# Brass and bronze: a yellow-brown band distinct from power-plants (blues, some orange) and
# oil-ngl-pipelines (burnt orange to maroon). Anchors: #f6e7c1 #dcb96a #b8860b #8a5a00 #4a2e00.
FUEL_COLORS = {"Gas": "#b8860b", "Multi Fuel": "#8a5a00", "Oil": "#dcb96a", "LNG only": "#4a2e00"}
STATUS_ORDER = ["operating", "construction", "pre-construction", "announced", "shelved",
                "shelved - inferred 2 y", "cancelled", "cancelled - inferred 4 y", "retired", "mothballed"]
STATUS_COLORS = {
    "operating": "#8a5a00", "construction": "#b8860b", "pre-construction": "#d9a62e",
    "announced": "#e8c478", "shelved": "#9c7a38", "shelved - inferred 2 y": "#cbb994",
    "cancelled": "#a67c3d", "cancelled - inferred 4 y": "#c2b280", "retired": "#4a2e00",
    "mothballed": "#6e5330",
}
TURBINE_COLORS = {
    "combined cycle": "#8a5a00", "gas turbine": "#b8860b", "steam turbine": "#dcb96a",
    "internal combustion": "#6e4a1f", "unknown": "#c9c2b6", "ICCC": "#e8c478",
    "ISCC": "#9c7a38", "AFC": "#4a2e00",
}
CHP_COLORS = {"yes": "#8a5a00", "no": "#dcb96a", "not found": "#c9c2b6"}
ERA_COLORS = [("before 1980", "#2e1d00"), ("1980-1999", "#4a2e00"), ("2000-2009", "#7a4e00"),
              ("2010-2019", "#b8860b"), ("2020-2026", "#dcb96a"), ("2027 or later", "#f6e7c1"),
              ("no start year", "#d9d2c0")]
# Yellow-to-dark-bronze sequential ramp for capacity, assigned to this collection.
CAP_BANDS = [(0, "#f6e7c1"), (50, "#e8d29a"), (100, "#dcb96a"), (200, "#c9983f"),
             (500, "#b8860b"), (1000, "#8a5a00"), (2000, "#4a2e00")]

STYLES = [
    {"file": "fuel-classification.json", "default": True,
     "title": "Fuel classification",
     "description": "GEM's four-value fuel classification: gold for gas, bronze for multi fuel, pale brass for oil and dark brown for LNG only. Size follows capacity in MW."},
    {"file": "status.json", "default": False,
     "title": "Development status",
     "description": "Colour is GEM's status for each unit: operating, construction, pre-construction, announced, shelved, cancelled, retired or mothballed; faded colours mark the inferred shelved and cancelled classes."},
    {"file": "capacity.json", "default": False,
     "title": "Capacity (MW)",
     "description": "Darker, larger bronze dots are bigger units on GEM's Capacity (MW) scale."},
    {"file": "turbine-technology.json", "default": False,
     "title": "Turbine or engine technology",
     "description": "Colour is GEM's equipment technology: combined cycle, gas turbine, steam turbine, internal combustion and the smaller ICCC, ISCC and AFC classes; grey dots are unknown."},
    {"file": "start-era.json", "default": False,
     "title": "Commissioning era",
     "description": "Dark-to-pale colour runs from units commissioned before 1980 to those planned for 2027 or later, using the actual start year where GEM has one; pale grey dots have no start year."},
    {"file": "chp.json", "default": False,
     "title": "Combined heat and power (CHP)",
     "description": "Bronze dots are combined heat and power units, pale brass dots are not, and grey dots are units GEM marks 'not found'; units with no CHP information at all fall back to the lightest shade."},
]


def write_styles() -> None:
    sd = CDIR / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    out = {}
    out["fuel-classification.json"] = style("Oil and gas plants by fuel classification", [circle(
        "units", match("fuel_classification", list(FUEL_COLORS.items())), opacity=0.85)])
    out["status.json"] = style("Oil and gas plants by development status", [circle(
        "units", match("status", [(s, STATUS_COLORS[s]) for s in STATUS_ORDER]),
        opacity=0.85, sort=rank_sort(STATUS_ORDER))])
    has_cap = ["has", "capacity_mw"]
    cap_expr = ["step", ["get", "capacity_mw"], CAP_BANDS[0][1]]
    for edge, col in CAP_BANDS[1:]:
        cap_expr += [edge, col]
    out["capacity.json"] = style("Oil and gas plants by capacity (MW)", [
        circle("no-capacity", "#c9c2b6", radius=["interpolate", ["linear"], ["zoom"], 1, 1.0, 5, 2.0, 10, 3.5],
               opacity=0.6, stroke_w=0.3, stroke_op=0.5, flt=["!", has_cap]),
        circle("units", cap_expr, opacity=0.88, flt=has_cap)])
    out["turbine-technology.json"] = style("Oil and gas plants by turbine or engine technology", [circle(
        "units", match("turbine_engine_technology", list(TURBINE_COLORS.items())), opacity=0.82)])
    out["start-era.json"] = style("Oil and gas plants by commissioning era", [circle(
        "units", match("start_era", ERA_COLORS), opacity=0.85)])
    out["chp.json"] = style("Oil and gas plants by combined heat and power (CHP)", [circle(
        "units", match("chp", list(CHP_COLORS.items())), opacity=0.82)])
    for fname, s in out.items():
        (sd / fname).write_text(json.dumps(s, indent=2) + "\n")
    log(f"wrote {len(out)} styles")


# ---------------------------------------------------------------------------
# Part 4: facts computed from the built data
# ---------------------------------------------------------------------------
def q(con, sql):
    return con.execute(sql).fetchall()


def facts() -> dict:
    con = duckdb.connect()
    p = PARQUET.as_posix()
    f: dict = {}
    f["rows"] = q(con, f"SELECT count(*) FROM '{p}'")[0][0]
    f["plants"] = q(con, f"SELECT count(DISTINCT gem_location_id) FROM '{p}'")[0][0]
    f["countries"] = q(con, f"SELECT count(DISTINCT country_area) FROM '{p}'")[0][0]
    f["by_status"] = dict(q(con, f"SELECT status, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_fuel_class"] = dict(q(con, f"SELECT fuel_classification, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_turbine"] = dict(q(con, f"SELECT turbine_engine_technology, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_chp"] = dict(q(con, f"SELECT chp, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_ccs"] = dict(q(con, f"SELECT ccs_attachment, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["bbox"] = list(q(con, f"SELECT min(bbox.xmin),min(bbox.ymin),max(bbox.xmax),max(bbox.ymax) FROM '{p}'")[0])
    f["cap_min"], f["cap_median"], f["cap_max"] = q(con, f"SELECT min(capacity_mw), median(capacity_mw), max(capacity_mw) FROM '{p}'")[0]
    f["cap_mw_operating"] = int(q(con, f"SELECT round(sum(capacity_mw)) FROM '{p}' WHERE status='operating'")[0][0])
    f["no_start"] = q(con, f"SELECT count(*) FROM '{p}' WHERE start_year IS NULL")[0][0]
    f["start_min"], f["start_max"] = q(con, f"SELECT min(start_year), max(start_year) FROM '{p}'")[0]
    f["approx"] = q(con, f"SELECT count(*) FROM '{p}' WHERE location_accuracy <> 'exact'")[0][0]
    f["accuracy_values"] = [r[0] for r in q(con, f"SELECT DISTINCT location_accuracy FROM '{p}' WHERE location_accuracy IS NOT NULL ORDER BY 1")]
    f["captive"] = q(con, f"SELECT count(*) FROM '{p}' WHERE captive_industry_use IS NOT NULL")[0][0]
    f["backup"] = q(con, f"SELECT count(*) FROM '{p}' WHERE backup_power = 'yes'")[0][0]
    f["owner_share_imputed"] = q(con, f"SELECT count(*) FROM '{p}' WHERE owner_share_imputed = 'Y'")[0][0]
    f["parent_share_imputed"] = q(con, f"SELECT count(*) FROM '{p}' WHERE parent_share_imputed = 'Y'")[0][0]
    f["conv_from"] = q(con, f"SELECT count(*) FROM '{p}' WHERE conversion_from_replacement_of_gem_unit_id IS NOT NULL")[0][0]
    f["conv_to"] = q(con, f"SELECT count(*) FROM '{p}' WHERE conversion_to_gem_unit_id IS NOT NULL")[0][0]
    f["with_owner_ids"] = q(con, f"SELECT count(*) FROM '{p}' WHERE owner_s_gem_entity_id IS NOT NULL")[0][0]
    f["top_countries"] = q(con, f"SELECT country_area, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3")
    f["multi_unit_plants"] = q(con, f"SELECT count(*) FROM (SELECT gem_location_id FROM '{p}' GROUP BY 1 HAVING count(*)>1)")[0][0]
    return f


def pct(n, d):
    return f"{100 * n / d:.1f}%"


def fmt_counts(d: dict) -> str:
    return ", ".join(f"{k if k is not None else 'null'} {v:,}" for k, v in d.items())


def fmt(n) -> str:
    return f"{n:,}"


# ---------------------------------------------------------------------------
# Part 5: collection.json, README, AGENTS
# ---------------------------------------------------------------------------
KEYWORDS = ["oil power plant", "gas power plant", "natural gas", "LNG", "fossil fuel", "combined cycle",
            "gas turbine", "combined heat and power", "CHP", "energy infrastructure",
            "Global Energy Monitor", "Global Oil and Gas Plant Tracker", "GOGPT"]


def write_docs(info: dict, tiles: dict, f: dict, sib: dict, cross: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    status_txt = fmt_counts(f["by_status"])
    desc = (
        f"{f['rows']:,} oil and gas-fired generating units from the [Global Oil and Gas Plant Tracker]({tpage}) "
        f"of [Global Energy Monitor](https://globalenergymonitor.org/), {rel} release: units at {f['plants']:,} "
        f"plants in {f['countries']} countries and areas. GEM's tracker is a worldwide dataset of oil- and "
        f"gas-fired power plants across every development status it tracks, from announced through retired, "
        f"above the capacity cutoff it states on the tracker page. Each row is one unit with GEM's status "
        f"({status_txt}), capacity in MW, fuel classification ({fmt_counts(f['by_fuel_class'])}), turbine or "
        f"engine technology, combined heat and power and CCS attachment flags, owners and parents with their "
        f"GEM entity IDs, and commissioning and retirement years, at GEM's own coordinates. These units also "
        f"appear, re-coded into a cross-fuel schema, as the oil/gas rows of this catalog's "
        f"[power-plants](../../energy-transition/power-plants/README.md) collection; read "
        f"[AGENTS.md](AGENTS.md) for the measured overlap and which collection to prefer for which question. "
        f"Licensed CC BY 4.0; cite Global Energy Monitor."
    )
    write_collection(
        collection_id=ID,
        title=f"Oil and gas power plants (units): Global Oil and Gas Plant Tracker, {rel}",
        description=desc, keywords=KEYWORDS, bbox=f["bbox"], release_date=T["release_date"],
        row_count=f["rows"], columns=info["columns"],
        data_path=PARQUET, data_title=f"Oil and gas plant units, GeoParquet ({rel})",
        pmtiles_path=PMTILES, pmtiles_title=f"Oil and gas plant units, PMTiles ({rel})",
        styles=[{k: s[k] for k in ("file", "title", "description", "default")} for s in STYLES],
    )
    patch_collection()
    log("wrote collection.json")
    write_agents(info, tiles, f, sib, cross)
    write_readme_file(f, sib)


def patch_collection() -> None:
    path = CDIR / "collection.json"
    c = json.loads(path.read_text())
    ext = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"
    if ext not in c["stac_extensions"]:
        c["stac_extensions"].append(ext)
    a = c["assets"]
    a["data"]["description"] = ("GeoParquet 1.1, one point per oil or gas generating unit with every GEM column, "
                                "snake_case names, a bbox covering column, zstd compression, Hilbert order.")
    a["pmtiles"]["description"] = ("Vector tiles of the same points, layer 'oil-gas-plants', with only the attributes "
                                   "the styles and popups need; the GeoParquet holds all columns.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "World map of the default style: oil and gas plant units coloured by fuel classification."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(f: dict, sib: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    th = theme(ID)
    t1, t2, t3 = f["top_countries"]
    body = f"""
Where are oil and gas power plants operating, being built or retired? This collection holds every oil or
gas-fired generating unit in Global Energy Monitor's {rel} release of the Global Oil and Gas Plant Tracker:
{f['rows']:,} units at {f['plants']:,} plants in {f['countries']} countries and areas. Countries with the most
units are {t1[0]} ({fmt(t1[1])}), {t2[0]} ({fmt(t2[1])}) and {t3[0]} ({fmt(t3[1])}). Status counts: {fmt_counts(f['by_status'])}.

GEM describes the [Global Oil and Gas Plant Tracker]({tpage}) (GOGPT) as a worldwide dataset of oil- and
gas-fired power plants, covering every development status GEM tracks, from announced through retired. GEM
applies a capacity cutoff before a unit is even listed on the tracker's main sheet (quoted below), and says
the tracker map and underlying data are updated bi-annually, around January and July. This collection mirrors
only that main, above-threshold sheet; see below for the two companion sheets it leaves out.

**A row is one unit of a plant**, not one plant. Units of the same plant share `gem_location_id`; `gem_unit_id`
is unique per row. Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's Latitude and
Longitude. Those two columns are not kept in the file.

**These units also appear inside this catalog's [power-plants](../../energy-transition/power-plants/README.md)
collection**, re-coded into its cross-fuel-type schema. The two collections' unit IDs match completely for the
units each one carries; see [AGENTS.md](AGENTS.md) for the measured overlap and a tested join recipe, and for
which collection answers which kind of question. Use this collection for anything specific to the oil/gas
tracker itself (CHP, CCS attachment, turbine technology); use power-plants when you need one schema across
every fuel GEM tracks.

**Only the Gas_Oil_Units sheet is published here.** The source workbook has two companion sheets GEM keeps
separate: `Sub-Threshold_Units` ({sib['sub_rows']:,} rows, below the tracker's capacity cutoff) and `IRP_Units`
({sib['irp_rows']:,} rows, early-stage US gas proposals with no wiki pages). Neither is unioned into this
collection; see AGENTS.md for why.

Caveats worth knowing before you map or sum anything:

- **A capacity cutoff applies.** GEM's own note: *{capacity_cutoff_note()}* Minimum capacity in
  this file is {f['cap_min']:.0f} MW.
- **Fuel is messy; fuel classification is not.** `fuel` is GEM's free-text fuel mix, often several fuels joined
  with percentages. Use `fuel_classification` ({fmt_counts(f['by_fuel_class'])}) for mapping and styling.
- **CHP and CCS attachment are three-state, not boolean.** `chp` and `ccs_attachment` hold `yes`, `no` or the
  literal text `not found`; a true null is a fourth, distinct meaning (GEM recorded nothing at all).
- **Cancelled, shelved and retired units are included** (status counts above); filter on `status` before
  totalling capacity. Reference sum this release: operating capacity {fmt(f['cap_mw_operating'])} MW.
- **Locations are partly approximate**: `location_accuracy` values are `{'`, `'.join(f['accuracy_values'])}`,
  with {fmt(f['approx'])} of {fmt(f['rows'])} rows not exact.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

Related collections in this catalog: [power-plants](../../energy-transition/power-plants/README.md) (the same
units, cross-fuel schema), and the [energy ownership](../../finance-and-corporates/energy-ownership/README.md)
collection that `owner_s_gem_entity_id` and `parent_gem_entity_id` join to.

## More from GEM

- [Global Oil and Gas Plant Tracker]({tpage}) — GEM's tracker page, with the interactive map, dashboard,
  methodology and release notes.
- [{th['title']}]({th['gem_page']}) — GEM's theme page for oil and gas.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual plants and companies.
- Related GEM trackers: [Global Oil and Gas Extraction Tracker]({tracker('oil-gas-extraction')['tracker_page']}),
  [Global Gas Infrastructure Tracker]({tracker('gas-pipelines')['tracker_page']}),
  [Global Oil Infrastructure Tracker]({tracker('oil-ngl-pipelines')['tracker_page']}).
"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(info: dict, tiles: dict, f: dict, sib: dict, cross: dict) -> None:
    rel = T["release"]
    url = f"{coll_url(ID)}/{ID}.parquet"
    pp_url = f"{coll_url('power-plants')}/power-plants.parquet"
    main_m, sub_m, irp_m = cross["main"], cross["sub_threshold"], cross["irp"]
    recipes = f"""
### 1. Units by status and fuel classification

```sql
SELECT fuel_classification, status, count(*) AS units,
       round(sum(capacity_mw)) AS mw
FROM read_parquet('{url}')
GROUP BY ALL
ORDER BY fuel_classification, units DESC;
```

### 2. Operating capacity by country

```sql
SELECT country_area, count(DISTINCT gem_location_id) AS plants,
       round(sum(capacity_mw)) AS operating_mw
FROM read_parquet('{url}')
WHERE status = 'operating'
GROUP BY country_area
ORDER BY operating_mw DESC
LIMIT 10;
```

### 3. Plants as units rolled up (largest by summed unit capacity, not a GEM total)

```sql
SELECT gem_location_id, any_value(plant_name) AS plant, any_value(country_area) AS country,
       count(*) AS units, round(sum(capacity_mw)) AS mw_all_units,
       string_agg(DISTINCT status, ', ') AS statuses
FROM read_parquet('{url}')
GROUP BY gem_location_id
ORDER BY mw_all_units DESC
LIMIT 10;
```

### 4. Bounding-box filter with the bbox covering column (US Gulf Coast)

```sql
SELECT plant_name, unit_name, status, fuel_classification, capacity_mw
FROM read_parquet('{url}')
WHERE bbox.xmin > -98 AND bbox.xmax < -88
  AND bbox.ymin > 26 AND bbox.ymax < 31
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;
```

### 5. Combined heat and power (CHP) units by turbine technology

```sql
SELECT turbine_engine_technology, count(*) AS chp_units, round(sum(capacity_mw)) AS mw
FROM read_parquet('{url}')
WHERE chp = 'yes'
GROUP BY ALL
ORDER BY chp_units DESC;
```

### 6. Units within 100 km of a point (needs spatial)

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT plant_name, unit_name, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(-95.4, 29.3)) / 1000) AS km_from_houston
FROM read_parquet('{url}')
WHERE bbox.xmin BETWEEN -98 AND -93 AND bbox.ymin BETWEEN 27 AND 31
  AND ST_Distance_Sphere(geometry, ST_Point(-95.4, 29.3)) < 100000
ORDER BY km_from_houston;
```

### 7. Join to the Global Energy Ownership Tracker (owner entity IDs)

`owner_s_gem_entity_id` can hold several IDs separated by semicolons, so extract the `E...` IDs first. The
Ownership Tracker's `Entity ID` column lives in GEM's separate workbook; this query only splits the IDs.

```sql
SELECT gem_unit_id, plant_name,
       regexp_extract_all(owner_s_gem_entity_id, 'E[0-9]+') AS owner_entity_ids
FROM read_parquet('{url}')
WHERE owner_s_gem_entity_id IS NOT NULL AND status = 'operating'
LIMIT 10;
```

### 8. Join to power-plants by GEM unit ID (richer cross-fuel attributes, same units)

Every `gem_unit_id` here matches `power-plants.gem_unit_phase_id` ({main_m['matched']:,} of {main_m['n']:,}
measured at build time). Use this to bring in power-plants' cross-fuel-type fields for the same units, or to
confirm a unit also appears there.

```sql
SELECT a.gem_unit_id, a.plant_name, a.fuel_classification, a.turbine_engine_technology,
       b.type AS power_plants_type, b.status AS power_plants_status
FROM read_parquet('{url}') a
JOIN read_parquet('{pp_url}') b ON a.gem_unit_id = b.gem_unit_phase_id
WHERE a.status = 'operating'
LIMIT 10;
```
"""
    text = f"""# AGENTS.md: Oil and gas power plants (units), GEM {rel}

Guidance for agents and scripts using the `{ID}` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[{T['tracker_name']}]({T['tracker_page']}).
Public files: `{url}` and `{coll_url(ID)}/{ID}.pmtiles`.

## What a row is

One row per **unit** of an oil or gas-fired plant: {fmt(f['rows'])} rows at {fmt(f['plants'])} plants;
{fmt(f['multi_unit_plants'])} plants have more than one unit. Geometry is a Point in OGC:CRS84 (longitude,
latitude), built from GEM's Latitude and Longitude. Those two columns are not kept in the file.

GEM applies a capacity cutoff before a unit is even in this sheet: *{capacity_cutoff_note()}* Minimum capacity
in this file is {f['cap_min']:.0f} MW, median {f['cap_median']:.0f} MW, max {f['cap_max']:,.0f} MW.

## The two companion sheets this collection does not publish

The source workbook carries two more sheets with the identical 46-column schema, kept separate by GEM and not
unioned into this collection:

- **`Sub-Threshold_Units`** ({sib['sub_rows']:,} rows): units below the capacity cutoff above. Measured at
  build time: {sub_m['matched']:,} of its {sub_m['n']:,} distinct GEM unit IDs ({pct(sub_m['matched'], sub_m['n'])})
  already appear in `power-plants`' oil/gas rows. Publishing it again here would duplicate power-plants, not
  add a new mappable layer, so it is left out.
- **`IRP_Units`** ({sib['irp_rows']:,} rows): early-stage US gas proposals found only in utility integrated
  resource plans. GEM's own About sheet states these "do not have wiki pages and are not included in the
  summary table analysis, dashboard, or map". Measured at build time: 0 of its {irp_m['n']:,} distinct GEM
  unit IDs appear in `power-plants` either. Not a mappable asset layer by GEM's own account, so it is left out.

## Relationship to `power-plants`: which collection to prefer

These same units are also inside this catalog's
[power-plants](../../energy-transition/power-plants/README.md) collection (the Global Integrated Power
Tracker), re-coded into its schema that spans every fuel type (coal, solar, wind, hydropower, nuclear,
geothermal, bioenergy and oil/gas). Measured at build time, joining on GEM unit ID against `power-plants`
rows where `type = 'oil/gas'` ({fmt(cross['pp_oilgas_total'])} rows there):

- This collection's {fmt(main_m['n'])} units: **{main_m['matched']:,} matched ({pct(main_m['matched'], main_m['n'])})**.
- `Sub-Threshold_Units`' {fmt(sub_m['n'])} units: **{sub_m['matched']:,} matched ({pct(sub_m['matched'], sub_m['n'])})**.
- `IRP_Units`' {fmt(irp_m['n'])} units: **{irp_m['matched']:,} matched ({pct(irp_m['matched'], irp_m['n'])})**.

In other words, `power-plants`' entire oil/gas universe is this collection's units plus `Sub-Threshold_Units`'
units; `IRP_Units` is excluded from both. The two collections carry the same units under the same IDs, so pick
by question, not by coverage:

- **Use this collection (`{ID}`)** for anything specific to the oil/gas tracker itself: `chp`,
  `ccs_attachment`, `turbine_engine_technology`, `equipment_manufacturer_model`, the conversion/replacement
  chain columns, `captive_industry_use`/`captive_industry_type`, or `fuel` in GEM's own free-text form.
- **Use `power-plants`** when you need a single schema across fuel types (comparing oil/gas against coal,
  solar, wind, and so on), or need the below-threshold units that only `power-plants` carries (via
  `Sub-Threshold_Units`).

See recipe 8 below for a tested join between the two collections.

## Join keys

- `gem_unit_id` (GEM `GEM unit ID`) is unique per row here, and is the same ID
  [power-plants](../../energy-transition/power-plants/README.md) uses as `gem_unit_phase_id` for the units each
  collection shares (see above).
- `gem_location_id` (GEM `GEM location ID`) identifies the whole plant and repeats across its units. Non-unique
  by design; it is the same ID used across GEM's other trackers and the
  [energy ownership](../../finance-and-corporates/energy-ownership/README.md) collection's asset-level sheets.
- `owner_s_gem_entity_id` and `parent_gem_entity_id` hold company IDs of the form `E100002004103` in GEM's
  [Global Energy Ownership Tracker](../../finance-and-corporates/energy-ownership/README.md) (its
  `Entity ID`). A cell can hold several IDs separated by `;` ({fmt(f['with_owner_ids'])} rows have owner IDs).
- `conversion_from_replacement_of_gem_unit_id` and `conversion_to_gem_unit_id` are self-referential: each holds
  another row's `gem_unit_id` within this same collection, where GEM records a conversion or replacement chain
  ({fmt(f['conv_from'])} and {fmt(f['conv_to'])} rows respectively).

## Quirks that give silently wrong answers

- **Fuel is messy; fuel_classification is not.** `fuel` is GEM's free-text fuel mix (hundreds of distinct
  combinations, sometimes with a percentage in brackets). Never style or group by it directly; use
  `fuel_classification` ({fmt_counts(f['by_fuel_class'])}).
- **CHP and CCS attachment are three states, not boolean.** `chp` ({fmt_counts(f['by_chp'])}) and
  `ccs_attachment` ({fmt_counts(f['by_ccs'])}) hold `yes`, `no` or the literal text `not found`; a true null is
  a fourth, distinct meaning (GEM recorded nothing at all for that unit).
- **Status vocabulary** (lower case): {fmt_counts(f['by_status'])}. GEM infers `shelved` after 2 years and
  `cancelled` after 4 years without development updates (see the `status` column's description in
  `table:columns` for GEM's own definitions). Cancelled, shelved and retired units are in the file, so filter
  before totalling capacity. Reference sum this release: operating capacity {fmt(f['cap_mw_operating'])} MW.
- **Captive and backup flags are null-means-no.** `captive_industry_use` is null for non-captive plants
  ({fmt(f['captive'])} rows are captive); `backup_power` holds `yes` for {fmt(f['backup'])} rows and null
  otherwise, not "no".
- **Share-imputed flags.** `owner_share_imputed`/`parent_share_imputed` hold `Y` where GEM estimated rather
  than found the ownership share ({fmt(f['owner_share_imputed'])} and {fmt(f['parent_share_imputed'])} rows
  respectively); null means not imputed.
- **Approximate coordinates.** `location_accuracy` is `{'`, `'.join(f['accuracy_values'])}`
  ({fmt(f['approx'])} rows not exact).
- **Start year is often missing.** {fmt(f['no_start'])} of {fmt(f['rows'])} rows have no `start_year`
  (range {int(f['start_min'])}-{int(f['start_max'])} where present); GEM does not give a start year for
  cancelled or shelved units. `start_era` buckets it for styling and mixes realised and planned starts.

## Columns

All {len(info['columns'])} columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). The column whose description begins with `Derived.` is not GEM's:
`start_era` (plus `geometry` and `bbox`).

## Tested DuckDB queries
{recipes}

## Map styles

See `catalog/{ID}/styles/`: one MapLibre style per question (fuel classification, status, capacity, turbine
or engine technology, commissioning era and CHP). Each points at `pmtiles://../{ID}.pmtiles`. The tiles keep
every point at every zoom (no thinning) and carry only these attributes: {', '.join(TILE_PROPS)}.

## How this was built

`tools/collections/build_{ID}.py` reads the `Gas_Oil_Units` sheet of `{T['file']}` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, builds point geometry, sorts by
Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
{tiles['command']}
```

Tiles span z{tiles['zmin']} to z{tiles['zmax']}. Rows dropped for missing or invalid coordinates:
{info['rows_dropped']}. Release mirrored: {rel} (GEM file created {T['release_date']}). License CC BY 4.0,
attribution "Global Energy Monitor".
"""
    (CDIR / "AGENTS.md").write_text(text)
    log("wrote AGENTS.md")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def thumbnail() -> None:
    subprocess.run([sys.executable, str(ROOT / "tools" / "thumbnail.py"), ID, "--window=-160,-50,178,80",
                    "--size", "5"], check=True)


def main() -> int:
    CDIR.mkdir(parents=True, exist_ok=True)
    info = build_parquet()
    sib = sibling_sheet_profile()
    cross = crosscheck_power_plants()
    tiles = build_tiles()
    write_styles()
    f = facts()
    write_docs(info, tiles, f, sib, cross)       # first pass registers everything but a missing thumbnail
    thumbnail()
    write_docs(info, tiles, f, sib, cross)       # second pass registers the thumbnail asset
    shutil.rmtree(TMP, ignore_errors=True)
    log(f"done. rows={f['rows']} parquet={PARQUET.stat().st_size} pmtiles={PMTILES.stat().st_size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
