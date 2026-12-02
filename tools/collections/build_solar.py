#!/usr/bin/env python3
"""Build the `solar` collection end to end.

    python tools/collections/build_solar.py

Reads staging/raw/<workbook>/Utility-Scale_1_MW.parquet (+ About.parquet for
GEM's own variable definitions), and writes:

  staging/publish/solar/solar.parquet   GeoParquet 1.1
  staging/publish/solar/solar.pmtiles   tylertoo tiles
  catalog/solar/{collection.json,README.md,AGENTS.md,thumbnail.png}
  catalog/solar/styles/*.json

Nothing quoted in the docs is hard-coded: counts, dates and distributions are
computed here, release and file names come from tools/sources.json.

Layer decision: only the utility-scale sheet is published. The tracker's
other sheet, Distributed_1_MW, has no coordinates and no GEM location ID: it
is a 31-row, one-row-per-country table of below-1-MW rooftop/distributed
capacity, not an asset-level layer. There is nothing to map it against (no
country boundary layer in this catalog) and no join key to attach it to the
utility-scale points, so a second layer from it would be a thin table with
no geometry rather than a usable map layer. See AGENTS.md for the full note.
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
from gemcommon import (  # noqa: E402
    CATALOG, GEM_LICENSE_PAGE, LICENSE_URL, PUBLIC_BASE, PUBLISH, RAW, raw_dir, snake,
    tracker, write_collection, write_readme,
)

ID = "solar"
T = tracker(ID)
BIN = Path(sys.executable).parent
RAW_DIR = raw_dir(ID)
RAW_SHEET = RAW_DIR / "Utility-Scale_1_MW.parquet"
RAW_DISTRIBUTED = RAW_DIR / "Distributed_1_MW.parquet"
RAW_ABOUT = RAW_DIR / "About.parquet"
OUT = publish_dir(ID)
PARQUET = OUT / f"{ID}.parquet"
PMTILES = OUT / f"{ID}.pmtiles"
CDIR = catalog_dir(ID)
TMP = ROOT / "staging" / "tmp" / ID
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"
YEAR_COLS = ("Start year", "Retired year")
FLAGS = ("Hydrogen", "Associated Storage")

# What the mirror adds to GEM's own definition of a column. Never a new meaning.
ADDENDA = {
    "Location accuracy": (
        "GEM's sheet holds a capitalised duplicate, \"Approximate\", alongside \"approximate\"; "
        "both are kept verbatim as separate values rather than merged, since the house rule here "
        "is to change no values."
    ),
    "Other IDs (location)": (
        "A record whose Other IDs (location) or Other IDs (unit/phase) holds a TransitionZero ID "
        "(text \"TZ:\") or a wiki-solar ID (text \"WKSL:\") is flagged by the derived "
        "transitionzero_sourced and wikisolar_sourced columns; see their descriptions and AGENTS.md."
    ),
    "Other IDs (unit/phase)": (
        "A record whose Other IDs (location) or Other IDs (unit/phase) holds a TransitionZero ID "
        "(text \"TZ:\") or a wiki-solar ID (text \"WKSL:\") is flagged by the derived "
        "transitionzero_sourced and wikisolar_sourced columns; see their descriptions and AGENTS.md."
    ),
    "Hydrogen": "Stored as integer 1 where GEM flags the phase; null means not flagged (GEM's column is blank), not that GEM confirmed no hydrogen production.",
    "Associated Storage": "Stored as integer 1 where GEM flags the phase; null means not flagged, not that GEM confirmed no storage.",
    "GEM location ID": "Join key to the Global Energy Ownership Tracker's asset-level sheets and to other GEM trackers that share a location.",
    "GEM phase ID": "Unique per row of this collection.",
}
YEAR_NOTE = "Stored as integer (a year); GEM stores whole-number years."

DERIVED = [
    ("transitionzero_sourced", "bool",
     "Derived. True when the record's Other IDs (location) or Other IDs (unit/phase) holds a "
     "TransitionZero ID (the text \"TZ:\"). GEM states such records were partially or fully "
     "sourced from the TransitionZero Solar Asset Mapper, August 2025, distributed under "
     "CC BY-NC 4.0, quoted verbatim in AGENTS.md. Not a GEM column. Source columns: "
     '"Other IDs (location)", "Other IDs (unit/phase)".'),
    ("wikisolar_sourced", "bool",
     "Derived. True when the record's Other IDs (location) or Other IDs (unit/phase) holds a "
     "wiki-solar ID (the text \"WKSL:\"). GEM states such records were partially or fully sourced "
     "from the wiki-solar.org April 2023 proprietary dataset, quoted verbatim in AGENTS.md. Not a "
     'GEM column. Source columns: "Other IDs (location)", "Other IDs (unit/phase)".'),
    ("third_party_source", "string",
     "Derived, for map styling only: 'transitionzero' or 'wikisolar' when exactly one of the two "
     "flags above is set, 'both' when both are, 'none' when neither is (GEM's own research only). "
     "Carries the same meaning as transitionzero_sourced/wikisolar_sourced, just as one field. "
     'Source columns: "transitionzero_sourced", "wikisolar_sourced".'),
    ("start_era", "string",
     "Derived. start_year grouped into: before 1990, 1990-1999, 2000-2009, 2010-2019, 2020-2026, "
     "2027 or later, and 'no start year' where start_year is null. Mixes realised and planned "
     'starts; check status. Source column: "Start year".'),
]


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


def gem_dictionary() -> dict[str, tuple[str, str]]:
    """GEM 'Column Name' -> (units, definition), from the About sheet's Columns block."""
    rows = duckdb.connect().sql(f"select * from '{RAW_ABOUT}'").fetchall()
    start = next(i for i, r in enumerate(rows) if r[0] == "Columns")
    out = {}
    for r in rows[start + 2:]:
        if r[0] is None:
            break
        out[r[0].strip()] = ((r[1] or "").strip(), (r[2] or "").strip())
    return out


