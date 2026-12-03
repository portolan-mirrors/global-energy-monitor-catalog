#!/usr/bin/env python3
"""Build the `wind` collection end to end.

    python tools/collections/build_wind.py

Reads staging/raw/<workbook>/Data.parquet (+ About.parquet for GEM's own
variable definitions), and writes:

  staging/publish/wind/wind.parquet   GeoParquet 1.1
  staging/publish/wind/wind.pmtiles   tylertoo tiles
  catalog/wind/{collection.json,README.md,AGENTS.md,thumbnail.png}
  catalog/wind/styles/*.json

Nothing quoted in the docs is hard-coded: counts, dates and distributions are
computed here, release and file names come from tools/sources.json.

Layer decision: only the Data sheet (>=10 MW) is published. The tracker's
other sheet, Below_Threshold, holds projects below the capacity cut-off with
the same schema and its own coordinates; it is a separate, below-threshold
population GEM reports only "when readily available" (not a global census),
so mixing it into this collection would silently change what the collection
counts. See AGENTS.md for the full note.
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
from gemcommon import raw_dir, snake, tracker, write_collection, write_readme  # noqa: E402

ID = "wind"
T = tracker(ID)
BIN = Path(sys.executable).parent
RAW_DIR = raw_dir(ID)
RAW_SHEET = RAW_DIR / "Data.parquet"
RAW_BELOW = RAW_DIR / "Below_Threshold.parquet"
RAW_ABOUT = RAW_DIR / "About.parquet"
OUT = publish_dir(ID)
PARQUET = OUT / f"{ID}.parquet"
PMTILES = OUT / f"{ID}.pmtiles"
CDIR = catalog_dir(ID)
TMP = ROOT / "staging" / "tmp" / ID
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"
YEAR_COLS = ("Start year", "Retired year")
FLAGS = ("Hydrogen", "Associated Storage")

# Column Name spellings on the About sheet that do not match the Data sheet's
# header exactly (case or wording). Looked up before the generic fallback.
ALIAS = {
    "GEM location ID": "GEM Location ID",
    "GEM phase ID": "GEM Phase ID",
    "Local area (taluk, county)": "Local Area",
    "Major area (prefecture, district)": "Major Area",
}

# What the mirror adds to GEM's own definition of a column. Never a new meaning.
ADDENDA = {
    "Installation Type": "Hard mount vs floating depends on the depth of the water, per GEM's own note on this column.",
    "Hydrogen": "Stored as integer 1 where GEM flags the phase; null means not flagged (GEM's column is blank), not that GEM confirmed no hydrogen production.",
    "Associated Storage": "Stored as integer 1 where GEM flags the phase; null means not flagged, not that GEM confirmed no storage.",
    "GEM location ID": "Join key to the Global Energy Ownership Tracker's asset-level sheets and to other GEM trackers that share a location.",
    "GEM phase ID": "Unique per row of this collection.",
    "Start year": "A single row in this release holds an apparent typo (a four-digit year far in the future); kept verbatim, since this mirror changes no values. See AGENTS.md.",
}
YEAR_NOTE = "Stored as integer (a year); GEM stores whole-number years."

DERIVED = [
    ("start_era", "string",
     "Derived. start_year grouped into: before 1990, 1990-1999, 2000-2009, 2010-2019, 2020-2026, "
     "2027 or later, and 'no start year' where start_year is null. Mixes realised and planned "
     'starts; check status. Source column: "Start year".'),
    ("flag_group", "string",
     "Derived, for map styling only: 'hydrogen' or 'storage' when exactly one of hydrogen/"
     "associated_storage is set, 'both' when both are, 'none' when neither is. Carries the same "
     'meaning as those two columns, just as one field. Source columns: "hydrogen", '
     '"associated_storage".'),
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
    return {**out, **{k.lower(): v for k, v in out.items()}}


def gem_status_notes() -> dict[str, str]:
    """Status value -> GEM's full-name/notes definition, from the About sheet's Definitions block."""
    rows = duckdb.connect().sql(f"select * from '{RAW_ABOUT}'").fetchall()
    start = next(i for i, r in enumerate(rows) if r[0] == "Column" and r[1] == "Full Name")
    out = {}
    for r in rows[start + 1:]:
        if r[0] != "Status":
            break
        out[r[1].strip()] = (r[2] or "").strip()
    return out


def gem_notices() -> str:
    """The CC BY 4.0 copyright line, quoted verbatim from the wind About sheet."""
    rows = [r[0] for r in duckdb.connect().sql(f"select * from '{RAW_ABOUT}'").fetchall() if r[0]]
    return next(t for t in rows if t.startswith("Copyright") and "Attribution 4.0" in t).strip()


def build_parquet() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")
    src = RAW_SHEET.as_posix()
    raw_cols = con.execute(f"DESCRIBE SELECT * FROM '{src}'").fetchall()
    dic = gem_dictionary()
    status_notes = gem_status_notes()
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
        key = ALIAS.get(header, header)
        units, definition = dic.get(key, dic.get(key.lower(), ("", "")))
        if header == "Status":
            definition = " ".join(f"{v}: {n}." for v, n in status_notes.items())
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

    # Derived style helpers (see DERIVED for descriptions).
    sy = 'try_cast("Start year" AS INTEGER)'
    hyd = "CASE WHEN \"Hydrogen\" = 'True' THEN 1 ELSE NULL END"
    sto = "CASE WHEN \"Associated Storage\" = 'True' THEN 1 ELSE NULL END"
    derived_sql = {
        "start_era": (
            f"CASE WHEN {sy} IS NULL THEN 'no start year' WHEN {sy} < 1990 THEN 'before 1990' "
            f"WHEN {sy} < 2000 THEN '1990-1999' WHEN {sy} < 2010 THEN '2000-2009' "
            f"WHEN {sy} < 2020 THEN '2010-2019' WHEN {sy} < 2027 THEN '2020-2026' ELSE '2027 or later' END"
        ),
        "flag_group": (
            f"CASE WHEN {hyd} = 1 AND {sto} = 1 THEN 'both' WHEN {hyd} = 1 THEN 'hydrogen' "
            f"WHEN {sto} = 1 THEN 'storage' ELSE 'none' END"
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


def below_threshold_profile() -> dict:
    """Facts about the excluded Below_Threshold sheet, quoted in the docs."""
    df = pd.read_parquet(RAW_BELOW)
    has_coords = "Latitude" in df.columns and "Longitude" in df.columns
    return {
        "rows": len(df),
        "countries": int(df["Country/Area"].nunique()) if "Country/Area" in df.columns else 0,
        "has_coords": has_coords,
        "has_id": any("GEM" in c for c in df.columns),
    }


# ---------------------------------------------------------------------------
# Part 2: PMTiles
# ---------------------------------------------------------------------------
TILE_PROPS = [
    "project_name", "phase_name", "country_area", "status", "capacity_mw", "installation_type",
    "start_year", "start_era", "location_accuracy", "flag_group", "gem_location_id", "gem_phase_id",
]
MAX_ZOOM = 10
DROP_RATE = "1.3"  # matches solar, the other 10k+-row point collection


def tile_command() -> list[str]:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN / "tylertoo"), "tiles", str(PARQUET), str(PMTILES),
        "--layer-name", ID, "--max-zoom", str(MAX_ZOOM), "--drop-rate", DROP_RATE,
        "--sort-key", "capacity_mw", "--sort-direction", "desc",
        "--feature-order", "capacity_mw:desc",
        "--name", "GEM wind power (phases)",
        "--description", f"{T['tracker_name']}, {T['release']} release, one point per wind project phase",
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
STROKE = "#0a2a1f"
CAP = ["coalesce", ["get", "capacity_mw"], 2]

# Teal-to-deep-green sequential anchors assigned to this collection; not reused elsewhere.
RAMP = ["#e8fcf1", "#9ae6b8", "#4fc78a", "#1f9e6e", "#0b6b4f", "#063d2d"]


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


def context_layer(flt):
    """Small faint grey dots for the phases outside the highlighted subset."""
    return circle("context", "#b8c4bd", radius=["interpolate", ["linear"], ["zoom"], 1, 1.2, 5, 2.5, 9, 4],
                  opacity=0.5, stroke_w=0, stroke_op=0, flt=flt)


def match(field, pairs, fallback="#e6ece8"):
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
    "operating": "#0b6b4f", "construction": "#e8742c", "pre-construction": "#3d8bfd",
    "announced": "#8e5ac4", "shelved": "#8a97a3", "shelved - inferred 2 y": "#b9c2ca",
    "cancelled": "#d1453b", "cancelled - inferred 4 y": "#e8958c", "retired": "#44494f",
    "mothballed": "#a9794f",
}
INSTALL_ORDER = ["Onshore", "Offshore hard mount", "Offshore mount unknown", "Offshore floating", "Unknown"]
INSTALL_COLORS = {
    "Onshore": "#0b6b4f", "Offshore hard mount": "#1f9e6e", "Offshore mount unknown": "#4fc78a",
    "Offshore floating": "#063d2d", "Unknown": "#9fa3a8",
}
ERA_COLORS = [("before 1990", "#042f2e"), ("1990-1999", "#0f766e"), ("2000-2009", "#14b8a6"),
              ("2010-2019", "#5eead4"), ("2020-2026", "#a7f3d0"), ("2027 or later", "#d9f99d"),
              ("no start year", "#cbd5e1")]
ACCURACY_COLORS = {"exact": "#0b6b4f", "approximate": "#9ae6b8"}
FLAG_COLORS = {"hydrogen": "#d1453b", "storage": "#3d8bfd", "both": "#8e5ac4"}

STYLES = [
    {"file": "status.json", "default": True,
     "title": "Development status",
     "description": "Colour is GEM's status for each wind phase: operating, construction, pre-construction, announced, shelved, cancelled, retired or mothballed; faded colours mark the inferred shelved and cancelled classes. Size follows capacity in MW."},
    {"file": "installation.json", "default": False,
     "title": "Onshore, offshore or floating",
     "description": "GEM's Installation Type for each phase: deep green onshore, teal offshore hard mount, pale teal offshore mount unknown, darkest teal offshore floating, and grey where GEM does not know."},
    {"file": "capacity.json", "default": False,
     "title": "Capacity (MW)",
     "description": "Darker, larger teal-to-deep-green dots are bigger phases on GEM's Capacity (MW) scale; band edges are this release's 25th, 50th, 75th, 90th and 99th percentiles."},
    {"file": "start-era.json", "default": False,
     "title": "Commissioning era",
     "description": "Dark-to-light teal colour runs from phases that started before 1990 to those planned for 2027 or later; grey dots have no start year (cancelled or shelved phases rarely carry one)."},
    {"file": "location-accuracy.json", "default": False,
     "title": "Location accuracy",
     "description": "Deep green dots have an exact, source-given location; light green dots are approximate, placed from the nearest city or similar information."},
    {"file": "hydrogen-storage.json", "default": False,
     "title": "Hydrogen or storage flagged phases",
     "description": "Red phases are dedicated to green hydrogen production, blue phases have associated storage, and purple phases have both; faint grey phases have neither flagged."},
]


def write_styles(bands: list[float]) -> None:
    sd = CDIR / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    out = {}
    out["status.json"] = style("Wind phases by development status", [circle(
        "phases", match("status", [(s, STATUS_COLORS[s]) for s in STATUS_ORDER]),
        opacity=0.85, sort=rank_sort(STATUS_ORDER))])
    out["installation.json"] = style("Wind phases by installation type", [circle(
        "phases", match("installation_type", [(v, INSTALL_COLORS[v]) for v in INSTALL_ORDER]), opacity=0.85)])
    has_cap = ["has", "capacity_mw"]
    cap_expr = ["step", ["get", "capacity_mw"], RAMP[0]]
    for edge, col in zip(bands, RAMP[1:]):
        cap_expr += [edge, col]
    out["capacity.json"] = style("Wind phases by capacity (MW)", [
        circle("no-capacity", "#bdc6c0", radius=["interpolate", ["linear"], ["zoom"], 1, 1.0, 5, 2.0, 10, 3.5],
               opacity=0.6, stroke_w=0.3, stroke_op=0.5, flt=["!", has_cap]),
        circle("phases", cap_expr, opacity=0.88, flt=has_cap)])
    out["start-era.json"] = style("Wind phases by commissioning era", [circle(
        "phases", match("start_era", ERA_COLORS), opacity=0.85)])
    out["location-accuracy.json"] = style("Wind phases by location accuracy", [circle(
        "phases", match("location_accuracy", list(ACCURACY_COLORS.items())), opacity=0.8)])
    flagged = list(FLAG_COLORS)
    out["hydrogen-storage.json"] = style("Wind phases flagged for hydrogen or storage", [
        circle("flagged", match("flag_group", list(FLAG_COLORS.items())), opacity=0.92,
               flt=["match", ["get", "flag_group"], flagged, True, False]),
        context_layer(flt=["match", ["get", "flag_group"], flagged, False, True]),
    ])
    for fname, s in out.items():
        (sd / fname).write_text(json.dumps(s, indent=2) + "\n")
    log(f"wrote {len(out)} styles")


# ---------------------------------------------------------------------------
# Part 4: facts computed from the built data
# ---------------------------------------------------------------------------
def q(con, sql):
    return con.execute(sql).fetchall()


def capacity_bands(con, p: str) -> list[float]:
    """Round the 25/50/75/90/99th percentiles of capacity_mw to human-friendly edges."""
    raw = q(con, f"SELECT approx_quantile(capacity_mw, [0.25, 0.5, 0.75, 0.9, 0.99]) FROM '{p}'")[0][0]
    out, prev = [], 0
    for v in raw:
        step = 5 if v < 50 else 10 if v < 100 else 50 if v < 500 else 100 if v < 1000 else 500
        edge = max(round(v / step) * step, prev + step)
        out.append(edge)
        prev = edge
    return out


def facts() -> dict:
    con = duckdb.connect()
    p = PARQUET.as_posix()
    f: dict = {}
    f["rows"] = q(con, f"SELECT count(*) FROM '{p}'")[0][0]
    f["locations"] = q(con, f"SELECT count(DISTINCT gem_location_id) FROM '{p}'")[0][0]
    f["countries"] = q(con, f"SELECT count(DISTINCT country_area) FROM '{p}'")[0][0]
    f["by_status"] = dict(q(con, f"SELECT status, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_install"] = dict(q(con, f"SELECT installation_type, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["bbox"] = list(q(con, f"SELECT min(bbox.xmin),min(bbox.ymin),max(bbox.xmax),max(bbox.ymax) FROM '{p}'")[0])
    f["cap_median"], f["cap_max"] = q(con, f"SELECT median(capacity_mw), max(capacity_mw) FROM '{p}'")[0]
    f["cap_mw_operating"] = q(con, f"SELECT round(sum(capacity_mw)) FROM '{p}' WHERE status='operating'")[0][0]
    f["onshore_mw"] = q(con, f"SELECT round(sum(capacity_mw)) FROM '{p}' WHERE status='operating' AND installation_type='Onshore'")[0][0]
    f["offshore_mw"] = q(con, f"SELECT round(sum(capacity_mw)) FROM '{p}' WHERE status='operating' AND installation_type LIKE 'Offshore%'")[0][0]
    f["accuracy_values"] = [r[0] for r in q(con, f"SELECT DISTINCT location_accuracy FROM '{p}' WHERE location_accuracy IS NOT NULL ORDER BY 1")]
    f["approx"] = q(con, f"SELECT count(*) FROM '{p}' WHERE location_accuracy = 'approximate'")[0][0]
    f["exact"] = q(con, f"SELECT count(*) FROM '{p}' WHERE location_accuracy = 'exact'")[0][0]
    f["no_start"] = q(con, f"SELECT count(*) FROM '{p}' WHERE start_year IS NULL")[0][0]
    f["start_min"], f["start_max"] = q(con, f"SELECT min(start_year), max(start_year) FROM '{p}' WHERE start_year < 2100")[0]
    f["typo_years"] = q(con, f"SELECT count(*) FROM '{p}' WHERE start_year >= 2100")[0][0]
    f["hydrogen"] = q(con, f"SELECT count(*) FROM '{p}' WHERE hydrogen = 1")[0][0]
    f["storage"] = q(con, f"SELECT count(*) FROM '{p}' WHERE associated_storage = 1")[0][0]
    f["by_flag_group"] = dict(q(con, f"SELECT flag_group, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["top_countries"] = q(con, f"SELECT country_area, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3")
    f["with_owner"] = q(con, f"SELECT count(*) FROM '{p}' WHERE owner IS NOT NULL")[0][0]
    f["multi_phase_locations"] = q(con, f"SELECT count(*) FROM (SELECT gem_location_id FROM '{p}' GROUP BY 1 HAVING count(*)>1)")[0][0]
    f["bands"] = capacity_bands(con, p)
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
KEYWORDS = ["wind", "wind power", "onshore wind", "offshore wind", "wind farm", "floating wind",
            "renewable energy", "energy infrastructure", "Global Energy Monitor",
            "Global Wind Power Tracker", "GWPT"]

# GEM's own pages, named and linked exactly as GEM names them. Links, not measured facts, so kept as
# constants rather than derived from the data; verified live, not copied from the research pass.
THEME_PAGE = ("Renewables and Other Power", "https://globalenergymonitor.org/renewables-and-other-power")
GEM_WIKI = ("GEM.Wiki", "https://www.gem.wiki")
GEM_SUMMARY_SHEET = ("Wind Farm Capacity by Country/Area (one of GEM's several summary-table tabs)",
                      "https://docs.google.com/spreadsheets/d/1q89UKfHE21hFEySRKS7PuO2JTN7rGu0zfXvDJU2smHg/")
SIBLING_TRACKERS = [
    ("Global Solar Power Tracker", "https://globalenergymonitor.org/projects/global-solar-power-tracker/"),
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
- [{GEM_WIKI[0]}]({GEM_WIKI[1]})
- Related GEM trackers: {related}
- In this catalog: [solar](../solar/README.md), [hydropower](../hydropower/README.md),
  [nuclear](../nuclear/README.md), [geothermal](../geothermal/README.md), [bioenergy](../bioenergy/README.md),
  [power plants](../../energy-transition/power-plants/README.md) (these same wind assets merged with every
  other fuel GEM tracks), [energy ownership](../../finance-and-corporates/energy-ownership/README.md)
  (owners and parent companies)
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
    ("Onshore vs offshore operating capacity",
     "Compare installed onshore capacity with every offshore installation type combined.",
     """SELECT CASE WHEN installation_type = 'Onshore' THEN 'onshore' ELSE 'offshore' END AS kind,
       count(*) AS phases, round(sum(capacity_mw)) AS operating_mw
