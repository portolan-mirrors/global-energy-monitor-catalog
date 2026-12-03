#!/usr/bin/env python3
"""Build the `bioenergy` collection end to end.

    python tools/collections/build_bioenergy.py

Reads staging/raw/<workbook>/Data.parquet (+ About.parquet for GEM's own
variable definitions), and writes:

  staging/publish/bioenergy/bioenergy.parquet   GeoParquet 1.1
  staging/publish/bioenergy/bioenergy.pmtiles   tylertoo tiles
  catalog/bioenergy/{collection.json,README.md,AGENTS.md,thumbnail.png}
  catalog/bioenergy/styles/*.json

Nothing quoted in the docs is hard-coded: counts, dates and distributions are
computed here, release and file names come from tools/sources.json.

Fuel grouping: GEM's `Fuel` column holds a comma-separated list of
"category: subtype" tokens (e.g. "bioenergy: paper mill wastes, fossil gas:
natural gas"), 196 distinct raw strings in this release. A legend with 196
classes is useless, so this builder derives `fuel_group`, a small set of
readable classes built from the bioenergy subtypes a row holds (see
FUEL_GROUP below for the exact mapping, reproduced in AGENTS.md). Both the
original `fuel` column and the derived `fuel_group` are published; only
`fuel_group` is styled.
Part 1 (this block): paths, column dictionary, the GeoParquet build.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from gemcommon import catalog_dir, coll_url, publish_dir  # noqa: E402
from gemcommon import raw_dir, snake, tracker, write_collection, write_readme  # noqa: E402

ID = "bioenergy"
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
YEAR_COLS = ("Start Year", "Retired year", "Unit conversion year")

# What the mirror adds to GEM's own definition of a column. Never a new meaning.
ADDENDA = {
    "Fuel": (
        "A comma-separated list of \"category: subtype\" tokens; a unit can cofire bioenergy "
        "alongside other fuels, and GEM's About sheet notes this explicitly. 196 distinct raw "
        "values in this release, too many for a legend. The derived fuel_group column groups "
        "every value into a small set of classes; see its description and AGENTS.md for the "
        "exact mapping. Percentage suffixes such as \"[90%]\" give a fuel's share where GEM states one."
    ),
    "Owner Share Imputed": "Holds 'Y' where any owner share is imputed rather than reported; null otherwise.",
    "Parent Share Imputed": "Holds 'Y' where any parent share is imputed rather than reported; null otherwise.",
    "% State Ownership Imputed": "Holds 'Y' where the state share rests partly on imputed ownership percentages; null otherwise.",
    "% State Ownership": "Can exceed 100 by a fraction of a point (max 100.2 in this release) from rounding of imputed shares.",
    "Operator(s) GEM Entity ID": "Entity IDs are separated by semicolons, with the ownership percentage in square brackets where GEM gives one. Join key to the Global Energy Ownership Tracker 'Entity ID'.",
    "Owner(s) GEM Entity ID": "Entity IDs are separated by semicolons, with the ownership percentage in square brackets where GEM gives one. Join key to the Global Energy Ownership Tracker 'Entity ID'.",
    "Parent(s) GEM Entity ID": "Entity IDs are separated by semicolons, with the ownership percentage in square brackets where GEM gives one. Join key to the Global Energy Ownership Tracker 'Entity ID'.",
    "GEM location ID": "Join key to the Global Energy Ownership Tracker's asset-level sheets and to other GEM trackers that share a location.",
    "GEM phase ID": "Unique per row of this collection.",
    "Hydrogen Capable": "Almost entirely null in this release; the only non-null value seen is the text 'not found'.",
}
YEAR_NOTE = "Stored as integer (a year); GEM stores whole-number years."

# --- Fuel grouping ----------------------------------------------------------
# Every GEM bioenergy subtype (the text after "bioenergy: " in a Fuel token)
# maps to exactly one of these classes. A row's fuel_group is the single class
# its bioenergy subtypes map to; if a row's bioenergy subtypes map to more
# than one class, it is "mixed bioenergy". Non-bioenergy tokens (coal, fossil
# gas, fossil liquids, other) in a cofired row do not affect the grouping.
FUEL_GROUP = {
    "wood & other biomass (solids)": "woody biomass",
    "wood & other biomass (biocoal)": "woody biomass",
    "wood & other biomass (syngas)": "woody biomass",
    "agricultural waste (solids)": "agricultural residue",
    "agricultural waste (unknown)": "agricultural residue",
    "agricultural waste (syngas)": "agricultural residue",
    "refuse (municipal and industrial wastes)": "municipal and industrial waste",
    "refuse (syngas)": "municipal and industrial waste",
    "agricultural waste (biogas)": "biogas",
    "refuse (landfill gas)": "biogas",
    "wastewater and sewage sludge (solids or biogas)": "biogas",
    "paper mill wastes": "black liquor",
    "biodiesel": "liquid biofuel",
    "bio-heavy oil": "liquid biofuel",
    "ethanol": "liquid biofuel",
    "unknown": "unknown",
}
FUEL_GROUP_ORDER = ["municipal and industrial waste", "agricultural residue", "woody biomass",
                    "black liquor", "biogas", "mixed bioenergy", "liquid biofuel", "unknown"]

DERIVED = [
    ("fuel_group", "string",
     "Derived. Groups GEM's Fuel column into a small, legible set of classes: " +
     ", ".join(FUEL_GROUP_ORDER) + ". Built from the bioenergy subtypes a row's Fuel value holds "
     "(fossil cofiring tokens are ignored for this grouping); a row whose bioenergy subtypes span "
     "more than one class is 'mixed bioenergy'. The exact subtype-to-class mapping is in "
     "tools/collections/build_bioenergy.py (FUEL_GROUP) and reproduced in AGENTS.md. Not a GEM "
     'column. Source column: "Fuel".'),
    ("start_era", "string",
     "Derived. start_year grouped into: before 1990, 1990-1999, 2000-2009, 2010-2019, 2020-2026, "
     "2027 or later, and 'no start year' where start_year is null. Mixes realised and planned "
     'starts; check status. Source column: "Start Year".'),
]


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


def column_dictionary() -> dict[str, str]:
    """GEM 'Column name' -> definition, from the About sheet's final block."""
    rows = duckdb.connect().sql(f"select * from '{RAW_ABOUT}'").fetchall()
    start = next(i for i, r in enumerate(rows) if r[0] == "Column name")
    out = {}
    for r in rows[start + 1:]:
        if isinstance(r[0], str) and r[2]:
            out[r[0].strip()] = r[2].strip()
    return out


