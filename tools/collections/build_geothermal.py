#!/usr/bin/env python3
"""Build the `geothermal` collection end to end.

    python tools/collections/build_geothermal.py

Reads staging/raw/<workbook>/Data.parquet (+ About.parquet for GEM's own
variable definitions), and writes:

  staging/publish/geothermal/geothermal.parquet   GeoParquet 1.1
  staging/publish/geothermal/geothermal.pmtiles   tylertoo tiles
  catalog/geothermal/{collection.json,README.md,AGENTS.md,thumbnail.png}
  catalog/geothermal/styles/*.json

Nothing quoted in the docs is hard-coded: counts, dates and distributions are
computed here, release and file names come from tools/sources.json.
Part 1 (this block): paths, column dictionary, the GeoParquet build.
"""
from __future__ import annotations

import json
import re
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

ID = "geothermal"
T = tracker(ID)
BIN = Path(sys.executable).parent
RAW_DIR = raw_dir(ID)
RAW_SHEET = RAW_DIR / "Data.parquet"
RAW_ABOUT = RAW_DIR / "About.parquet"
OUT = publish_dir(ID)
PARQUET = OUT / f"{ID}.parquet"
PMTILES = OUT / f"{ID}.pmtiles"
CDIR = catalog_dir(ID)
TMP = ROOT / "staging" / "tmp" / ID
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"

YEAR_COLS = ("Start Year", "Retired Year")

# What the mirror adds to GEM's own definition of a column. Never a new meaning.
ADDENDA = {
    "Operator GEM Entity ID": "Not defined in this release's About sheet. Join key to the Global Energy Ownership Tracker 'Entity ID'. A cell can hold several IDs separated by ';', with the ownership percentage in square brackets where GEM gives one.",
    "Owner GEM Entity ID": "Not defined in this release's About sheet. Join key to the Global Energy Ownership Tracker 'Entity ID'. A cell can hold several IDs separated by ';', with the ownership percentage in square brackets where GEM gives one.",
    "Parent GEM Entity ID": "Not defined in this release's About sheet. Join key to the Global Energy Ownership Tracker 'Entity ID'. Every row is null in this release; the source column is typed as a number by the workbook even though it holds no values.",
    "GEM location ID": "Join key to the Global Energy Ownership Tracker's asset-level sheets and to other GEM trackers that share a location.",
    "GEM unit ID": "Unique per row of this collection.",
}
YEAR_NOTE = "Stored as integer (a year)."


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


def gem_column_dict() -> dict[str, tuple[str, str]]:
    """GEM 'Column Name' -> (units, definition), from the About sheet's Columns block."""
    df = pd.read_parquet(RAW_ABOUT)
    a, b, c = df.columns[0], df.columns[1], df.columns[2]
    start = df.index[df[a] == "Columns"][0]

    def norm(s: str) -> str:
        s = re.sub(r"\([^)]*\)", "", s).strip().lower()
        return re.sub(r"\s+", " ", s)

    exact: dict[str, tuple[str, str]] = {}
    for _, row in df.iloc[start + 2:].iterrows():
        if not isinstance(row[a], str):
            continue
        units = row[b].strip() if isinstance(row[b], str) else ""
        definition = row[c].strip() if isinstance(row[c], str) else ""
        exact[row[a].strip()] = (units, definition)
    ci = {k.lower(): v for k, v in exact.items()}
    loose: dict[str, tuple[str, str]] = {}
    for k, v in exact.items():
        loose.setdefault(norm(k), v)

    class Lookup(dict):
        def get(self, header, default=None):  # type: ignore[override]
            if header in exact:
                return exact[header]
            if header.lower() in ci:
                return ci[header.lower()]
            return loose.get(norm(header), default)

    return Lookup()


def gem_inclusion_note() -> str:
    """GEM's own inclusion rule for this release, quoted verbatim from the About sheet's Release Notes."""
    rows = duckdb.connect().sql(f"select * from '{RAW_ABOUT}'").fetchall()
    for r in rows:
        if isinstance(r[0], str) and "capacity are included" in r[0]:
            return r[0].strip()
    raise SystemExit("inclusion-rule sentence not found in About sheet Release Notes; update gem_inclusion_note()")