FROM read_parquet('{url}')
WHERE status = 'operating'
GROUP BY 1
ORDER BY operating_mw DESC;"""),
    ("Phases by status and installation type",
     "Cross-tabulate GEM's status and installation type.",
     """SELECT status, installation_type, count(*) AS phases
FROM read_parquet('{url}')
GROUP BY ALL
ORDER BY status, phases DESC;"""),
    ("Projects rather than phases",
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
    ("Bounding-box filter with the bbox covering column (southern North Sea offshore wind)",
     "Filter on the bbox covering column so DuckDB can skip row groups, with no spatial extension needed.",
     """SELECT project_name, phase_name, status, capacity_mw
FROM read_parquet('{url}')
WHERE bbox.xmin > -2 AND bbox.xmax < 5
  AND bbox.ymin > 51 AND bbox.ymax < 56
  AND installation_type LIKE 'Offshore%'
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;"""),
    ("Phases flagged for hydrogen or storage, by start year",
     "GEM's Hydrogen and Associated Storage flags mark phases built for green hydrogen or co-located storage.",
     """SELECT project_name, country_area, start_year, capacity_mw, flag_group
FROM read_parquet('{url}')
WHERE flag_group != 'none'
ORDER BY start_year DESC NULLS LAST
LIMIT 15;"""),
    ("Phases within 100 km of a point (needs spatial)",
     "Great-circle distance query using the spatial extension, over the Texas Panhandle wind corridor.",
     """INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT project_name, phase_name, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(-101.8, 35.2)) / 1000) AS km_from_point