def gem_inclusion_note() -> str:
    """GEM's own inclusion rule for this release, quoted verbatim from the About sheet's Release Notes."""
    rows = duckdb.connect().sql(f"select * from '{RAW_ABOUT}'").fetchall()
    for r in rows:
        if isinstance(r[0], str) and "bioenergy power station units" in r[0] and "capacity threshold" in r[0]:
            return r[0].strip()
    raise SystemExit("inclusion-rule sentence not found in About sheet Release Notes; update gem_inclusion_note()")


def fuel_group_sql() -> str:
    """CASE expression computing fuel_group straight from the raw Fuel column."""
    # Build the set of bioenergy groups present in the comma-separated Fuel string,
    # then collapse to a single class, or 'mixed bioenergy' when more than one applies.
    group_checks = []
    for group in dict.fromkeys(FUEL_GROUP.values()):
        subtypes = [s for s, g in FUEL_GROUP.items() if g == group]
        pattern = "|".join(s.replace("(", r"\(").replace(")", r"\)").replace("&", r"\&").replace("?", r"\?")
                           for s in subtypes)
        group_checks.append((group, f"regexp_matches(\"Fuel\", '(^|,)\\s*bioenergy:\\s*({pattern})\\s*(\\[|,|$)')"))
    n_groups = " + ".join(f"CASE WHEN {expr} THEN 1 ELSE 0 END" for _, expr in group_checks)
    case_lines = "\n        ".join(f"WHEN {expr} THEN '{group}'" for group, expr in group_checks)
    return f"""CASE WHEN ({n_groups}) > 1 THEN 'mixed bioenergy'
        {case_lines}
        ELSE NULL END"""