def gem_notices() -> dict[str, str]:
    """Licensing text quoted verbatim from the solar About sheet."""
    rows = [r[0] for r in duckdb.connect().sql(f"select * from '{RAW_ABOUT}'").fetchall() if r[0]]
    cc = next(t for t in rows if t.startswith("Copyright") and "Attribution 4.0" in t and "Non-Commercial" not in t)
    tz = next(t for t in rows if "TZ ID" in t)
    wk = next(t for t in rows if "WKSL" in t)
    return {"cc": cc.strip(), "tz": tz.strip(), "wk": wk.strip()}


def build_parquet() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    src = RAW_SHEET.as_posix()
    raw_cols = con.execute(f"DESCRIBE SELECT * FROM '{src}'").fetchall()
    dic = gem_dictionary()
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
        units, definition = dic.get(header, ("", ""))
        desc = definition.rstrip(".") + "." if definition else "GEM's About sheet does not define this column."
        if units:
            desc += f" Units: {units}."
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
        elif header in FLAGS:
            add(f"CASE WHEN {q} = 'True' THEN 1 ELSE NULL END", name, "int32", desc)
        elif dtype == "DOUBLE":
            add(q, name, "float64", desc)
        else:
            add(q, name, "string", desc)

    # Derived licensing flags and style helpers (see DERIVED for descriptions).
    ids = 'coalesce("Other IDs (location)", \'\') || \',\' || coalesce("Other IDs (unit/phase)", \'\')'
    tz_sql = f"regexp_matches({ids}, '(^|,)\\s*TZ:')"
    wk_sql = f"regexp_matches({ids}, '(^|,)\\s*WKSL:')"
    sy = 'try_cast("Start year" AS INTEGER)'
    derived_sql = {
        "transitionzero_sourced": tz_sql,
        "wikisolar_sourced": wk_sql,
        "third_party_source": (
            f"CASE WHEN {tz_sql} AND {wk_sql} THEN 'both' WHEN {tz_sql} THEN 'transitionzero' "
            f"WHEN {wk_sql} THEN 'wikisolar' ELSE 'none' END"
        ),
        "start_era": (
            f"CASE WHEN {sy} IS NULL THEN 'no start year' WHEN {sy} < 1990 THEN 'before 1990' "
            f"WHEN {sy} < 2000 THEN '1990-1999' WHEN {sy} < 2010 THEN '2000-2009' "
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


def distributed_profile() -> dict:
    """Facts about the excluded Distributed_1_MW sheet, quoted in the docs."""
    con = duckdb.connect()
    df = pd.read_parquet(RAW_DISTRIBUTED)
    return {
        "rows": len(df),
        "countries": int(df["Country/Area"].nunique()),
        "total_mw": int(df["Capacity (MW)"].sum()),
        "has_coords": any(c in df.columns for c in ("Latitude", "Longitude")),
        "has_id": any("GEM" in c for c in df.columns),
    }


# ---------------------------------------------------------------------------
# Part 2: PMTiles
# ---------------------------------------------------------------------------
TILE_PROPS = [
    "project_name", "phase_name", "country_area", "status", "capacity_mw", "capacity_rating",
    "technology_type", "start_year", "start_era", "third_party_source", "gem_location_id",
    "gem_phase_id",
]
MAX_ZOOM = 10
DROP_RATE = "1.3"  # matches power-plants, the other 100k+-row point collection


def tile_command() -> list[str]:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN / "tylertoo"), "tiles", str(PARQUET), str(PMTILES),
        "--layer-name", ID, "--max-zoom", str(MAX_ZOOM), "--drop-rate", DROP_RATE,
        "--sort-key", "capacity_mw", "--sort-direction", "desc",
        "--feature-order", "capacity_mw:desc",
        "--name", "GEM utility-scale solar (phases)",
        "--description", f"{T['tracker_name']}, {T['release']} release, one point per utility-scale solar phase",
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
STROKE = "#2a0a3a"
CAP = ["coalesce", ["get", "capacity_mw"], 2]


def cap_radius(z_small_mid_big):
    """Radius in px that grows with zoom and, within each zoom, with capacity (MW)."""
    out = ["interpolate", ["linear"], ["zoom"]]
    for z, (lo, mid, hi) in z_small_mid_big:
        out += [z, ["interpolate", ["linear"], CAP, 0, lo, 50, mid, 1000, hi]]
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


def match(field, pairs, fallback="#ece8f2"):
    expr = ["match", ["get", field]]
    for k, v in pairs:
        expr += [k, v]
    return expr + [fallback]


def rank_sort(order: list[str]):
    expr = ["match", ["get", "status"]]
    for i, v in enumerate(order):
        expr += [v, len(order) - i]
    return expr + [0]


STATUS_ORDER = ["operating", "construction", "pre-construction", "announced", "shelved",
                "shelved - inferred 2 y", "cancelled", "cancelled - inferred 4 y", "retired", "mothballed"]
STATUS_COLORS = {
    "operating": "#1b9e5a", "construction": "#ff8c00", "pre-construction": "#3a86ff",
    "announced": "#8338ec", "shelved": "#6c757d", "shelved - inferred 2 y": "#adb5bd",
    "cancelled": "#e63946", "cancelled - inferred 4 y": "#ffb4a2", "retired": "#343a40",
    "mothballed": "#9c6644",
}
TECH_COLORS = {"PV": "#0077b6", "Assumed PV": "#90e0ef", "Solar Thermal": "#f4a261"}
RATING_COLORS = {"MWac": "#4361ee", "MWp/dc": "#7209b7", "unknown": "#9d8189"}
ERA_COLORS = [("before 1990", "#003049"), ("1990-1999", "#00587a"), ("2000-2009", "#0a9396"),
              ("2010-2019", "#94d2bd"), ("2020-2026", "#e9d8a6"), ("2027 or later", "#ee9b00"),
              ("no start year", "#ced4da")]
# Yellow-to-deep-red sequential ramp for capacity, assigned to this collection.
CAP_BANDS = [(0, "#ffffcc"), (5, "#ffeda0"), (20, "#fed976"), (50, "#feb24c"),
             (100, "#fd8d3c"), (300, "#f03b20"), (1000, "#bd0026")]
SOURCE_COLORS = {"none": "#e0e0e0", "transitionzero": "#d90429", "wikisolar": "#3a0ca3", "both": "#f72585"}

STYLES = [
    {"file": "status.json", "default": True,
     "title": "Development status",
     "description": "Colour is GEM's status for each utility-scale phase: operating, construction, pre-construction, announced, shelved, cancelled, retired or mothballed; faded colours mark the inferred shelved and cancelled classes. Size follows capacity in MW."},
    {"file": "capacity.json", "default": False,
     "title": "Capacity (MW)",
     "description": "Darker, larger yellow-to-red dots are bigger phases on GEM's Capacity (MW) scale."},
    {"file": "technology.json", "default": False,
     "title": "Technology type",
     "description": "Blue dots use photovoltaic (PV) cells, pale blue dots are assumed PV where GEM found no technology stated, and orange dots are solar thermal."},
    {"file": "capacity-rating.json", "default": False,
     "title": "Capacity rating convention",
     "description": "Which capacity convention GEM reports: MWac (grid-tied AC), MWp/dc (panel DC/peak rating) or unknown where GEM could not tell. The two conventions are not directly comparable."},
    {"file": "start-era.json", "default": False,
     "title": "Start year",
     "description": "Dark-to-light colour runs from phases that started before 1990 to those planned for 2027 or later; grey dots have no start year (cancelled or shelved phases rarely carry one)."},
    {"file": "third-party-source.json", "default": False,
     "title": "Third-party sourced rows (licensing)",
     "description": "Red dots carry a TransitionZero ID (CC BY-NC 4.0), purple dots a wiki-solar ID (proprietary), and magenta dots both; pale grey dots are sourced by GEM alone. See AGENTS.md before any commercial use."},
]


def write_styles() -> None:
    sd = CDIR / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    out = {}
    out["status.json"] = style("Solar phases by development status", [circle(
        "phases", match("status", [(s, STATUS_COLORS[s]) for s in STATUS_ORDER]),
        opacity=0.85, sort=rank_sort(STATUS_ORDER))])
    has_cap = ["has", "capacity_mw"]
    cap_expr = ["step", ["get", "capacity_mw"], CAP_BANDS[0][1]]
    for edge, col in CAP_BANDS[1:]:
        cap_expr += [edge, col]
    out["capacity.json"] = style("Solar phases by capacity (MW)", [
        circle("no-capacity", "#bdbdc6", radius=["interpolate", ["linear"], ["zoom"], 1, 1.0, 5, 2.0, 10, 3.5],
               opacity=0.6, stroke_w=0.3, stroke_op=0.5, flt=["!", has_cap]),
        circle("phases", cap_expr, opacity=0.88, flt=has_cap)])
    out["technology.json"] = style("Solar phases by technology type", [circle(
        "phases", match("technology_type", list(TECH_COLORS.items())), opacity=0.82)])
    out["capacity-rating.json"] = style("Solar phases by capacity rating convention", [circle(
        "phases", match("capacity_rating", list(RATING_COLORS.items())), opacity=0.82)])
    out["start-era.json"] = style("Solar phases by start year", [circle(
        "phases", match("start_era", ERA_COLORS), opacity=0.85)])
    out["third-party-source.json"] = style("Solar phases by third-party source", [circle(
        "phases", match("third_party_source", list(SOURCE_COLORS.items())),
        opacity=["match", ["get", "third_party_source"], "none", 0.45, 0.9])])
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
    f["locations"] = q(con, f"SELECT count(DISTINCT gem_location_id) FROM '{p}'")[0][0]
    f["countries"] = q(con, f"SELECT count(DISTINCT country_area) FROM '{p}'")[0][0]
    f["by_status"] = dict(q(con, f"SELECT status, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_tech"] = dict(q(con, f"SELECT technology_type, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_rating"] = dict(q(con, f"SELECT capacity_rating, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["bbox"] = list(q(con, f"SELECT min(bbox.xmin),min(bbox.ymin),max(bbox.xmax),max(bbox.ymax) FROM '{p}'")[0])
    f["cap_median"], f["cap_max"] = q(con, f"SELECT median(capacity_mw), max(capacity_mw) FROM '{p}'")[0]
    f["cap_mw_operating"] = q(con, f"SELECT round(sum(capacity_mw)) FROM '{p}' WHERE status='operating'")[0][0]
    f["accuracy_values"] = [r[0] for r in q(con, f"SELECT DISTINCT location_accuracy FROM '{p}' WHERE location_accuracy IS NOT NULL ORDER BY 1")]
    f["approx_cap_dup"] = q(con, f"SELECT count(*) FROM '{p}' WHERE location_accuracy = 'Approximate'")[0][0]
    f["approx_lower"] = q(con, f"SELECT count(*) FROM '{p}' WHERE location_accuracy = 'approximate'")[0][0]
    f["exact"] = q(con, f"SELECT count(*) FROM '{p}' WHERE location_accuracy = 'exact'")[0][0]
    f["tz"] = q(con, f"SELECT count(*) FROM '{p}' WHERE transitionzero_sourced")[0][0]
    f["wk"] = q(con, f"SELECT count(*) FROM '{p}' WHERE wikisolar_sourced")[0][0]
    f["both"] = q(con, f"SELECT count(*) FROM '{p}' WHERE transitionzero_sourced AND wikisolar_sourced")[0][0]
    f["either"] = q(con, f"SELECT count(*) FROM '{p}' WHERE transitionzero_sourced OR wikisolar_sourced")[0][0]
    f["clean"] = f["rows"] - f["either"]
    f["by_source"] = dict(q(con, f"SELECT third_party_source, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["no_start"] = q(con, f"SELECT count(*) FROM '{p}' WHERE start_year IS NULL")[0][0]
    f["start_min"], f["start_max"] = q(con, f"SELECT min(start_year), max(start_year) FROM '{p}'")[0]
    f["hydrogen"] = q(con, f"SELECT count(*) FROM '{p}' WHERE hydrogen = 1")[0][0]
    f["storage"] = q(con, f"SELECT count(*) FROM '{p}' WHERE associated_storage = 1")[0][0]
    f["top_countries"] = q(con, f"SELECT country_area, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3")
    f["with_owner"] = q(con, f"SELECT count(*) FROM '{p}' WHERE owner IS NOT NULL")[0][0]
    return f


def fmt_counts(d: dict) -> str:
    return ", ".join(f"{k} {v:,}" for k, v in d.items())


def fmt(n) -> str:
    return f"{n:,}"


def quote(text: str) -> str:
    return "\n".join("> " + ln for ln in text.splitlines() if ln.strip())


# ---------------------------------------------------------------------------
# Part 5: collection.json, README, AGENTS
# ---------------------------------------------------------------------------
KEYWORDS = ["solar", "utility-scale solar", "photovoltaic", "PV", "solar thermal", "solar power",
            "renewable energy", "energy infrastructure", "Global Energy Monitor",
            "Global Solar Power Tracker"]

# GEM's own pages, named and linked exactly as GEM names them. Links, not measured facts, so kept as
# constants rather than derived from the data; verified live, not copied from the research pass.
THEME_PAGE = ("Renewables and Other Power", "https://globalenergymonitor.org/renewables-and-other-power")
GEM_WIKI = ("Global Solar Power Tracker Methodology", "https://www.gem.wiki/Global_Solar_Power_Tracker_Methodology")
GEM_SUMMARY_SHEET = ("Total Solar Capacity by Country/Area (one of GEM's several summary-table tabs)",
                      "https://docs.google.com/spreadsheets/d/1cxeu_WZ4GaKWET0RMvm6ERdd9RrJTEWt7IJzb0_66n8/")
SIBLING_TRACKERS = [
    ("Global Wind Power Tracker", "https://globalenergymonitor.org/projects/global-wind-power-tracker/"),
    ("Global Hydropower Tracker", "https://globalenergymonitor.org/projects/global-hydropower-tracker/"),
    ("Global Nuclear Power Tracker", "https://globalenergymonitor.org/projects/global-nuclear-power-tracker/"),
    ("Global Geothermal Power Tracker", "https://globalenergymonitor.org/projects/global-geothermal-power-tracker/"),
    ("Global Bioenergy Power Tracker", "https://globalenergymonitor.org/projects/global-bioenergy-power-tracker/"),
]


def more_from_gem(tpage: str, tracker_name: str) -> str:
    related = ", ".join(f"[{n}]({u})" for n, u in SIBLING_TRACKERS)
    return f"""## More from GEM

- [{tracker_name}]({tpage}) -- the source tracker page, which also carries GEM's interactive map
- [{THEME_PAGE[0]}]({THEME_PAGE[1]}) -- GEM's theme page grouping this tracker with its five siblings
- [{GEM_SUMMARY_SHEET[0]}]({GEM_SUMMARY_SHEET[1]})
- [{GEM_WIKI[0]}]({GEM_WIKI[1]}) on GEM.Wiki
- Related GEM trackers: {related}
- In this catalog: [wind](../wind/README.md), [hydropower](../hydropower/README.md),
  [nuclear](../nuclear/README.md), [geothermal](../geothermal/README.md), [bioenergy](../bioenergy/README.md),
  [power plants](../../energy-transition/power-plants/README.md) (these same solar assets merged with every
  other fuel GEM tracks), [energy ownership](../../finance-and-corporates/energy-ownership/README.md)
  (owners and parent companies), [coal mines](../../coal/coal-mines/README.md) (GEM's coal-mine-to-solar
  conversion tracking)
"""

RECIPES = [
    ("Operating capacity by country",
     "Sum nameplate capacity of operating phases by country.",
     """SELECT country_area, count(*) AS phases, round(sum(capacity_mw)) AS operating_mw
FROM read_parquet('{url}')
WHERE status = 'operating'
GROUP BY country_area
ORDER BY operating_mw DESC
LIMIT 10;"""),
    ("Phases by status and technology",
     "Cross-tabulate GEM's status and technology type.",
     """SELECT status, technology_type, count(*) AS phases
FROM read_parquet('{url}')
GROUP BY ALL
ORDER BY status, phases DESC;"""),
    ("Exclude TransitionZero and wiki-solar sourced rows",
     "Drop every row GEM flags as partly sourced from the two third-party datasets, "
     "using the derived boolean columns, before any commercial use.",
     """SELECT count(*) AS clean_rows, round(sum(capacity_mw)) AS clean_mw
FROM read_parquet('{url}')
WHERE NOT transitionzero_sourced AND NOT wikisolar_sourced;"""),
    ("Plants rather than phases",
     "One row is a phase. Roll up to the project location with gem_location_id.",
     """SELECT gem_location_id,
       any_value(project_name) AS project,
       any_value(country_area) AS country,
       count(*) AS phases,
       sum(capacity_mw) AS total_mw
FROM read_parquet('{url}')
WHERE status = 'operating'
GROUP BY gem_location_id
ORDER BY total_mw DESC
LIMIT 10;"""),
    ("Bounding-box filter with the bbox covering column (California)",
     "Filter on the bbox covering column so DuckDB can skip row groups, with no spatial extension needed.",
     """SELECT project_name, phase_name, status, capacity_mw
FROM read_parquet('{url}')
WHERE bbox.xmin > -124.5 AND bbox.xmax < -114
  AND bbox.ymin > 32.5 AND bbox.ymax < 42
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;"""),
    ("Phases with associated storage, by start year",
     "GEM's Associated Storage flag marks phases with existing or planned co-located storage.",
     """SELECT project_name, country_area, start_year, capacity_mw
FROM read_parquet('{url}')
WHERE associated_storage = 1
ORDER BY start_year DESC NULLS LAST
LIMIT 15;"""),
    ("Units within 100 km of a point (needs spatial)",
     "Great-circle distance query using the spatial extension.",
     """INSTALL spatial; LOAD spatial;
SELECT project_name, phase_name, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(-115.5, 35.0)) / 1000) AS km_from_point
FROM read_parquet('{url}')
WHERE bbox.xmin BETWEEN -118 AND -113 AND bbox.ymin BETWEEN 33 AND 37
  AND ST_Distance_Sphere(geometry, ST_Point(-115.5, 35.0)) < 100000
ORDER BY km_from_point
LIMIT 10;"""),
]


def write_docs(info: dict, tiles: dict, f: dict, dist: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    status_txt = fmt_counts(f["by_status"])
    desc = (
        f"{f['rows']:,} utility-scale (1 MW and above) solar phases from the [Global Solar Power "
        f"Tracker]({tpage}) of [Global Energy Monitor](https://globalenergymonitor.org/), {rel} release, "
        f"in {f['countries']} countries and areas, at {f['locations']:,} project locations. GEM's tracker "
        f"also publishes a separate, country-aggregated distributed-solar sheet alongside this facility-level "
        f"utility-scale sheet; only the utility-scale sheet is mirrored here. Each row is "
        f"one phase with GEM's status ({status_txt}), capacity in MW, capacity rating convention, "
        f"technology type, start year, owners and operators, at GEM's own coordinates. "
        f"License: CC BY 4.0 from GEM, with a caveat GEM states itself: rows with a TransitionZero ID "
        f"were partly sourced under CC BY-NC 4.0, and rows with a wiki-solar ID from a proprietary "
        f"dataset. They are flagged per row (`transitionzero_sourced`, `wikisolar_sourced`) so "
        f"commercial users can exclude them. "
        f"Read [AGENTS.md](AGENTS.md) before querying, especially the licensing and status notes."
    )
    write_collection(
        collection_id=ID,
        title=f"Utility-scale solar (phases): Global Solar Power Tracker, {rel}",
        description=desc, keywords=KEYWORDS, bbox=f["bbox"], release_date=T["release_date"],
        row_count=f["rows"], columns=info["columns"],
        data_path=PARQUET, data_title=f"Utility-scale solar phases, GeoParquet ({rel})",
        pmtiles_path=PMTILES, pmtiles_title=f"Utility-scale solar phases, PMTiles ({rel})",
        styles=[{k: s[k] for k in ("file", "title", "description", "default")} for s in STYLES],
        extra_links=[
            {"rel": "related", "href": THEME_PAGE[1], "type": "text/html", "title": THEME_PAGE[0]},
            {"rel": "related", "href": GEM_WIKI[1], "type": "text/html", "title": GEM_WIKI[0]},
        ],
    )
    patch_collection()
    log("wrote collection.json")
    write_agents(info, tiles, f, dist)
    write_readme_file(f, dist)


def patch_collection() -> None:
    path = CDIR / "collection.json"
    c = json.loads(path.read_text())
    ext = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"
    if ext not in c["stac_extensions"]:
        c["stac_extensions"].append(ext)
    a = c["assets"]
    a["data"]["description"] = ("GeoParquet 1.1, one point per utility-scale solar phase with every GEM column, "
                                "snake_case names, a bbox covering column, zstd compression, Hilbert order.")
    a["pmtiles"]["description"] = ("Vector tiles of the same points, layer 'solar', with only the attributes the "
                                   "styles and popups need; the GeoParquet holds all columns.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "World map of the default style: utility-scale solar phases coloured by development status."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(f: dict, dist: dict) -> None:
    rel = T["release"]
    tpage = T["tracker_page"]
    t1, t2, t3 = f["top_countries"]
    body = f"""
Where is utility-scale solar being built, operating, or abandoned? This collection holds every utility-scale
(1 MW and above) solar phase in Global Energy Monitor's {rel} release of the Global Solar Power Tracker:
{f['rows']:,} phases at {f['locations']:,} project locations in {f['countries']} countries and areas. Countries
with the most phases are {t1[0]} ({fmt(t1[1])}), {t2[0]} ({fmt(t2[1])}) and {t3[0]} ({fmt(t3[1])}). Status counts:
{fmt_counts(f['by_status'])}.

GEM's [Global Solar Power Tracker]({tpage}) covers two different things: facility-level data on utility-scale
solar power facilities (1 MW and above, the threshold already named above), which this collection mirrors, and
a separate, country-aggregated distributed-solar sheet for a smaller set of countries, which it does not (see
below). Use the [power plants](../../energy-transition/power-plants/README.md) collection instead of this one
when you want this same solar capacity sitting alongside every other fuel GEM tracks in one table; use this
collection when you want solar-only columns such as capacity rating convention or the TransitionZero/wiki-solar
licensing flags below. GEM's [coal mines](../../coal/coal-mines/README.md) collection also documents
GEM's coal-mine-to-solar conversion research, if that is the join you need.

**A row is one phase of a project**, not one plant. Phases of the same project share `gem_location_id`;
`gem_phase_id` is unique per row. Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's
Latitude and Longitude. Those two columns are not kept in the file.

**Only the utility-scale sheet is published here.** The tracker's other sheet, `Distributed_1_MW`, has
{dist['rows']} rows, one per country, with no coordinates and no GEM ID: {dist['countries']} countries and
areas reporting roughly {dist['total_mw']:,} MW of below-1-MW distributed solar in total. It cannot be mapped
or joined to this collection, so it is left out. See [AGENTS.md](AGENTS.md) for the full reasoning.

Caveats worth knowing before you map or sum anything:

- **GEM sources some rows from third parties under other licenses.** {fmt(f['tz'])} rows carry a
  TransitionZero ID (CC BY-NC 4.0) and {fmt(f['wk'])} carry a wiki-solar ID (proprietary); {fmt(f['both'])}
  carry both. They are **kept**, flagged by `transitionzero_sourced` and `wikisolar_sourced`
  ({fmt(f['clean'])} of {fmt(f['rows'])} rows are GEM's own research only). Read the license section below
  and AGENTS.md before any commercial use.
- **Capacity has two incompatible conventions.** `capacity_rating` is `MWac`, `MWp/dc` or `unknown`
  ({fmt_counts(f['by_rating'])}); `unknown` is GEM's own value, not a missing value, and marks rows where the
  convention is not stated. `capacity_mw` is comparable in magnitude across rows (median {f['cap_median']:.1f},
  max {f['cap_max']:,.0f} MW) but not in convention.
- **Locations carry a casing duplicate.** `location_accuracy` holds `exact` ({fmt(f['exact'])}),
  `approximate` ({fmt(f['approx_lower'])}) and a capitalised duplicate `Approximate` ({fmt(f['approx_cap_dup'])}),
  kept verbatim rather than merged.
- **Cancelled and shelved phases are included** (status counts above); filter on `status` before totalling
  capacity.
- `hydrogen` and `associated_storage` hold 1 where GEM flags a phase and are null otherwise.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

{more_from_gem(tpage, T['tracker_name'])}"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(info: dict, tiles: dict, f: dict, dist: dict) -> None:
    rel = T["release"]
    url = f"{coll_url(ID)}/{ID}.parquet"
    notices = gem_notices()
    recipe_md = "\n\n".join(
        f"### {i}. {t}\n\n{d}\n\n```sql\n{sql.format(url=url)}\n```" for i, (t, d, sql) in enumerate(RECIPES, 1)
    )
    text = f"""# AGENTS.md: Utility-scale solar (phases), GEM {rel}

Guidance for agents and scripts using the `{ID}` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[{T['tracker_name']}]({T['tracker_page']}).
Public files: `{url}` and `{coll_url(ID)}/{ID}.pmtiles`.

## What a row is

One row per **phase** of a utility-scale (1 MW and above) solar project: {fmt(f['rows'])} rows at
{fmt(f['locations'])} distinct `gem_location_id`. A project with several phases has several rows, often at
the same point. Count projects with `count(DISTINCT gem_location_id)`, and never sum `capacity_mw` across
rows and call it a project total without grouping (recipe 4).

## The other sheet: why Distributed_1_MW is not published

The source workbook has a second sheet, `Distributed_1_MW`: {dist['rows']} rows, one per country, holding
below-1-MW rooftop and distributed solar aggregated at the national level (new in the {rel} release, for
{dist['countries']} countries and areas). It has no `Latitude`/`Longitude`, no WKT, and no `GEM location ID`
or any other GEM ID column. There is no boundary layer in this catalog to map a country aggregate against,
and no key to join it to this collection's point rows. Publishing it as a second layer would mean a 31-row
table with no geometry and no join key, not a usable map layer, so it is left out. The country totals
(roughly {dist['total_mw']:,} MW combined) are visible directly in GEM's own workbook; this mirror only
republishes geometry-bearing, asset-level data.

## Join keys

- `gem_phase_id` (GEM `GEM phase ID`, e.g. `G100002116801`) is unique per row here.
- `gem_location_id` (GEM `GEM location ID`) identifies the whole project and repeats across its phases.
  It is the same ID GEM uses across its other trackers and the Global Energy Ownership Tracker's asset sheets.
  It joins this collection to [power plants](../../energy-transition/power-plants/README.md), which carries
  this same solar capacity merged with every other fuel GEM tracks, and to
  [energy ownership](../../finance-and-corporates/energy-ownership/README.md) for owner and parent-company
  detail beyond the free-text `owner` column here.
- `other_ids_location` and `other_ids_unit_phase` hold comma-separated external IDs from other datasets,
  including the `TZ:` and `WKSL:` prefixes the licensing flags below are derived from.

## Licensing: read this before any commercial use

{T['tracker_name']} is licensed CC BY 4.0 by Global Energy Monitor, quoted verbatim from this release's About
sheet:

{quote(notices['cc'])}

GEM also states, quoted verbatim, that some records are sourced in part from two third parties under their
own, more restrictive terms:

{quote(notices['tz'])}

{quote(notices['wk'])}

**Every row is kept.** No row is dropped or filtered for this reason. Instead, two derived boolean columns
flag which rows carry a third-party ID, mirroring the approach already used for the solar rows mixed into
`power-plants`:

- `transitionzero_sourced`: {fmt(f['tz'])} rows (Other IDs contain `TZ:`).
- `wikisolar_sourced`: {fmt(f['wk'])} rows (Other IDs contain `WKSL:`).
- `third_party_source` combines both into one field for map styling: {fmt_counts(f['by_source'])}.

{fmt(f['both'])} rows carry both IDs. {fmt(f['clean'])} of {fmt(f['rows'])} rows carry neither and are GEM's
own research only. Whether the CC BY-NC 4.0 terms or the wiki-solar terms restrict your use is for you to
assess; this mirror only flags the rows, quotes GEM's notices verbatim, and changes no license terms.

```sql
SELECT count(*) AS clean_rows
FROM read_parquet('{url}')
WHERE NOT transitionzero_sourced AND NOT wikisolar_sourced;
```

## Quirks that give silently wrong answers

- **Two incompatible capacity conventions.** `capacity_rating` is `MWac`, `MWp/dc` or `unknown`
  ({fmt_counts(f['by_rating'])}); `unknown` is GEM's own value meaning the convention was not stated, not a
  missing row. `capacity_mw` (median {f['cap_median']:.1f}, max {f['cap_max']:,.0f} MW) is comparable in
  magnitude but mixes both conventions; do not treat MWac and MWp/dc figures as the same unit.
- **Status vocabulary** (GEM's definitions are in the `status` column description): {fmt_counts(f['by_status'])}.
  GEM infers `shelved - inferred 2 y` after 2 years and `cancelled - inferred 4 y` after 4 years without
  updates. Cancelled, shelved and retired phases are in the file, so filter on `status` before totalling
  capacity. Reference sum this release: operating capacity {fmt(f['cap_mw_operating'])} MW.
- **Location accuracy has a casing duplicate.** `location_accuracy` values in this release:
  `{'`, `'.join(f['accuracy_values'])}`. `Approximate` ({fmt(f['approx_cap_dup'])} rows) and `approximate`
  ({fmt(f['approx_lower'])} rows) carry the same meaning but are kept as separate values, since this mirror
  changes no values; group them yourself if you need one approximate class.
- **Flags are 1 or null.** `hydrogen` and `associated_storage` hold integer 1 where GEM flags the phase and
  null otherwise; null is "not flagged", not "no". {fmt(f['hydrogen'])} rows flag hydrogen, {fmt(f['storage'])}
  flag associated storage.
- **Start year is often missing.** {fmt(f['no_start'])} of {fmt(f['rows'])} rows have no `start_year`
  (range {int(f['start_min'])}-{int(f['start_max'])} where present); GEM does not give a start year for
  cancelled or shelved phases. `start_era` buckets it for styling and mixes realised and planned starts.
- **Owner/operator are free text**, not GEM entity IDs; {fmt(f['with_owner'])} rows have an `owner` value.
  There is no `owner GEM entity ID` column on this sheet (unlike several other trackers), so joining to the
  Global Energy Ownership Tracker by owner name only is name-matching, not an ID join.

## Columns

All {len(info['columns'])} columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`transitionzero_sourced`, `wikisolar_sourced`, `third_party_source`, `start_era`, `geometry` and `bbox`.

## Tested DuckDB queries
{recipe_md}

## Map styles

See `catalog/{ID}/styles/`: one MapLibre style per question (status, capacity, technology type, capacity
rating convention, start year and third-party source). Each points at `pmtiles://../{ID}.pmtiles`.
Tiles carry only these attributes: {', '.join(TILE_PROPS)}.

## How this was built

`tools/collections/build_{ID}.py` reads the `Utility-Scale_1_MW` sheet of `{T['file']}` (converted to raw
Parquet by `tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, derives the licensing
flags from `Other IDs (location)`/`Other IDs (unit/phase)`, builds point geometry, sorts by Hilbert curve with
`gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
{tiles['command']}
```

Tiles span z{tiles['zmin']} to z{tiles['zmax']}, with `--drop-rate {DROP_RATE}` and
`--sort-key capacity_mw --sort-direction desc` so the largest phases survive thinning at low zooms, following
the same settings as `power-plants`, the other 100,000-plus-row point collection in this catalog.
Rows dropped for missing or invalid coordinates: {info['rows_dropped']}.
Release mirrored: {rel} (GEM file created {T['release_date']}). License CC BY 4.0, attribution "Global Energy
Monitor", with the TransitionZero and wiki-solar caveats above.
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
    dist = distributed_profile()
    tiles = build_tiles()
    write_styles()
    f = facts()
    write_docs(info, tiles, f, dist)       # first pass registers everything but a missing thumbnail
    thumbnail()
    write_docs(info, tiles, f, dist)       # second pass registers the thumbnail asset
    shutil.rmtree(TMP, ignore_errors=True)
    log(f"done. rows={f['rows']} parquet={PARQUET.stat().st_size} pmtiles={PMTILES.stat().st_size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