FROM read_parquet('{url}')
WHERE bbox.xmin BETWEEN -103 AND -100 AND bbox.ymin BETWEEN 33 AND 37
  AND ST_Distance_Sphere(geometry, ST_Point(-101.8, 35.2)) < 100000
ORDER BY km_from_point
LIMIT 10;"""),
]


def write_docs(info: dict, tiles: dict, f: dict, below: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    status_txt = fmt_counts(f["by_status"])
    desc = (
        f"{f['rows']:,} wind power phases (10 MW and above) from the [Global Wind Power Tracker]({tpage}) "
        f"of [Global Energy Monitor](https://globalenergymonitor.org/), {rel} release, in {f['countries']} "
        f"countries and areas, at {f['locations']:,} project locations. GEM's tracker covers both onshore and "
        f"offshore (including floating) wind at or above this 10 MW cut-off worldwide. Each row is one phase with GEM's "
        f"status ({status_txt}), capacity in MW, installation type (onshore, offshore hard mount, offshore "
        f"floating, offshore mount unknown or unknown), start year, owner and operator, at GEM's own "
        f"coordinates. License: CC BY 4.0, Global Energy Monitor. "
        f"Read [AGENTS.md](AGENTS.md) before querying, especially the status and installation-type notes."
    )
    write_collection(
        collection_id=ID,
        title=f"Wind power (phases): Global Wind Power Tracker, {rel}",
        description=desc, keywords=KEYWORDS, bbox=f["bbox"], release_date=T["release_date"],
        row_count=f["rows"], columns=info["columns"],
        data_path=PARQUET, data_title=f"Wind power phases, GeoParquet ({rel})",
        pmtiles_path=PMTILES, pmtiles_title=f"Wind power phases, PMTiles ({rel})",
        styles=[{k: s[k] for k in ("file", "title", "description", "default")} for s in STYLES],
        extra_links=[
            {"rel": "related", "href": THEME_PAGE[1], "type": "text/html", "title": THEME_PAGE[0]},
            {"rel": "related", "href": GEM_WIKI[1], "type": "text/html", "title": GEM_WIKI[0]},
        ],
    )
    patch_collection()
    log("wrote collection.json")
    write_agents(info, tiles, f, below)
    write_readme_file(f, below)


def patch_collection() -> None:
    path = CDIR / "collection.json"
    c = json.loads(path.read_text())
    ext = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"
    if ext not in c["stac_extensions"]:
        c["stac_extensions"].append(ext)
    a = c["assets"]
    a["data"]["description"] = ("GeoParquet 1.1, one point per wind power phase with every GEM column, "
                                "snake_case names, a bbox covering column, zstd compression, Hilbert order.")
    a["pmtiles"]["description"] = ("Vector tiles of the same points, layer 'wind', with only the attributes the "
                                   "styles and popups need; the GeoParquet holds all columns.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "World map of the default style: wind power phases coloured by development status."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(f: dict, below: dict) -> None:
    rel = T["release"]
    tpage = T["tracker_page"]
    t1, t2, t3 = f["top_countries"]
    body = f"""