def build_parquet() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")
    src = RAW_SHEET.as_posix()
    raw_cols = con.execute(f"DESCRIBE SELECT * FROM '{src}'").fetchall()
    dic = column_dictionary()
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
        definition = dic.get(header, "")
        desc = definition.rstrip(".") + "." if definition else "GEM's About sheet does not define this column."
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
        elif dtype == "VARCHAR":
            add(q, name, "string", desc)
        else:
            add(q, name, dtype.lower(), desc)

    # Derived columns (marked "Derived." in their descriptions).
    sy = 'try_cast("Start Year" AS INTEGER)'
    derived_sql = {
        "fuel_group": fuel_group_sql(),
        "start_era": (
            f"CASE WHEN {sy} IS NULL THEN 'no start year' WHEN {sy} < 1990 THEN 'before 1990' "
            f"WHEN {sy} < 2000 THEN '1990-1999' WHEN {sy} < 2010 THEN '2000-2009' "
            f"WHEN {sy} < 2020 THEN '2010-2019' WHEN {sy} < 2027 THEN '2020-2026' ELSE '2027 or later' END"
        ),
    }
    for name, typ, desc in DERIVED:
        add(derived_sql[name], name, typ, desc)

    # Every row must land in a fuel_group; verify before writing (the house rule against
    # phantom, unpopulated legend classes starts here, not just at tests/test_styles.py).
    n_null_group = con.execute(
        f"SELECT count(*) FROM (SELECT {fuel_group_sql()} AS g FROM '{src}') WHERE g IS NULL"
    ).fetchone()[0]
    if n_null_group:
        raise SystemExit(f"{n_null_group} row(s) did not match any fuel_group; extend FUEL_GROUP")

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
    "project_name", "unit_name", "country_area", "status", "capacity_mw", "fuel_group",
    "start_year", "start_era", "soe_status", "gem_location_id", "gem_phase_id",
]


def tile_command() -> list[str]:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN / "tylertoo"), "tiles", str(PARQUET), str(PMTILES),
        "--layer-name", ID, "--max-zoom", "auto:12",
        # ~4,800 points: keep every point at every zoom, big units win any ties
        "--no-density-drop", "--point-thinning", "0",
        "--sort-key", "capacity_mw", "--sort-direction", "desc",
        "--feature-order", "capacity_mw:desc",
        "--name", "GEM bioenergy power units",
        "--description", f"{T['tracker_name']}, {T['release']} release, one point per bioenergy power unit",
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
STROKE = "#2a2410"
CAP = ["coalesce", ["get", "capacity_mw"], 2]


def cap_radius(z_small_mid_big):
    """Radius in px that grows with zoom and, within each zoom, with capacity (MW)."""
    out = ["interpolate", ["linear"], ["zoom"]]
    for z, (lo, mid, hi) in z_small_mid_big:
        out += [z, ["interpolate", ["linear"], CAP, 0, lo, 25, mid, 300, hi]]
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


def match(field, pairs, fallback="#dcd9c5"):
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
    "operating": "#3f6b1f", "construction": "#c9922e", "pre-construction": "#7a8c3f",
    "announced": "#a9915c", "shelved": "#8a8570", "shelved - inferred 2 y": "#bcb79f",
    "cancelled": "#7a4a2a", "cancelled - inferred 4 y": "#b5896a", "retired": "#4a3a24",
    "mothballed": "#6b5a3a",
}
# Olive and green-brown, distinct from solar's yellow-red, wind's teal-green and
# gas-pipelines' blue-greens; eight classes for the fuel_group legend.
FUEL_GROUP_COLORS = {
    "municipal and industrial waste": "#6b4423",
    "agricultural residue": "#9bb03f",
    "woody biomass": "#5c7d2a",
    "black liquor": "#2d4a16",
    "biogas": "#d9d26a",
    "mixed bioenergy": "#8a9a5b",
    "liquid biofuel": "#c9922e",
    "unknown": "#b8ad94",
}
ERA_COLORS = [("before 1990", "#2d4a16"), ("1990-1999", "#4c6b1f"), ("2000-2009", "#6e8c2f"),
              ("2010-2019", "#9bb03f"), ("2020-2026", "#cdbf6a"), ("2027 or later", "#e8dfa0"),
              ("no start year", "#d9d5c4")]
# Olive-to-dark-green sequential ramp for capacity, assigned to this collection.
CAP_BANDS = [(0, "#f7f4d9"), (10, "#e3dd9e"), (20, "#d9d26a"), (35, "#9bb03f"),
             (60, "#5c7d2a"), (100, "#3a5c1b"), (300, "#2d4a16")]
SOE_COLORS = {"Full": "#2d4a16", "Partial": "#9bb03f", "Unknown": "#b8ad94"}