def gem_value_defs() -> dict[str, dict[str, str]]:
    """Column -> {value: note}, from the About sheet's Definitions block (Status, Technology)."""
    df = pd.read_parquet(RAW_ABOUT)
    a, b, c = df.columns[0], df.columns[1], df.columns[2]
    start = df.index[df[a] == "Definitions"][0]
    header_idx = start + 1
    out: dict[str, dict[str, str]] = {}
    i = header_idx + 1
    while i < len(df):
        row = df.iloc[i]
        if not isinstance(row[a], str):
            j = i + 1
            if j < len(df) and df.iloc[j][a] == "Columns":
                break
            i += 1
            continue
        if row[a] == "Columns":
            break
        note = row[c].strip() if isinstance(row[c], str) else ""
        out.setdefault(row[a].strip(), {})[row[b].strip()] = note
        i += 1
    return out


def _tech_key(v: str) -> str:
    """Normalize a Technology value or a Definitions label so the two sides match: GEM spells the
    acronym forms in opposite order ("enhanced geothermal systems (EGS)" in the data vs
    "EGS (Enhanced Geothermal Systems)" in the Definitions block)."""
    m = re.search(r"\(([A-Z]{2,5})\)\s*$", v)
    if m:
        return m.group(1)
    m = re.match(r"^([A-Z]{2,5})\s*\(", v)
    if m:
        return m.group(1)
    return v.strip().lower()


def value_notes_desc(column: str, values: list[str], defs: dict[str, dict[str, str]]) -> str:
    """Build a human-readable 'Values: a - note; b - note' string from GEM's own per-value notes."""
    notes = {_tech_key(k): v for k, v in defs.get(column, {}).items()}
    parts = []
    for v in values:
        note = notes.get(_tech_key(v), "")
        parts.append(f"{v} ({note})" if note else v)
    return "Values, with GEM's own notes: " + "; ".join(parts) + "."


def build_parquet() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")
    src = RAW_SHEET.as_posix()
    raw_cols = con.execute(f"DESCRIBE SELECT * FROM '{src}'").fetchall()
    dic = gem_column_dict()
    value_defs = gem_value_defs()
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

    status_vals = [r[0] for r in con.execute(f'SELECT DISTINCT "Status" FROM \'{src}\' WHERE "Status" IS NOT NULL').fetchall()]
    tech_vals = [r[0] for r in con.execute(f'SELECT DISTINCT "Technology" FROM \'{src}\' WHERE "Technology" IS NOT NULL').fetchall()]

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
        if header == "Date Last Researched":
            add(f"try_cast({q} AS DATE)", name, "date", gem_desc(header))
        elif header == "Status":
            desc = value_notes_desc("Status", status_vals, value_defs) + f' Source column: "{header}".'
            add(q, name, "string", desc)
        elif header == "Technology":
            # GEM's own Columns block only says "see above" for this column (it calls it "Type" there,
            # a different header than the data uses); the real definition is the per-value notes below
            # the Status block in the Definitions section, quoted here instead.
            desc = value_notes_desc("Technology", tech_vals, value_defs) + f' Source column: "{header}".'
            add(q, name, "string", desc)
        elif header in YEAR_COLS:
            add(f"try_cast({q} AS INTEGER)", name, "int32", gem_desc(header).replace(
                " Source column:", f" {YEAR_NOTE} Source column:"))
        elif header == "Parent GEM Entity ID":
            # All null in this release; GEM's workbook infers a numeric type for the empty column.
            add(f"CAST({q} AS VARCHAR)", name, "string", gem_desc(header))
        elif dtype == "DOUBLE":
            add(q, name, "float64", gem_desc(header))
        else:
            add(q, name, "string", gem_desc(header))

    # Derived columns (marked "Derived." in their descriptions).
    sy = 'try_cast("Start Year" AS INTEGER)'
    derived_sql = {
        "start_era": (
            f"CASE WHEN {sy} IS NULL THEN 'no start year' WHEN {sy} < 1990 THEN 'before 1990' "
            f"WHEN {sy} < 2000 THEN '1990-1999' WHEN {sy} < 2010 THEN '2000-2009' "
            f"WHEN {sy} < 2020 THEN '2010-2019' WHEN {sy} < 2027 THEN '2020-2026' ELSE '2027 or later' END"
        ),
    }
    add(derived_sql["start_era"], "start_era", "string",
        "Derived. start_year grouped into: before 1990, 1990-1999, 2000-2009, 2010-2019, 2020-2026, "
        "2027 or later, and 'no start year' where start_year is null. Mixes commissioned and planned "
        'start dates; check status. Source column: "Start Year".')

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