Where is wind power being built, operating, or abandoned? This collection holds every wind power phase
at or above GEM's 10 MW global cut-off in Global Energy Monitor's {rel} release of the Global Wind Power
Tracker: {f['rows']:,} phases at {f['locations']:,} project locations in {f['countries']} countries and areas.
Countries with the most phases are {t1[0]} ({fmt(t1[1])}), {t2[0]} ({fmt(t2[1])}) and {t3[0]} ({fmt(t3[1])}).
Status counts: {fmt_counts(f['by_status'])}.

GEM's [Global Wind Power Tracker]({tpage}) covers both onshore and utility-scale offshore wind (including
floating installations) worldwide, at or above the 10 MW cut-off already named above. GEM's release also
carries a separate, below-threshold sheet for some countries, described further down; it is not published
here. Use the [power plants](../../energy-transition/power-plants/README.md) collection instead of this one
when you want this same wind capacity sitting alongside every other fuel GEM tracks in one table; use this
collection when you want wind-only columns such as installation type (onshore, offshore hard mount, offshore
floating).

**A row is one phase of a project**, not one wind farm. Phases of the same project share `gem_location_id`;
`gem_phase_id` is unique per row, and {fmt(f['multi_phase_locations'])} locations have more than one phase.
Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's Latitude and Longitude. Those two
columns are not kept in the file.