STYLES = [
    {"file": "fuel-group.json", "default": True,
     "title": "Fuel group",
     "description": "Colour groups GEM's 196 raw Fuel values into 8 readable classes: municipal and industrial waste, agricultural residue, woody biomass, black liquor, biogas, liquid biofuel, mixed bioenergy (more than one class cofired) and unknown. See AGENTS.md for the exact mapping."},
    {"file": "status.json", "default": False,
     "title": "Development status",
     "description": "Colour is GEM's status for each unit: operating, construction, pre-construction, announced, shelved, cancelled, retired or mothballed; faded colours mark the inferred shelved and cancelled classes. Size follows capacity in MW."},
    {"file": "capacity.json", "default": False,
     "title": "Capacity (MW)",
     "description": "Darker, larger olive-to-dark-green dots are bigger units on GEM's Capacity (MW) scale."},
    {"file": "start-era.json", "default": False,
     "title": "Start year",
     "description": "Dark-to-light colour runs from units that started before 1990 to those planned for 2027 or later; pale grey dots have no start year (cancelled or shelved units rarely carry one)."},
    {"file": "state-ownership.json", "default": False,
     "title": "State ownership (SOE status)",
     "description": "GEM's classification of the visible ultimate owners: Full state ownership, Partial, or Unknown; pale dots are units where GEM states no SOE status."},
]