# ---------------------------------------------------------------------------
# Part 2: PMTiles
# ---------------------------------------------------------------------------
TILE_PROPS = [
    "project_name", "unit_name", "country_area", "status", "technology", "unit_capacity_mw",
    "start_year", "start_era", "location_accuracy", "gem_location_id", "gem_unit_id",
]


def tile_command() -> list[str]:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN / "tylertoo"), "tiles", str(PARQUET), str(PMTILES),
        "--layer-name", ID, "--max-zoom", "auto:12",
        # 835 points total: keep every point at every zoom, big units win any ties
        "--no-density-drop", "--point-thinning", "0",
        "--sort-key", "unit_capacity_mw", "--sort-direction", "desc",
        "--feature-order", "unit_capacity_mw:desc",
        "--name", "GEM geothermal power units",
        "--description", f"{T['tracker_name']}, {T['release']} release, one point per geothermal power unit",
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
STROKE = "#1f0f42"
CAP = ["coalesce", ["get", "unit_capacity_mw"], 2]


def cap_radius(z_small_mid_big):
    """Radius in px that grows with zoom and, within each zoom, with capacity (MW)."""
    out = ["interpolate", ["linear"], ["zoom"]]
    for z, (lo, mid, hi) in z_small_mid_big:
        out += [z, ["interpolate", ["linear"], CAP, 0, lo, 30, mid, 300, hi]]
    return out


RADIUS_CAP = cap_radius([(1, (1.5, 2.5, 4)), (5, (3, 5, 9)), (10, (5, 9, 16))])
SORT_BIG_ON_TOP = ["coalesce", ["get", "unit_capacity_mw"], 0]


def style(name: str, layers: list[dict]) -> dict:
    return {
        "version": 8,
        "name": name,
        "metadata": {"portolan:collection": ID},
        "sources": {ID: {"type": "vector", "url": f"pmtiles://../{PMTILES.name}",
                         "attribution": ATTRIBUTION}},
        "layers": layers,
    }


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


def match(field, pairs, fallback="#d9d4e3"):
    expr = ["match", ["get", field]]
    for k, v in pairs:
        expr += [k, v]
    return expr + [fallback]


def rank_sort(order: list[str]):
    expr = ["match", ["get", "status"]]
    for i, v in enumerate(order):
        expr += [v, len(order) - i]
    return expr + [0]


# Violet-to-deep-purple sequential palette assigned to this collection, staying on the blue side of
# violet (lng-terminals owns magenta and bright purple). All style families below stay within this
# blue-violet/indigo range so the collection reads as one visual identity.
STATUS_ORDER = ["operating", "construction", "pre-construction", "announced", "shelved",
                "shelved - inferred 2 y", "cancelled", "cancelled - inferred 4 y", "retired", "mothballed"]
STATUS_COLORS = {
    "operating": "#4b2994", "construction": "#5e7cdb", "pre-construction": "#7b93e0",
    "announced": "#9a86d6", "shelved": "#a79bb0", "shelved - inferred 2 y": "#c3bcc9",
    "cancelled": "#6f5f78", "cancelled - inferred 4 y": "#8d7f94", "retired": "#332640",
    "mothballed": "#5c4a68",
}
TECH_COLORS = {
    "dry steam": "#2d1b4e", "flash steam - single": "#5433a1", "flash steam - double": "#7456c9",
    "flash steam - triple": "#9b85dd", "flash steam - unknown": "#463a6e", "binary cycle": "#3f6fc9",
    "enhanced geothermal systems (EGS)": "#8a4fae", "advanced geothermal systems (AGS)": "#b06fc9",
    "geopressured geothermal system (GGS)": "#6b3f94", "unknown type": "#a8a2b5",
}
# Sequential ramp, light to dark (the task's suggested anchors), used for capacity bands.
CAP_RAMP = ["#f7f0ff", "#cdb4f0", "#9a6fd4", "#6534a8", "#351566"]
CAP_EDGES = [20, 50, 100, 300]
# Same family, dark (oldest) to light (newest), for start era; grey for no start year.
ERA_COLORS = [("before 1990", "#351566"), ("1990-1999", "#5b2e9b"), ("2000-2009", "#8557c2"),
              ("2010-2019", "#ae8bdf"), ("2020-2026", "#d5c0f3"), ("2027 or later", "#f7f0ff"),
              ("no start year", "#b0a8bd")]