**Only the Data sheet is published here.** The tracker's other sheet, `Below_Threshold`, holds
{below['rows']:,} rows of sub-10-MW projects (below 1 MW excluded even there), reported only for some
countries "when readily available", not as a global census. Mixing it in would silently change what this
collection counts, so it is left out. See [AGENTS.md](AGENTS.md) for the full reasoning.

Caveats worth knowing before you map or sum anything:

- **Onshore vs offshore.** `installation_type` is GEM's own field: {fmt_counts(f['by_install'])}. Hard mount
  vs floating offshore depends on water depth, per GEM's own note. Operating capacity: onshore
  {fmt(f['onshore_mw'])} MW, offshore {fmt(f['offshore_mw'])} MW.
- **Cancelled and shelved phases are included** (status counts above); filter on `status` before totalling
  capacity. Reference sum this release: operating capacity {fmt(f['cap_mw_operating'])} MW.
- **Locations are partly approximate.** {fmt(f['approx'])} of {fmt(f['rows'])} rows are `approximate`
  (nearest city or similar), {fmt(f['exact'])} are `exact`.
- `hydrogen` and `associated_storage` hold 1 where GEM flags a phase and are null otherwise;
  {fmt(f['hydrogen'])} phases flag hydrogen, {fmt(f['storage'])} flag associated storage.