def write_styles() -> None:
    sd = CDIR / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    out = {}
    out["fuel-group.json"] = style("Bioenergy units by fuel group", [circle(
        "units", match("fuel_group", [(g, FUEL_GROUP_COLORS[g]) for g in FUEL_GROUP_ORDER]),
        opacity=0.85)])
    out["status.json"] = style("Bioenergy units by development status", [circle(
        "units", match("status", [(s, STATUS_COLORS[s]) for s in STATUS_ORDER]),
        opacity=0.85, sort=rank_sort(STATUS_ORDER))])
    cap_expr = ["step", ["get", "capacity_mw"], CAP_BANDS[0][1]]
    for edge, col in CAP_BANDS[1:]:
        cap_expr += [edge, col]
    out["capacity.json"] = style("Bioenergy units by capacity (MW)", [circle("units", cap_expr, opacity=0.88)])
    out["start-era.json"] = style("Bioenergy units by start year", [circle(
        "units", match("start_era", ERA_COLORS), opacity=0.85)])
    out["state-ownership.json"] = style("Bioenergy units by state ownership", [circle(
        "units", match("soe_status", list(SOE_COLORS.items())), opacity=0.82)])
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
    f["by_fuel_group"] = dict(q(con, f"SELECT fuel_group, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["bbox"] = list(q(con, f"SELECT min(bbox.xmin),min(bbox.ymin),max(bbox.xmax),max(bbox.ymax) FROM '{p}'")[0])
    f["cap_median"], f["cap_max"] = q(con, f"SELECT median(capacity_mw), max(capacity_mw) FROM '{p}'")[0]
    f["cap_mw_operating"] = q(con, f"SELECT round(sum(capacity_mw)) FROM '{p}' WHERE status='operating'")[0][0]
    f["loc_accuracy"] = dict(q(con, f"SELECT location_accuracy, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["no_start"] = q(con, f"SELECT count(*) FROM '{p}' WHERE start_year IS NULL")[0][0]
    f["start_min"], f["start_max"] = q(con, f"SELECT min(start_year), max(start_year) FROM '{p}'")[0]
    f["n_raw_fuel_values"] = q(con, f"SELECT count(DISTINCT fuel) FROM '{p}'")[0][0]
    f["n_cofired"] = q(con, f"SELECT count(*) FROM '{p}' WHERE fuel LIKE '%,%'")[0][0]
    f["by_soe"] = dict(q(con, f"SELECT soe_status, count(*) FROM '{p}' WHERE soe_status IS NOT NULL GROUP BY 1 ORDER BY 2 DESC"))
    f["no_soe"] = q(con, f"SELECT count(*) FROM '{p}' WHERE soe_status IS NULL")[0][0]
    f["state_owned_pct_max"] = q(con, f"SELECT max(pct_state_ownership) FROM '{p}'")[0][0]
    f["with_state_pct"] = q(con, f"SELECT count(*) FROM '{p}' WHERE pct_state_ownership IS NOT NULL")[0][0]
    f["converted"] = q(con, f"SELECT count(*) FROM '{p}' WHERE conversion_replacement IS NOT NULL")[0][0]
    f["top_countries"] = q(con, f"SELECT country_area, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3")
    f["with_owner_ids"] = q(con, f"SELECT count(*) FROM '{p}' WHERE owner_s_gem_entity_id IS NOT NULL")[0][0]
    f["multi_unit_locations"] = q(con, f"SELECT count(*) FROM (SELECT gem_location_id FROM '{p}' GROUP BY 1 HAVING count(*)>1)")[0][0]
    f["last_researched"] = q(con, f"SELECT min(date_last_researched), max(date_last_researched) FROM '{p}'")[0]
    return f


def fmt_counts(d: dict) -> str:
    return ", ".join(f"{k} {v:,}" for k, v in d.items())


def fmt(n) -> str:
    return f"{n:,}"


# ---------------------------------------------------------------------------
# Part 5: collection.json, README, AGENTS
# ---------------------------------------------------------------------------
KEYWORDS = ["bioenergy", "biomass", "biogas", "black liquor", "woody biomass",
            "agricultural residue", "waste-to-energy", "renewable energy",
            "energy infrastructure", "Global Energy Monitor", "Global Bioenergy Power Tracker", "GBPT"]

RECIPES = [
    ("Units by fuel group and status",
     "The derived fuel_group column, not the 196-value raw Fuel column, is the legend-ready field.",
     """SELECT fuel_group, status, count(*) AS units, round(sum(capacity_mw)) AS mw
FROM read_parquet('{url}')
GROUP BY ALL
ORDER BY fuel_group, units DESC;"""),
    ("Operating capacity by country",
     "Sum nameplate capacity of operating units by country.",
     """SELECT country_area, count(*) AS units, round(sum(capacity_mw)) AS operating_mw
FROM read_parquet('{url}')
WHERE status = 'operating'
GROUP BY country_area
ORDER BY operating_mw DESC
LIMIT 10;"""),
    ("Cofired units: raw Fuel value behind each fuel_group",
     "fuel_group collapses the raw, comma-separated Fuel string; this recipe shows a sample of "
     "what each group actually contains, including cofired units.",
     """SELECT fuel_group, fuel, count(*) AS units
FROM read_parquet('{url}')
WHERE fuel_group = 'mixed bioenergy'
GROUP BY ALL
ORDER BY units DESC
LIMIT 10;"""),
    ("Plants rather than units",
     "One row is a unit. Roll up to the project location with gem_location_id.",
     """SELECT gem_location_id,
       any_value(project_name) AS project,
       any_value(country_area) AS country,
       count(*) AS units,
       sum(capacity_mw) AS total_mw
FROM read_parquet('{url}')
WHERE status = 'operating'
GROUP BY gem_location_id
ORDER BY total_mw DESC
LIMIT 10;"""),
    ("Bounding-box filter with the bbox covering column (Southeast Asia)",
     "Filter on the bbox covering column so DuckDB can skip row groups, with no spatial extension needed.",
     """SELECT project_name, unit_name, status, fuel_group, capacity_mw
FROM read_parquet('{url}')
WHERE bbox.xmin > 95 AND bbox.xmax < 141
  AND bbox.ymin > -11 AND bbox.ymax < 21
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;"""),
    ("Fully state-owned units, by start year",
     "GEM's SOE status classifies the visible ultimate owners.",
     """SELECT project_name, country_area, start_year, capacity_mw
FROM read_parquet('{url}')
WHERE soe_status = 'Full'
ORDER BY start_year DESC NULLS LAST
LIMIT 15;"""),
    ("Units within 100 km of a point (needs spatial)",
     "Great-circle distance query using the spatial extension.",
     """INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT project_name, unit_name, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(100.5, 13.75)) / 1000) AS km_from_bangkok
FROM read_parquet('{url}')
WHERE bbox.xmin BETWEEN 98 AND 103 AND bbox.ymin BETWEEN 11 AND 16
  AND ST_Distance_Sphere(geometry, ST_Point(100.5, 13.75)) < 100000
ORDER BY km_from_bangkok
LIMIT 10;"""),
]


def write_docs(info: dict, tiles: dict, f: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    status_txt = fmt_counts(f["by_status"])
    note = gem_inclusion_note()
    desc = (
        f"{f['rows']:,} bioenergy power units from the [Global Bioenergy Power Tracker]({tpage}) of "
        f"[Global Energy Monitor](https://globalenergymonitor.org/), {rel} release, in {f['countries']} "
        f"countries and areas, at {f['locations']:,} project locations. Each row is one unit with GEM's "
        f"status ({status_txt}), capacity in MW, fuel (and a derived fuel_group collapsing GEM's "
        f"{f['n_raw_fuel_values']:,} raw fuel strings into {len(f['by_fuel_group'])} readable classes), "
        f"owners and parents with their GEM entity IDs, start year and state-ownership classification, "
        f"at GEM's own coordinates. GEM's own About sheet states its inclusion rule for this release: "
        f'"{note}" GEM also publishes these same units, alongside every other generating technology, in '
        f"its Global Integrated Power Tracker. Read [AGENTS.md](AGENTS.md) before querying, especially the "
        f"fuel grouping and status notes. Licensed CC BY 4.0; cite Global Energy Monitor."
    )
    write_collection(
        collection_id=ID,
        title=f"Bioenergy power units: Global Bioenergy Power Tracker, {rel}",
        description=desc, keywords=KEYWORDS, bbox=f["bbox"], release_date=T["release_date"],
        row_count=f["rows"], columns=info["columns"],
        data_path=PARQUET, data_title=f"Bioenergy power units, GeoParquet ({rel})",
        pmtiles_path=PMTILES, pmtiles_title=f"Bioenergy power units, PMTiles ({rel})",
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
    a["data"]["description"] = ("GeoParquet 1.1, one point per bioenergy power unit with every GEM column plus the "
                                "derived fuel_group, snake_case names, a bbox covering column, zstd compression, "
                                "Hilbert order.")
    a["pmtiles"]["description"] = ("Vector tiles of the same points, layer 'bioenergy', with only the attributes the "
                                   "styles and popups need; the GeoParquet holds all columns.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "World map of the default style: bioenergy power units coloured by fuel group."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(f: dict) -> None:
    rel = T["release"]
    tpage = T["tracker_page"]
    note = gem_inclusion_note()
    t1, t2, t3 = f["top_countries"]
    body = f"""
Where is bioenergy power generated, and from what? This collection holds every bioenergy power unit in Global
Energy Monitor's {rel} release of the Global Bioenergy Power Tracker: {f['rows']:,} units at {f['locations']:,}
project locations in {f['countries']} countries and areas. Countries with the most units are {t1[0]} ({fmt(t1[1])}),
{t2[0]} ({fmt(t2[1])}) and {t3[0]} ({fmt(t3[1])}). Status counts: {fmt_counts(f['by_status'])}.

The [Global Bioenergy Power Tracker]({tpage}) is Global Energy Monitor's worldwide dataset of bioenergy power
facilities, documenting capacity, operational status, technology type and ownership. GEM's own About sheet
states its inclusion rule for this release: "{note}" GEM also publishes these same units, alongside every
other generating technology, in its Global Integrated Power Tracker; see
[power-plants](../../energy-transition/power-plants/README.md) if you want bioenergy beside coal, gas, solar,
wind, hydropower, nuclear and geothermal in one table, and use this collection for the fuller set of
bioenergy-only columns below and in [AGENTS.md](AGENTS.md).

**A row is one unit of a project**, not one plant. Units of the same project share `gem_location_id`;
`gem_phase_id` is unique per row. Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's
Latitude and Longitude. Those two columns are not kept in the file.

**GEM's `fuel` column has {f['n_raw_fuel_values']:,} distinct raw values** in this release: a comma-separated
list of category and subtype tokens, since a unit can cofire bioenergy with coal, gas or oil
({fmt(f['n_cofired'])} rows list more than one token). That is far too many classes for a legend, so this
mirror adds a derived `fuel_group` column that groups every raw value into {len(f['by_fuel_group'])} readable
classes: {fmt_counts(f['by_fuel_group'])}. `mixed bioenergy` means the row's bioenergy subtypes span more than
one class; it is not about cofiring with coal or gas, which any class can also carry. The exact mapping is in
[AGENTS.md](AGENTS.md), reproducible from `tools/collections/build_bioenergy.py`.

Caveats worth knowing before you map or sum anything:

- **Style `fuel_group`, never `fuel`.** `fuel` is kept verbatim for reference and for recipes that need the
  original GEM string, but it is not a legend field.
- **Cancelled and shelved units are included** (status counts above); filter on `status` before totalling
  capacity. Reference sum this release: operating capacity {fmt(f['cap_mw_operating'])} MW
  (median {f['cap_median']:.1f}, max {f['cap_max']:,.0f} MW per unit).
- **Locations are partly approximate**: `location_accuracy` values this release:
  {fmt_counts(f['loc_accuracy'])}.
- **State ownership (`soe_status`) is often unstated** ({fmt(f['no_soe'])} of {fmt(f['rows'])} rows null);
  `pct_state_ownership` can exceed 100 by a fraction of a point (max {f['state_owned_pct_max']}) from rounding
  of imputed shares.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## Related collections in this catalog

- [Nuclear](../nuclear/README.md), [Geothermal](../geothermal/README.md), [Solar](../solar/README.md),
  [Wind](../wind/README.md) and [Hydropower](../hydropower/README.md): the other Renewables and Other Power
  trackers.
- [Power plants](../../energy-transition/power-plants/README.md): GEM's Global Integrated Power Tracker, which
  includes these same bioenergy units alongside every other generating technology in one table.
- [Energy ownership](../../finance-and-corporates/energy-ownership/README.md): GEM's Global Energy Ownership
  Tracker, joinable by `gem_location_id` and by the owner, operator and parent entity IDs below.

## More from GEM

- [Global Bioenergy Power Tracker]({tpage}): GEM's source page, with its interactive map, dashboard and
  download form.
- [Renewables and Other Power](https://globalenergymonitor.org/renewables-and-other-power): GEM's theme page
  for all six wind, solar, hydropower, geothermal, bioenergy and nuclear trackers.
- [Bioenergy Capacity (MW) by Country/Area](https://docs.google.com/spreadsheets/d/1soAS5uYk5j1MucorZ6Kf5QnOUBeAQkDv0V_cnk6GPeI/edit?gid=0#gid=0):
  GEM's own summary-table spreadsheet.
- [GEM.Wiki: Bioenergy power stations](https://www.gem.wiki/Category:Bioenergy_power_stations): GEM's wiki
  background page.
- Related GEM trackers: [Global Wind Power Tracker](https://globalenergymonitor.org/projects/global-wind-power-tracker),
  [Global Solar Power Tracker](https://globalenergymonitor.org/projects/global-solar-power-tracker),
  [Global Nuclear Power Tracker](https://globalenergymonitor.org/projects/global-nuclear-power-tracker),
  [Global Geothermal Power Tracker](https://globalenergymonitor.org/projects/global-geothermal-power-tracker)
  and [Global Hydropower Tracker](https://globalenergymonitor.org/projects/global-hydropower-tracker).
"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(info: dict, tiles: dict, f: dict) -> None:
    rel = T["release"]
    url = f"{coll_url(ID)}/{ID}.parquet"
    recipe_md = "\n\n".join(
        f"### {i}. {t}\n\n{d}\n\n```sql\n{sql.format(url=url)}\n```" for i, (t, d, sql) in enumerate(RECIPES, 1)
    )
    mapping_rows = "\n".join(
        f"| bioenergy: {subtype} | {group} |" for subtype, group in FUEL_GROUP.items()
    )
    text = f"""# AGENTS.md: Bioenergy power units, GEM {rel}

Guidance for agents and scripts using the `{ID}` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[{T['tracker_name']}]({T['tracker_page']}).
Public files: `{url}` and `{coll_url(ID)}/{ID}.pmtiles`.

## What a row is

One row per **unit** of a bioenergy power project: {fmt(f['rows'])} rows at {fmt(f['locations'])} distinct
`gem_location_id`. A project with several units has several rows, often at the same point.
{fmt(f['multi_unit_locations'])} locations have more than one unit. Count projects with
`count(DISTINCT gem_location_id)`, and never sum `capacity_mw` across rows and call it a project total without
grouping (recipe 4).

## The fuel grouping: fuel_group, not fuel

GEM's `fuel` column holds a comma-separated list of "category: subtype" tokens
(e.g. `bioenergy: paper mill wastes, fossil gas: natural gas`), since GEM's own methodology states units can
cofire bioenergy alongside other fuel types. This release has {fmt(f['n_raw_fuel_values'])} distinct raw `fuel`
values, far too many for a legend, and {fmt(f['n_cofired'])} rows list more than one token.

`fuel_group` collapses this into {len(f['by_fuel_group'])} classes, built only from the `bioenergy:` subtypes a
row holds (non-bioenergy cofiring tokens, such as `coal:` or `fossil gas:`, never change the group). If a row's
bioenergy subtypes map to exactly one class, that is its `fuel_group`. If they span more than one class, the
row is `mixed bioenergy`. Counts this release: {fmt_counts(f['by_fuel_group'])}.

The exact subtype-to-class mapping (also in `tools/collections/build_bioenergy.py`, `FUEL_GROUP`):

| GEM fuel subtype | fuel_group |
|---|---|
{mapping_rows}

```sql
SELECT fuel_group, count(*) AS units
FROM read_parquet('{url}')
GROUP BY 1
ORDER BY 2 DESC;
```

## Join keys

- `gem_phase_id` (GEM `GEM phase ID`) is unique per row here.
- `gem_location_id` (GEM `GEM location ID`) identifies the whole project and repeats across its units.
  It is the same ID GEM uses across its other trackers, including
  [power-plants](../../energy-transition/power-plants/README.md) (GEM's Global Integrated Power Tracker), and
  the [Global Energy Ownership Tracker](../../finance-and-corporates/energy-ownership/README.md)'s asset sheets.
- `operator_s_gem_entity_id`, `owner_s_gem_entity_id` and `parent_s_gem_entity_id` hold company IDs of the form
  `E100002004103` in the [Global Energy Ownership Tracker](../../finance-and-corporates/energy-ownership/README.md)
  (its `Entity ID`). A cell can hold several IDs separated by `;`, with the share in brackets, so split before
  joining ({fmt(f['with_owner_ids'])} rows have owner IDs).
- `other_ids_location` lists cross-reference IDs from other systems (for example `REPD:`, `ANEEL:`, `ENTSO-E:`).
- `wiki_url` is the unit's GEM.wiki page.

## Quirks that give silently wrong answers

- **196 raw fuel strings; use `fuel_group` for any map or legend.** See the mapping above. `fuel` is kept
  verbatim for reference.
- **Status vocabulary** (lower case): {fmt_counts(f['by_status'])}. GEM infers `shelved - inferred 2 y` after
  2 years and `cancelled - inferred 4 y` after 4 years without updates. Cancelled, shelved and retired units
  are in the file, so filter on `status` before totalling capacity. Reference sum this release: operating
  capacity {fmt(f['cap_mw_operating'])} MW.
- **Location accuracy**: `location_accuracy` values this release: {fmt_counts(f['loc_accuracy'])}.
- **Start year is often missing.** {fmt(f['no_start'])} of {fmt(f['rows'])} rows have no `start_year`
  (range {int(f['start_min'])}-{int(f['start_max'])} where present); GEM does not give a start year for
  cancelled or shelved units. `start_era` buckets it for styling and mixes realised and planned starts.
- **State ownership is sparse and can exceed 100%.** `soe_status` is null for {fmt(f['no_soe'])} of
  {fmt(f['rows'])} rows (GEM states no classification); where known, counts are
  {fmt_counts(f['by_soe'])}. `pct_state_ownership` is populated for
  {fmt(f['with_state_pct'])} rows and can read slightly above 100 (max {f['state_owned_pct_max']} this release)
  from rounding of imputed shares. `pct_state_ownership_imputed`, `owner_share_imputed` and
  `parent_share_imputed` hold `Y` where any of the corresponding share rests on an imputed rather than reported
  percentage, and are null otherwise.
- **Conversion units.** `conversion_replacement` is non-null for {fmt(f['converted'])} rows, naming which fossil
  fuel a unit was or will be converted from (`coal to bioenergy conversion` and similar); null means no
  conversion is recorded. `unit_conversion_year` is the year of that conversion where GEM gives one.
- **Owner/operator/parent names are free text**, not GEM entity IDs; the matching `*_gem_entity_id` columns
  carry the IDs.
- **Research dates.** `date_last_researched` runs {f['last_researched'][0]} to {f['last_researched'][1]}; units
  are researched at different times.

## Columns

All {len(info['columns'])} columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`fuel_group`, `start_era`, `geometry` and `bbox`.

## Tested DuckDB queries
{recipe_md}

## Map styles

See `catalog/{ID}/styles/`: one MapLibre style per question (fuel group, status, capacity, start year and
state ownership). Each points at `pmtiles://../{ID}.pmtiles`. The tiles keep every point at every zoom (no
thinning) and carry only these attributes: {', '.join(TILE_PROPS)}.

## How this was built

`tools/collections/build_{ID}.py` reads the `Data` sheet of `{T['file']}` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, derives `fuel_group` from `Fuel`
and `start_era` from `Start Year`, builds point geometry, sorts by Hilbert curve with
`gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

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