STYLES = [
    {"file": "status.json", "default": True,
     "title": "Development status",
     "description": "Colour is GEM's status for each unit: operating, construction, pre-construction, announced, shelved, cancelled, retired or mothballed; faded colours mark the inferred shelved and cancelled classes. Size follows unit capacity in MW."},
    {"file": "technology.json", "default": False,
     "title": "Geothermal technology",
     "description": "Colour is GEM's geothermal technology: dry steam, three flash steam variants, binary cycle, the enhanced/advanced/geopressured systems, or unknown type where GEM does not specify one."},
    {"file": "capacity.json", "default": False,
     "title": "Unit capacity (MW)",
     "description": "Darker, larger violet dots are bigger units on GEM's Unit Capacity (MW) scale."},
    {"file": "start-era.json", "default": False,
     "title": "Commissioning era",
     "description": "Dark-to-light colour runs from units commissioned before 1990 to those planned for 2027 or later, using GEM's actual or planned start year; grey dots have no start year (common for cancelled or shelved units)."},
]


def write_styles() -> None:
    sd = CDIR / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    out = {}
    out["status.json"] = style("Geothermal units by development status", [circle(
        "units", match("status", [(s, STATUS_COLORS[s]) for s in STATUS_ORDER]),
        opacity=0.85, sort=rank_sort(STATUS_ORDER))])
    out["technology.json"] = style("Geothermal units by technology", [circle(
        "units", match("technology", list(TECH_COLORS.items())), opacity=0.85)])
    cap_expr = ["step", ["get", "unit_capacity_mw"], CAP_RAMP[0]]
    for edge, col in zip(CAP_EDGES, CAP_RAMP[1:]):
        cap_expr += [edge, col]
    out["capacity.json"] = style("Geothermal units by capacity (MW)", [
        circle("units", cap_expr, opacity=0.88)])
    out["start-era.json"] = style("Geothermal units by commissioning era", [circle(
        "units", match("start_era", ERA_COLORS), opacity=0.85)])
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
    f["multi_unit_locations"] = q(con, f"SELECT count(*) FROM (SELECT gem_location_id FROM '{p}' GROUP BY 1 HAVING count(*)>1)")[0][0]
    f["countries"] = q(con, f"SELECT count(DISTINCT country_area) FROM '{p}'")[0][0]
    f["by_status"] = dict(q(con, f"SELECT status, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_tech"] = dict(q(con, f"SELECT technology, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["bbox"] = list(q(con, f"SELECT min(bbox.xmin),min(bbox.ymin),max(bbox.xmax),max(bbox.ymax) FROM '{p}'")[0])
    f["cap_min"], f["cap_median"], f["cap_max"] = q(con, f"SELECT min(unit_capacity_mw), median(unit_capacity_mw), max(unit_capacity_mw) FROM '{p}'")[0]
    f["cap_mw_operating"] = q(con, f"SELECT CAST(round(sum(unit_capacity_mw)) AS BIGINT) FROM '{p}' WHERE status='operating'")[0][0]
    f["accuracy_values"] = [r[0] for r in q(con, f"SELECT DISTINCT location_accuracy FROM '{p}' WHERE location_accuracy IS NOT NULL ORDER BY 1")]
    f["approx"] = q(con, f"SELECT count(*) FROM '{p}' WHERE location_accuracy <> 'exact'")[0][0]
    f["no_start"] = q(con, f"SELECT count(*) FROM '{p}' WHERE start_year IS NULL")[0][0]
    f["start_min"], f["start_max"] = q(con, f"SELECT min(start_year), max(start_year) FROM '{p}'")[0]
    f["by_era"] = dict(q(con, f"SELECT start_era, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["retired_count"] = q(con, f"SELECT count(*) FROM '{p}' WHERE retired_year IS NOT NULL")[0][0]
    f["ghp"] = dict(q(con, f"SELECT green_hydrogen_producing, count(*) FROM '{p}' WHERE green_hydrogen_producing IS NOT NULL GROUP BY 1"))
    f["dcppa"] = q(con, f"SELECT count(*) FROM '{p}' WHERE data_center_ppa = 'yes'")[0][0]
    f["top_countries"] = q(con, f"SELECT country_area, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3")
    f["with_owner_ids"] = q(con, f"SELECT count(*) FROM '{p}' WHERE owner_gem_entity_id IS NOT NULL")[0][0]
    f["parent_nonnull"] = q(con, f"SELECT count(*) FROM '{p}' WHERE parent_gem_entity_id IS NOT NULL")[0][0]
    f["last_researched"] = q(con, f"SELECT min(date_last_researched), max(date_last_researched) FROM '{p}'")[0]
    return f


def fmt_counts(d: dict) -> str:
    return ", ".join(f"{k} {v:,}" for k, v in d.items())


def fmt(n) -> str:
    return f"{n:,}"


# ---------------------------------------------------------------------------
# Part 5: collection.json, README, AGENTS
# ---------------------------------------------------------------------------
KEYWORDS = ["geothermal", "geothermal power", "geothermal energy", "binary cycle", "flash steam",
            "dry steam", "enhanced geothermal systems", "renewable energy", "energy infrastructure",
            "Global Energy Monitor", "Global Geothermal Power Tracker"]

RECIPES = [
    ("Operating capacity by country",
     "Sum nameplate capacity of operating units by country.",
     """SELECT country_area, count(*) AS units, round(sum(unit_capacity_mw)) AS operating_mw
FROM read_parquet('{url}')
WHERE status = 'operating'
GROUP BY country_area
ORDER BY operating_mw DESC
LIMIT 10;"""),
    ("Units by status and technology",
     "Cross-tabulate GEM's status and technology.",
     """SELECT status, technology, count(*) AS units
FROM read_parquet('{url}')
GROUP BY ALL
ORDER BY status, units DESC;"""),
    ("Plants rather than units",
     "One row is a unit. Roll up to the plant location with gem_location_id.",
     """SELECT gem_location_id,
       any_value(project_name) AS project,
       any_value(country_area) AS country,
       count(*) AS units,
       sum(unit_capacity_mw) AS total_mw
FROM read_parquet('{url}')
WHERE status = 'operating'
GROUP BY gem_location_id
ORDER BY total_mw DESC
LIMIT 10;"""),
    ("Bounding-box filter with the bbox covering column (East African Rift)",
     "Filter on the bbox covering column so DuckDB can skip row groups, with no spatial extension needed.",
     """SELECT project_name, unit_name, status, unit_capacity_mw
FROM read_parquet('{url}')
WHERE bbox.xmin > 33 AND bbox.xmax < 42
  AND bbox.ymin > -4 AND bbox.ymax < 5
ORDER BY unit_capacity_mw DESC NULLS LAST
LIMIT 10;"""),
    ("Units planned for 2027 or later, by technology",
     "start_era buckets the actual or planned start year for styling and quick filtering.",
     """SELECT technology, country_area, start_year, unit_capacity_mw
FROM read_parquet('{url}')
WHERE start_era = '2027 or later'
ORDER BY unit_capacity_mw DESC NULLS LAST
LIMIT 15;"""),
    ("Units within 200 km of a point (needs spatial)",
     "Great-circle distance query using the spatial extension.",
     """INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT project_name, unit_name, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(-155.3, 19.4)) / 1000) AS km_from_point
FROM read_parquet('{url}')
WHERE bbox.xmin BETWEEN -158 AND -153 AND bbox.ymin BETWEEN 17 AND 22
  AND ST_Distance_Sphere(geometry, ST_Point(-155.3, 19.4)) < 200000
ORDER BY km_from_point
LIMIT 10;"""),
]


def write_docs(info: dict, tiles: dict, f: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    status_txt = fmt_counts(f["by_status"])
    note = gem_inclusion_note()
    desc = (
        f"{f['rows']:,} geothermal power units from the [Global Geothermal Power Tracker]({tpage}) of "
        f"[Global Energy Monitor](https://globalenergymonitor.org/), {rel} release, in {f['countries']} "
        f"countries and areas, at {f['locations']:,} plant locations. Each row is one unit with GEM's "
        f"status ({status_txt}), capacity in MW, geothermal technology, start and retirement years, "
        f"owners and operators, at GEM's own coordinates. GEM's own About sheet states its inclusion rule "
        f'for this release: "{note}" GEM also publishes these same units, alongside every other generating '
        f"technology, in its Global Integrated Power Tracker. "
        f"Read [AGENTS.md](AGENTS.md) before querying, especially the notes on status and start year."
    )
    write_collection(
        collection_id=ID,
        title=f"Geothermal power units: Global Geothermal Power Tracker, {rel}",
        description=desc, keywords=KEYWORDS, bbox=f["bbox"], release_date=T["release_date"],
        row_count=f["rows"], columns=info["columns"],
        data_path=PARQUET, data_title=f"Geothermal power units, GeoParquet ({rel})",
        pmtiles_path=PMTILES, pmtiles_title=f"Geothermal power units, PMTiles ({rel})",
        styles=[{k: s[k] for k in ("file", "title", "description", "default")} for s in STYLES],
    )
    patch_collection()
    log("wrote collection.json")
    write_agents(info, tiles, f)
    write_readme_file(f)


def patch_collection() -> None:
    path = CDIR / "collection.json"
    c = json.loads(path.read_text())
    ext = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"
    if ext not in c["stac_extensions"]:
        c["stac_extensions"].append(ext)
    a = c["assets"]
    a["data"]["description"] = ("GeoParquet 1.1, one point per geothermal power unit with every GEM column, "
                                "snake_case names, a bbox covering column, zstd compression, Hilbert order.")
    a["pmtiles"]["description"] = ("Vector tiles of the same points, layer 'geothermal', with only the "
                                   "attributes the styles and popups need; the GeoParquet holds all columns.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "World map of the default style: geothermal power units coloured by development status."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(f: dict) -> None:
    rel = T["release"]
    tpage = T["tracker_page"]
    note = gem_inclusion_note()
    t1, t2, t3 = f["top_countries"]
    body = f"""
Where is geothermal power operating, being built, or abandoned? This collection holds every unit in Global
Energy Monitor's {rel} release of the Global Geothermal Power Tracker: {f['rows']:,} units at {f['locations']:,}
plant locations in {f['countries']} countries and areas. Countries with the most units are {t1[0]} ({fmt(t1[1])}),
{t2[0]} ({fmt(t2[1])}) and {t3[0]} ({fmt(t3[1])}). Status counts: {fmt_counts(f['by_status'])}.

The [Global Geothermal Power Tracker]({tpage}) is Global Energy Monitor's worldwide dataset of geothermal power
facilities, documenting capacity, operational status, technology type and ownership. GEM's own About sheet
states its inclusion rule for this release: "{note}" GEM also publishes these same units, alongside every
other generating technology, in its Global Integrated Power Tracker; see
[power-plants](../../energy-transition/power-plants/README.md) if you want geothermal beside coal, gas, solar,
wind, hydropower, nuclear and bioenergy in one table, and use this collection for the fuller set of
geothermal-only columns below and in [AGENTS.md](AGENTS.md).

**A row is one unit of a plant**, not one plant. Units of the same plant share `gem_location_id`;
`gem_unit_id` is unique per row ({f['multi_unit_locations']:,} locations have more than one unit).
Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's Latitude and Longitude. Those two
columns are not kept in the file.

Caveats worth knowing before you map or sum anything:

- **Cancelled and shelved units are included** ({f['by_status'].get('cancelled', 0):,} cancelled,
  {f['by_status'].get('shelved', 0):,} shelved); filter on `status` before totalling capacity. Reference
  sum this release: operating capacity {fmt(f['cap_mw_operating'])} MW.
- **Start year is often missing.** {fmt(f['no_start'])} of {fmt(f['rows'])} rows have no `start_year`
  (range {int(f['start_min'])}-{int(f['start_max'])} where present); GEM does not give one for cancelled or
  shelved units. `start_era` buckets it for styling and mixes commissioned and planned starts.
- **Locations are partly approximate**: {fmt(f['approx'])} of {fmt(f['rows'])} rows are not `exact`
  (`location_accuracy` values: `{'`, `'.join(f['accuracy_values'])}`), and units of the same plant often
  share one point.
- `parent_gem_entity_id` is null for every row in this release; use `owner_gem_entity_id` or
  `operator_gem_entity_id` to join ownership instead.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## Related collections in this catalog

- [Nuclear](../nuclear/README.md), [Bioenergy](../bioenergy/README.md), [Solar](../solar/README.md),
  [Wind](../wind/README.md) and [Hydropower](../hydropower/README.md): the other Renewables and Other Power
  trackers.
- [Power plants](../../energy-transition/power-plants/README.md): GEM's Global Integrated Power Tracker, which
  includes these same geothermal units alongside every other generating technology in one table.
- [Energy ownership](../../finance-and-corporates/energy-ownership/README.md): GEM's Global Energy Ownership
  Tracker, joinable by `gem_location_id` and by owner and operator entity IDs.

## More from GEM

- [Global Geothermal Power Tracker]({tpage}): GEM's source page, with its interactive map and download form.
- [Renewables and Other Power](https://globalenergymonitor.org/renewables-and-other-power): GEM's theme page
  for all six wind, solar, hydropower, geothermal, bioenergy and nuclear trackers.
- [Geothermal Power Capacity by Country/Area (MW)](https://docs.google.com/spreadsheets/d/1BVhQI-E3Sjfj46a4AAEICd3A-qpn1joPN4wmG1uz6jA/edit?gid=0#gid=0):
  GEM's own summary-table spreadsheet.
- [GEM.Wiki: Geothermal power plants](https://www.gem.wiki/Category:Geothermal_power_plants): GEM's wiki
  background page.
- Related GEM trackers: [Global Wind Power Tracker](https://globalenergymonitor.org/projects/global-wind-power-tracker),
  [Global Solar Power Tracker](https://globalenergymonitor.org/projects/global-solar-power-tracker),
  [Global Nuclear Power Tracker](https://globalenergymonitor.org/projects/global-nuclear-power-tracker) and
  [Global Hydropower Tracker](https://globalenergymonitor.org/projects/global-hydropower-tracker).
"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(info: dict, tiles: dict, f: dict) -> None:
    rel = T["release"]
    url = f"{coll_url(ID)}/{ID}.parquet"
    recipe_md = "\n\n".join(
        f"### {i}. {t}\n\n{d}\n\n```sql\n{sql.format(url=url)}\n```" for i, (t, d, sql) in enumerate(RECIPES, 1)
    )
    text = f"""# AGENTS.md: Geothermal power units, GEM {rel}

Guidance for agents and scripts using the `{ID}` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[{T['tracker_name']}]({T['tracker_page']}).
Public files: `{url}` and `{coll_url(ID)}/{ID}.pmtiles`.

## What a row is

One row per **unit** of a geothermal power plant: {fmt(f['rows'])} rows at {fmt(f['locations'])} distinct
`gem_location_id`. A plant with several units has several rows, often at the same point
({fmt(f['multi_unit_locations'])} locations have more than one unit). Count plants with
`count(DISTINCT gem_location_id)`, and never sum `unit_capacity_mw` across rows and call it a plant total
without grouping (recipe 3). Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's
Latitude and Longitude. Those two columns are not kept in the file.

## Join keys

- `gem_unit_id` (GEM `GEM unit ID`) is unique per row here.
- `gem_location_id` (GEM `GEM location ID`) identifies the whole plant and repeats across its units. It is
  the same ID GEM uses across its other trackers, including
  [power-plants](../../energy-transition/power-plants/README.md) (GEM's Global Integrated Power Tracker), and
  the [Global Energy Ownership Tracker](../../finance-and-corporates/energy-ownership/README.md)'s asset sheets.
- `owner_gem_entity_id` and `operator_gem_entity_id` hold company IDs of the form `E100000137790` in the
  [Global Energy Ownership Tracker](../../finance-and-corporates/energy-ownership/README.md) (its `Entity ID`).
  A cell can hold several IDs separated by `;`, with the share in brackets ({fmt(f['with_owner_ids'])} rows
  have an owner ID).
- `parent_gem_entity_id` is the same kind of join key in other GEM trackers, but **every row is null here**
  ({fmt(f['parent_nonnull'])} of {fmt(f['rows'])} non-null); the workbook types the empty column as a
  number, so this file casts it to text for consistency with the other ID columns.
- `wiki_url` is the unit's GEM.wiki page.

## Quirks that give silently wrong answers

- **Status vocabulary** (GEM's definitions are in the `status` column description): {fmt_counts(f['by_status'])}.
  GEM infers `shelved - inferred 2 y` after 2 years and `cancelled - inferred 4 y` after 4 years without
  updates. Cancelled, shelved and retired units are in the file, so filter on `status` before totalling
  capacity. Reference sum this release: operating capacity {fmt(f['cap_mw_operating'])} MW.
- **Technology is GEM's own column name "Technology", not the "Type" header used in the About sheet's
  Columns block.** The ten values and their GEM definitions are quoted in the `technology` column
  description, taken from the About sheet's Definitions block instead. By count: {fmt_counts(f['by_tech'])}.
- **Start year is often missing.** {fmt(f['no_start'])} of {fmt(f['rows'])} rows have no `start_year`
  (range {int(f['start_min'])}-{int(f['start_max'])} where present); GEM does not give a start year for
  cancelled or shelved units. `start_era` buckets it for styling and mixes commissioned and planned starts:
  {fmt_counts(f['by_era'])}.
- **Retired year is rare.** Only {fmt(f['retired_count'])} of {fmt(f['rows'])} rows carry a `retired_year`;
  GEM's definition covers mothballed units too, whenever a unit stops operating.
- **Three-state flags, not booleans.** `green_hydrogen_producing` holds `yes`, `no`, `not found` or null
  ({fmt_counts(f['ghp'])}), and `data_center_ppa` holds `yes` or null ({fmt(f['dcppa'])} rows `yes`); neither
  is a true/false column.
- **Locations are partly approximate.** `location_accuracy` is `exact` or `approximate`
  ({fmt(f['approx'])} of {fmt(f['rows'])} rows not exact). Units of the same plant often share one point.
- **`parent_gem_entity_id` is always null this release.** Use `owner_gem_entity_id` or
  `operator_gem_entity_id` for ownership joins instead.
- **Owner/operator free text.** `owner` and `operator` are company names, not IDs; use the matching
  `*_gem_entity_id` column to join the Global Energy Ownership Tracker.
- **Research dates.** `date_last_researched` runs {f['last_researched'][0]} to {f['last_researched'][1]};
  units are researched at different times.

## Columns

All {len(info['columns'])} columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`start_era`, `geometry` and `bbox`.

## Tested DuckDB queries
{recipe_md}

## Map styles

See `catalog/{ID}/styles/`: one MapLibre style per question (status, technology, capacity, commissioning
era). Each points at `pmtiles://../{ID}.pmtiles`. The tiles keep every point at every zoom (no thinning,
835 units total) and carry only these attributes: {', '.join(TILE_PROPS)}.

## How this was built

`tools/collections/build_{ID}.py` reads the `Data` sheet of `{T['file']}` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, builds point geometry, sorts by
Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
{tiles['command']}
```

Tiles span z{tiles['zmin']} to z{tiles['zmax']}, with no point thinning: at 835 units the full set renders
at every zoom. Rows dropped for missing or invalid coordinates: {info['rows_dropped']}.
Release mirrored: {rel} (GEM file created {T['release_date']}). License CC BY 4.0, attribution "Global
Energy Monitor".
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
    tiles = build_tiles()
    write_styles()
    f = facts()
    write_docs(info, tiles, f)       # first pass registers everything but a missing thumbnail
    thumbnail()
    write_docs(info, tiles, f)       # second pass registers the thumbnail asset
    shutil.rmtree(TMP, ignore_errors=True)
    log(f"done. rows={f['rows']} parquet={PARQUET.stat().st_size} pmtiles={PMTILES.stat().st_size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