- **One row holds an apparent typo in `start_year`** (a value far beyond any plausible commissioning date).
  It is kept verbatim; see AGENTS.md.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

{more_from_gem(tpage, T['tracker_name'])}"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(info: dict, tiles: dict, f: dict, below: dict) -> None:
    rel = T["release"]
    url = f"{coll_url(ID)}/{ID}.parquet"
    cc = gem_notices()
    recipe_md = "\n\n".join(
        f"### {i}. {t}\n\n{d}\n\n```sql\n{sql.format(url=url)}\n```" for i, (t, d, sql) in enumerate(RECIPES, 1)
    )
    text = f"""# AGENTS.md: Wind power (phases), GEM {rel}

Guidance for agents and scripts using the `{ID}` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[{T['tracker_name']}]({T['tracker_page']}).
Public files: `{url}` and `{coll_url(ID)}/{ID}.pmtiles`.

## What a row is

One row per **phase** of a wind power project at or above GEM's 10 MW global cut-off: {fmt(f['rows'])} rows at
{fmt(f['locations'])} distinct `gem_location_id`. A project with several phases has several rows, often at
the same point ({fmt(f['multi_phase_locations'])} locations have more than one phase). Count projects with
`count(DISTINCT gem_location_id)`, and never sum `capacity_mw` across rows and call it a project total
without grouping (recipe 4).

## The other sheet: why Below_Threshold is not published

The source workbook has a second sheet, `Below_Threshold`: {below['rows']:,} rows, below GEM's 10 MW global
cut-off for the main `Data` sheet (projects smaller than 1 MW excluded even there). GEM's release notes say
this data is "provided for some countries when the data were readily available", so it is not a global
census of sub-threshold projects the way `Data` is a census above the cut-off. It shares `Data`'s schema and
has its own coordinates, but mixing a partial, country-dependent sample into a collection that otherwise
represents every known project at or above the cut-off would silently change what counts and sums over this
collection mean. It is left out; the original workbook holds it if you need it.

## License

{T['tracker_name']} is licensed CC BY 4.0 by Global Energy Monitor, quoted verbatim from this release's About
sheet:

{quote(cc)}

No restricted tab or third-party carve-out applies to this tracker (unlike `solar`, which flags some rows
sourced from TransitionZero or wiki-solar). Cite as: *{T.get('citation', '')}*

## Join keys

- `gem_phase_id` (GEM `GEM phase ID`, e.g. `G100002116801`) is unique per row here.
- `gem_location_id` (GEM `GEM location ID`) identifies the whole project and repeats across its phases.
  It is the same ID GEM uses across its other trackers and the Global Energy Ownership Tracker's asset sheets.
  It joins this collection to [power plants](../../energy-transition/power-plants/README.md), which carries
  this same wind capacity merged with every other fuel GEM tracks, and to
  [energy ownership](../../finance-and-corporates/energy-ownership/README.md) for owner and parent-company
  detail beyond the free-text `owner` column here.
- `other_ids_location` and `other_ids_unit_phase` hold identifiers from external datasets; GEM does not define
  a fixed format for them in this tracker.

## Quirks that give silently wrong answers

- **Status vocabulary** (lower case): {fmt_counts(f['by_status'])}. GEM infers `shelved - inferred 2 y` after
  2 years and `cancelled - inferred 4 y` after 4 years without updates. Cancelled, shelved and retired phases
  are in the file, so filter on `status` before totalling capacity.
- **Installation type mixes onshore and three offshore varieties.** `installation_type` values this release:
  {fmt_counts(f['by_install'])}. Whether an offshore turbine is "hard mount" or "floating" depends on water
  depth, per GEM's own note on this column; "mount unknown" means GEM has not determined which.
- **Location accuracy.** `location_accuracy` values: `{'`, `'.join(f['accuracy_values'])}`
  ({fmt(f['exact'])} exact, {fmt(f['approx'])} approximate).
- **Flags are 1 or null.** `hydrogen` and `associated_storage` hold integer 1 where GEM flags the phase and
  null otherwise; null is "not flagged", not "no". {fmt(f['hydrogen'])} rows flag hydrogen,
  {fmt(f['storage'])} flag associated storage. `flag_group` combines both for styling:
  {fmt_counts(f['by_flag_group'])}.
- **Start year is often missing.** {fmt(f['no_start'])} of {fmt(f['rows'])} rows have no `start_year`
  (range {int(f['start_min'])}-{int(f['start_max'])} among plausible values); GEM does not give a start year
  for cancelled or shelved phases. {fmt(f['typo_years'])} row(s) hold an apparent typo far beyond any
  plausible year; kept verbatim since this mirror changes no values. `start_era` buckets `start_year` for
  styling (the typo row falls into "2027 or later") and mixes realised and planned starts.
- **Owner/operator are free text**, not GEM entity IDs; {fmt(f['with_owner'])} rows have an `owner` value.
  There is no `owner GEM entity ID` column on this sheet (unlike several other trackers), so joining to the
  Global Energy Ownership Tracker by owner name only is name-matching, not an ID join.

## Columns

All {len(info['columns'])} columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`start_era`, `flag_group`, `geometry` and `bbox`.

## Tested DuckDB queries
{recipe_md}

## Map styles

See `catalog/{ID}/styles/`: one MapLibre style per question (status, installation type, capacity,
commissioning era, location accuracy and hydrogen/storage flags). Each points at
`pmtiles://../{ID}.pmtiles`. Tiles carry only these attributes: {', '.join(TILE_PROPS)}. Capacity band
edges this release ({', '.join(str(int(b)) for b in f['bands'])} MW) are this release's 25th, 50th, 75th,
90th and 99th percentiles, rounded to human-friendly numbers.

## How this was built

`tools/collections/build_{ID}.py` reads the `Data` sheet of `{T['file']}` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, derives commissioning era and
the flag-group styling helper, builds point geometry, sorts by Hilbert curve with
`gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
{tiles['command']}
```

Tiles span z{tiles['zmin']} to z{tiles['zmax']}, with `--drop-rate {DROP_RATE}` and
`--sort-key capacity_mw --sort-direction desc` so the largest phases survive thinning at low zooms, following
`solar`'s settings, the other 10,000-plus-row point collection in this catalog.
Rows dropped for missing or invalid coordinates: {info['rows_dropped']}.
Release mirrored: {rel} (GEM file created {T['release_date']}). License CC BY 4.0, attribution
"Global Energy Monitor".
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
    below = below_threshold_profile()
    tiles = build_tiles()
    con = duckdb.connect()
    bands = capacity_bands(con, PARQUET.as_posix())
    write_styles(bands)
    f = facts()
    write_docs(info, tiles, f, below)       # first pass registers everything but a missing thumbnail
    thumbnail()
    write_docs(info, tiles, f, below)       # second pass registers the thumbnail asset
    shutil.rmtree(TMP, ignore_errors=True)
    log(f"done. rows={f['rows']} parquet={PARQUET.stat().st_size} pmtiles={PMTILES.stat().st_size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
