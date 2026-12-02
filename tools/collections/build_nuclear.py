#!/usr/bin/env python3
"""Build the `nuclear` collection end to end.

    python tools/collections/build_nuclear.py

Reads staging/raw/<workbook>/Data.parquet (+ About.parquet for GEM's own
variable definitions), and writes:

  staging/publish/nuclear/nuclear.parquet   GeoParquet 1.1
  staging/publish/nuclear/nuclear.pmtiles   tylertoo tiles
  catalog/nuclear/{collection.json,README.md,AGENTS.md,thumbnail.png}
  catalog/nuclear/styles/*.json

Nothing quoted in the docs is hard-coded: counts, dates and distributions are
computed here, release and file names come from tools/sources.json.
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
    CATALOG, PUBLIC_BASE, PUBLISH, RAW, raw_dir, snake, tracker, write_collection, write_readme,
)

ID = "nuclear"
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
YEAR_COLS = ("Start Year", "Retirement Year", "Cancellation Year")
FLAGS = ("Data Center PPA",)

# Reactor Type (18 raw GEM values) grouped into 6 legend-ready classes. Kept
# here, not hidden in a lambda, so AGENTS.md can quote the exact mapping.
REACTOR_GROUPS: dict[str, list[str]] = {
    "light water reactor": [
        "pressurized water reactor", "boiling water reactor", "advanced boiling water reactor",
    ],
    "heavy water reactor": [
        "pressurized heavy water reactor", "heavy water gas-cooled reactor",
        "heavy water light water reactor", "steam-generating heavy water reactor",
    ],
    "gas-cooled reactor": ["gas-cooled reactor", "high temperature gas reactor"],
    "small modular reactor": ["small modular reactor", "microreactor"],
    "other advanced design": [
        "light water graphite reactor", "fast breeder reactor", "liquid-metal-cooled fast reactor",
        "fast neutron reactor", "molten salt reactor", "fusion",
    ],
    "unknown": ["unknown"],
}

# What the mirror adds to GEM's own definition of a column. Never a new meaning.
ADDENDA = {
    "GEM location ID": "Join key to the Global Energy Ownership Tracker's asset-level sheets and to other GEM trackers that share a location.",
    "GEM unit ID": "Unique per row of this collection.",
    "Reactor Type": "18 distinct values in this release. The derived reactor_group column groups them into 6 classes for the map legend; see AGENTS.md for the exact mapping and why.",
    "Data Center PPA": "Stored as integer 1 where GEM flags the unit; null means not flagged (GEM's column is blank), not that GEM confirmed no data center PPA.",
    "Planned Retirement": "'Y' means Retirement Year is a planned future date for a unit still operating; 'N' means the unit has already retired and Retirement Year is the actual year it happened; null where GEM gives no Retirement Year at all.",
    "Capacity (MW)": "The canonical capacity column for this collection; use it for styling, sizing and totals. Reference Net Capacity (MW), Design Net Capacity (MW) and Thermal Capacity (MWt) are separate, narrower GEM figures, not alternate units of this one; see AGENTS.md.",
}
YEAR_NOTE = "Stored as integer (a year); GEM stores whole-number years."

DERIVED = [
    ("reactor_group", "string",
     "Derived. Reactor Type (18 GEM values) grouped into 6 classes for a readable map legend: "
     "'light water reactor' (pressurized water reactor, boiling water reactor, advanced boiling "
     "water reactor), 'heavy water reactor' (pressurized heavy water reactor, heavy water "
     "gas-cooled reactor, heavy water light water reactor, steam-generating heavy water reactor), "
     "'gas-cooled reactor' (gas-cooled reactor, high temperature gas reactor), 'small modular "
     "reactor' (small modular reactor, microreactor), 'other advanced design' (light water "
     "graphite reactor, fast breeder reactor, liquid-metal-cooled fast reactor, fast neutron "
     "reactor, molten salt reactor, fusion), and 'unknown' (GEM's own 'unknown' value). Source "
     'column: "Reactor Type".'),
    ("start_era", "string",
     "Derived. Start Year grouped into: before 1990, 1990-1999, 2000-2009, 2010-2019, 2020-2029, "
     "2030 or later, and 'no start year' where Start Year is null (announced, cancelled or "
     'shelved units mostly have none). Source column: "Start Year".'),
]


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


def gem_dictionary() -> dict[str, tuple[str, str, str]]:
    """GEM 'Column Name' -> (units, definition, notes), from the About sheet's Columns block."""
    rows = duckdb.connect().sql(f"select * from '{RAW_ABOUT}'").fetchall()
    start = next(i for i, r in enumerate(rows) if r[0] == "Columns")
    out = {}
    for r in rows[start + 2:]:
        if r[0] is None:
            break
        out[r[0].strip()] = ((r[1] or "").strip(), (r[2] or "").strip(), (r[3] or "").strip())
    return out


def gem_status_defs() -> list[tuple[str, str]]:
    """The per-value Status definitions GEM gives before the Columns block."""
    rows = duckdb.connect().sql(f"select * from '{RAW_ABOUT}'").fetchall()
    return [(r[1].strip(), r[2].strip()) for r in rows if r[0] == "Status" and r[1] and r[2]]


def gem_notice() -> str:
    """The CC BY 4.0 copyright line, quoted verbatim from the About sheet."""
    rows = [r[0] for r in duckdb.connect().sql(f"select * from '{RAW_ABOUT}'").fetchall() if r[0]]
    return next(t for t in rows if t.startswith("Copyright") and "Attribution 4.0" in t).strip()


def build_parquet() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    src = RAW_SHEET.as_posix()
    raw_cols = con.execute(f"DESCRIBE SELECT * FROM '{src}'").fetchall()
    dic = gem_dictionary()
    status_defs = gem_status_defs()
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
        if header == "Status":
            vals = "; ".join(f"{v} ({m.rstrip('.')})" for v, m in status_defs)
            desc = f"GEM's development status for the unit. Values in this release: {vals}."
        else:
            units, definition, notes = dic.get(header, ("", "", ""))
            desc = definition.rstrip(".") + "." if definition else "GEM's About sheet does not define this column."
            if units:
                desc += f" Units: {units}."
            if notes:
                desc += f" {notes.rstrip('.')}."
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
            add(f"CASE WHEN {q} = 'Y' THEN 1 ELSE NULL END", name, "int32", desc)
        elif dtype == "DOUBLE":
            add(q, name, "float64", desc)
        else:
            add(q, name, "string", desc)

    # Derived legend-grouping columns (see DERIVED for descriptions).
    def in_list(col_sql, values):
        quoted = ", ".join("'" + v.replace("'", "''") + "'" for v in values)
        return f"{col_sql} IN ({quoted})"

    group_case = "CASE "
    for grp, values in REACTOR_GROUPS.items():
        group_case += f"WHEN {in_list(chr(34) + 'Reactor Type' + chr(34), values)} THEN '{grp}' "
    group_case += "ELSE 'unknown' END"

    sy = 'try_cast("Start Year" AS INTEGER)'
    derived_sql = {
        "reactor_group": group_case,
        "start_era": (
            f"CASE WHEN {sy} IS NULL THEN 'no start year' WHEN {sy} < 1990 THEN 'before 1990' "
            f"WHEN {sy} < 2000 THEN '1990-1999' WHEN {sy} < 2010 THEN '2000-2009' "
            f"WHEN {sy} < 2020 THEN '2010-2019' WHEN {sy} < 2030 THEN '2020-2029' ELSE '2030 or later' END"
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


# ---------------------------------------------------------------------------
# Part 2: PMTiles
# ---------------------------------------------------------------------------
TILE_PROPS = [
    "project_name", "unit_name", "country_area", "status", "reactor_type", "reactor_group",
    "capacity_mw", "start_year", "start_era", "retirement_year", "planned_retirement",
    "gem_location_id", "gem_unit_id", "wiki_url",
]


def tile_command() -> list[str]:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN / "tylertoo"), "tiles", str(PARQUET), str(PMTILES),
        "--layer-name", ID, "--max-zoom", "auto:12",
        # ~1,800 units: keep every point at every zoom, bigger reactors win any ties
        "--no-density-drop", "--point-thinning", "0",
        "--sort-key", "capacity_mw", "--sort-direction", "desc",
        "--feature-order", "capacity_mw:desc",
        "--name", "GEM nuclear power units",
        "--description", f"{T['tracker_name']}, {T['release']} release, one point per reactor unit",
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
STROKE = "#3a0d16"
CAP = ["coalesce", ["get", "capacity_mw"], 500]


def cap_radius(z_small_mid_big):
    """Radius in px that grows with zoom and, within each zoom, with capacity (MW)."""
    out = ["interpolate", ["linear"], ["zoom"]]
    for z, (lo, mid, hi) in z_small_mid_big:
        out += [z, ["interpolate", ["linear"], CAP, 0, lo, 500, mid, 1500, hi]]
    return out


RADIUS_CAP = cap_radius([(1, (1.2, 2.0, 3.2)), (5, (2.5, 4.0, 6.5)), (9, (4.0, 6.5, 10.0))])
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


def match(field, pairs, fallback="#e8e3e6"):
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
    "operating": "#0f9d58", "construction": "#f4511e", "pre-construction": "#1565c0",
    "announced": "#6a3d9a", "shelved": "#78909c", "shelved - inferred 2 y": "#b0bec5",
    "cancelled": "#c62828", "cancelled - inferred 4 y": "#ef9a9a", "retired": "#4e342e",
    "mothballed": "#8d6e63",
}
REACTOR_GROUP_COLORS = {
    "light water reactor": "#283593", "heavy water reactor": "#00838f",
    "gas-cooled reactor": "#6d4c41", "small modular reactor": "#00bfa5",
    "other advanced design": "#8e24aa", "unknown": "#9e9e9e",
}
ERA_COLORS = [("before 1990", "#1a2a6c"), ("1990-1999", "#2f7a7a"), ("2000-2009", "#4a9d8f"),
              ("2010-2019", "#8fc1a9"), ("2020-2029", "#f2a65a"), ("2030 or later", "#e8604c"),
              ("no start year", "#c9c9c9")]
# Crimson-and-rose sequential ramp assigned to this collection, kept distinct from
# coal-mines' Reds ramp and every other sibling palette (checked against
# `grep -ho "#[0-9a-fA-F]\{6\}" catalog/*/styles/*.json`).
CAP_BANDS = [(0, "#fde6ea"), (300, "#f3a8b8"), (600, "#e8839a"), (900, "#e05c7a"),
             (1200, "#b02246"), (1500, "#6b0f26")]
# Cool blue-to-grey sequential ramp for retirement year: visually distinct from the
# capacity ramp above so the two sequential legends are never confused.
RETIREMENT_BANDS = [(0, "#0d3b66"), (1990, "#1d6fa5"), (2000, "#3f9bc4"), (2010, "#7fc6e0"),
                     (2020, "#b8e2ee"), (2030, "#e0f4f9")]

STYLES = [
    {"file": "status.json", "default": True,
     "title": "Development status",
     "description": "Colour is GEM's status for each unit: operating, construction, pre-construction, announced, shelved, cancelled, retired or mothballed; faded colours mark the inferred shelved and cancelled classes. Size follows capacity in MW."},
    {"file": "reactor-type.json", "default": False,
     "title": "Reactor type",
     "description": "Colour is the unit's reactor type grouped into 6 classes: light water, heavy water, gas-cooled, small modular, other advanced design, and unknown. See AGENTS.md for the exact grouping of GEM's 18 reactor type values."},
    {"file": "capacity.json", "default": False,
     "title": "Capacity (MW)",
     "description": "Darker, larger rose-to-crimson dots are bigger units on GEM's Capacity (MW) scale."},
    {"file": "start-era.json", "default": False,
     "title": "Start year",
     "description": "Dark-to-light colour runs from units that started before 1990 to those planned for 2030 or later; grey dots have no start year (mostly announced, cancelled or shelved units)."},
    {"file": "retirement-year.json", "default": False,
     "title": "Retirement year",
     "description": "Blue-to-pale dots are units with a Retirement Year, darkest for the earliest retirements and palest for retirements planned 2030 or later; grey dots have no Retirement Year (most units still operating or not yet built)."},
]


def write_styles() -> None:
    sd = CDIR / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    out = {}
    out["status.json"] = style("Nuclear units by development status", [circle(
        "units", match("status", [(s, STATUS_COLORS[s]) for s in STATUS_ORDER]),
        opacity=0.85, sort=rank_sort(STATUS_ORDER))])
    out["reactor-type.json"] = style("Nuclear units by reactor type", [circle(
        "units", match("reactor_group", list(REACTOR_GROUP_COLORS.items())), opacity=0.85)])
    cap_expr = ["step", ["get", "capacity_mw"], CAP_BANDS[0][1]]
    for edge, col in CAP_BANDS[1:]:
        cap_expr += [edge, col]
    out["capacity.json"] = style("Nuclear units by capacity (MW)", [circle("units", cap_expr, opacity=0.88)])
    out["start-era.json"] = style("Nuclear units by start year", [circle(
        "units", match("start_era", ERA_COLORS), opacity=0.85)])
    has_ret = ["has", "retirement_year"]
    ret_expr = ["step", ["get", "retirement_year"], RETIREMENT_BANDS[0][1]]
    for edge, col in RETIREMENT_BANDS[1:]:
        ret_expr += [edge, col]
    out["retirement-year.json"] = style("Nuclear units by retirement year", [
        circle("no-retirement", "#cfd8dc", radius=["interpolate", ["linear"], ["zoom"], 1, 1.0, 5, 2.0, 9, 3.5],
               opacity=0.55, stroke_w=0.3, stroke_op=0.5, flt=["!", has_ret]),
        circle("units", ret_expr, opacity=0.88, flt=has_ret)])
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
    f["by_group"] = dict(q(con, f"SELECT reactor_group, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["n_reactor_types"] = q(con, f"SELECT count(DISTINCT reactor_type) FROM '{p}'")[0][0]
    f["bbox"] = list(q(con, f"SELECT min(bbox.xmin),min(bbox.ymin),max(bbox.xmax),max(bbox.ymax) FROM '{p}'")[0])
    f["cap_median"], f["cap_max"], f["cap_min"] = q(con, f"SELECT median(capacity_mw), max(capacity_mw), min(capacity_mw) FROM '{p}'")[0]
    f["cap_mw_operating"] = int(q(con, f"SELECT round(sum(capacity_mw)) FROM '{p}' WHERE status='operating'")[0][0])
    f["multi_unit_locations"] = q(con, f"SELECT count(*) FROM (SELECT gem_location_id FROM '{p}' GROUP BY 1 HAVING count(*)>1)")[0][0]
    f["accuracy_values"] = [r[0] for r in q(con, f"SELECT DISTINCT location_accuracy FROM '{p}' WHERE location_accuracy IS NOT NULL ORDER BY 1")]
    f["approx"] = q(con, f"SELECT count(*) FROM '{p}' WHERE location_accuracy = 'approximate'")[0][0]
    f["exact"] = q(con, f"SELECT count(*) FROM '{p}' WHERE location_accuracy = 'exact'")[0][0]
    f["no_start"] = q(con, f"SELECT count(*) FROM '{p}' WHERE start_year IS NULL")[0][0]
    f["start_min"], f["start_max"] = q(con, f"SELECT min(start_year), max(start_year) FROM '{p}'")[0]
    f["no_retirement"] = q(con, f"SELECT count(*) FROM '{p}' WHERE retirement_year IS NULL")[0][0]
    f["retirement_min"], f["retirement_max"] = q(con, f"SELECT min(retirement_year), max(retirement_year) FROM '{p}'")[0]
    f["retired_with_year"] = q(con, f"SELECT count(*) FROM '{p}' WHERE status='retired' AND retirement_year IS NOT NULL")[0][0]
    f["retired_total"] = q(con, f"SELECT count(*) FROM '{p}' WHERE status='retired'")[0][0]
    f["planned_future_retirement"] = q(con, f"SELECT count(*) FROM '{p}' WHERE planned_retirement = 'Y'")[0][0]
    f["ref_net_cap_n"] = q(con, f"SELECT count(reference_net_capacity_mw) FROM '{p}'")[0][0]
    f["design_net_cap_n"] = q(con, f"SELECT count(design_net_capacity_mw) FROM '{p}'")[0][0]
    f["thermal_cap_n"] = q(con, f"SELECT count(thermal_capacity_mwt) FROM '{p}'")[0][0]
    f["data_center_ppa"] = q(con, f"SELECT count(*) FROM '{p}' WHERE data_center_ppa = 1")[0][0]
    f["top_countries"] = q(con, f"SELECT country_area, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3")
    f["with_owner"] = q(con, f"SELECT count(*) FROM '{p}' WHERE owner IS NOT NULL")[0][0]
    f["smr_rows"] = q(con, f"SELECT count(*) FROM '{p}' WHERE reactor_group = 'small modular reactor'")[0][0]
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
KEYWORDS = ["nuclear power", "nuclear reactor", "reactor", "nuclear energy", "small modular reactor",
            "SMR", "power plant", "energy infrastructure", "Global Energy Monitor",
            "Global Nuclear Power Tracker"]

RECIPES = [
    ("Operating capacity by country",
     "Sum nameplate capacity of operating units by country.",
     """SELECT country_area, count(*) AS units, round(sum(capacity_mw)) AS operating_mw
FROM read_parquet('{url}')
WHERE status = 'operating'
GROUP BY country_area
ORDER BY operating_mw DESC
LIMIT 10;"""),
    ("Units by status and reactor type group",
     "Cross-tabulate GEM's status against the derived reactor_group legend field.",
     """SELECT status, reactor_group, count(*) AS units
FROM read_parquet('{url}')
GROUP BY ALL
ORDER BY status, units DESC;"""),
    ("Plants rather than units",
     "One row is a unit (one reactor). Roll up to the plant with gem_location_id.",
     """SELECT gem_location_id,
       any_value(project_name) AS plant,
       any_value(country_area) AS country,
       count(*) AS units,
       sum(capacity_mw) AS total_mw
FROM read_parquet('{url}')
WHERE status = 'operating'
GROUP BY gem_location_id
ORDER BY total_mw DESC
LIMIT 10;"""),
    ("Small modular reactors by status",
     "Filter the derived reactor_group field for the small modular reactor and microreactor group.",
     """SELECT status, count(*) AS units, round(sum(capacity_mw)) AS mw
FROM read_parquet('{url}')
WHERE reactor_group = 'small modular reactor'
GROUP BY status
ORDER BY units DESC;"""),
    ("Units retiring in the next decade",
     "Operating units with a planned Retirement Year, soonest first.",
     """SELECT project_name, unit_name, country_area, retirement_year, capacity_mw
FROM read_parquet('{url}')
WHERE planned_retirement = 'Y' AND retirement_year IS NOT NULL
ORDER BY retirement_year
LIMIT 15;"""),
    ("Bounding-box filter with the bbox covering column (Western Europe)",
     "Filter on the bbox covering column so DuckDB can skip row groups, with no spatial extension needed.",
     """SELECT project_name, unit_name, status, capacity_mw
FROM read_parquet('{url}')
WHERE bbox.xmin > -5 AND bbox.xmax < 16
  AND bbox.ymin > 42 AND bbox.ymax < 55
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;"""),
    ("Units within 100 km of a point (needs spatial)",
     "Great-circle distance query using the spatial extension.",
     """INSTALL spatial; LOAD spatial;
SELECT project_name, unit_name, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(-87.65, 41.85)) / 1000) AS km_from_chicago
FROM read_parquet('{url}')
WHERE bbox.xmin BETWEEN -90 AND -85 AND bbox.ymin BETWEEN 40 AND 44
  AND ST_Distance_Sphere(geometry, ST_Point(-87.65, 41.85)) < 100000
ORDER BY km_from_chicago
LIMIT 10;"""),
]


def write_docs(info: dict, tiles: dict, f: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    status_txt = fmt_counts(f["by_status"])
    cap_note = gem_dictionary().get("Capacity (MW)", ("", "", ""))[2]
    desc = (
        f"{f['rows']:,} nuclear reactor units from the [Global Nuclear Power Tracker]({tpage}) of "
        f"[Global Energy Monitor](https://globalenergymonitor.org/), {rel} release, in {f['countries']} "
        f"countries and areas, at {f['locations']:,} plant locations. Each row is one reactor unit with "
        f"GEM's status ({status_txt}), reactor type, capacity in MW, start, retirement and cancellation "
        f"years, owners and operators, at GEM's own coordinates. GEM's own About sheet states "
        f'"{cap_note}" for the unit capacity column: every nuclear unit GEM identifies is in scope, '
        f"regardless of size. GEM also publishes these same units, alongside every other generating "
        f"technology, in its Global Integrated Power Tracker. "
        f"Read [AGENTS.md](AGENTS.md) before querying, especially the notes on reactor type grouping, "
        f"the three capacity columns and retirement year. Licensed CC BY 4.0; cite Global Energy Monitor."
    )
    write_collection(
        collection_id=ID,
        title=f"Nuclear power units: Global Nuclear Power Tracker, {rel}",
        description=desc, keywords=KEYWORDS, bbox=f["bbox"], release_date=T["release_date"],
        row_count=f["rows"], columns=info["columns"],
        data_path=PARQUET, data_title=f"Nuclear power units, GeoParquet ({rel})",
        pmtiles_path=PMTILES, pmtiles_title=f"Nuclear power units, PMTiles ({rel})",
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
    a["data"]["description"] = ("GeoParquet 1.1, one point per nuclear reactor unit with every GEM column, "
                                "snake_case names, a bbox covering column, zstd compression, Hilbert order.")
    a["pmtiles"]["description"] = ("Vector tiles of the same points, layer 'nuclear', with only the attributes "
                                   "the styles and popups need; the GeoParquet holds all columns.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "World map of the default style: nuclear power units coloured by development status."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(f: dict) -> None:
    rel = T["release"]
    tpage = T["tracker_page"]
    cap_note = gem_dictionary().get("Capacity (MW)", ("", "", ""))[2]
    t1, t2, t3 = f["top_countries"]
    body = f"""
Where are nuclear reactors operating, being built, planned, retired or abandoned? This collection holds every
reactor unit in Global Energy Monitor's {rel} release of the Global Nuclear Power Tracker: {f['rows']:,} units
at {f['locations']:,} plant locations in {f['countries']} countries and areas. Countries with the most units are
{t1[0]} ({fmt(t1[1])}), {t2[0]} ({fmt(t2[1])}) and {t3[0]} ({fmt(t3[1])}). Status counts: {fmt_counts(f['by_status'])}.

The [Global Nuclear Power Tracker]({tpage}) is Global Energy Monitor's worldwide dataset of nuclear power
facilities, documenting status, technology type, location, construction start date, owners and operators. GEM's
own About sheet states "{cap_note}" for the unit capacity column: every nuclear unit GEM identifies is in scope,
regardless of size, unlike some sibling GEM trackers (the Global Wind Power Tracker's facility-level data, for
example, starts at 10 MW and above). GEM also publishes these same reactor units, alongside every other
generating technology, in its Global Integrated Power Tracker; see
[power-plants](../../energy-transition/power-plants/README.md) if you want nuclear beside coal, gas, solar,
wind, hydropower, geothermal and bioenergy in one table, and use this collection for the richer nuclear-only
columns below and in [AGENTS.md](AGENTS.md).

**A row is one reactor unit**, not one plant. Units at the same plant share `gem_location_id`; `gem_unit_id` is
unique per row; {f['multi_unit_locations']:,} plant locations have more than one unit. Geometry is a Point in
OGC:CRS84 (longitude, latitude), built from GEM's Latitude and Longitude. Those two columns are not kept in the
file.

**Reactor Type has 18 GEM values**, too many for a readable legend, so the derived `reactor_group` column groups
them into 6 classes: {fmt_counts(f['by_group'])}. See [AGENTS.md](AGENTS.md) for the exact grouping and why.

Caveats worth knowing before you map or sum anything:

- **Three capacity columns exist; only `capacity_mw` is the one to style or sum by.** `reference_net_capacity_mw`
  ({fmt(f['ref_net_cap_n'])} rows), `design_net_capacity_mw` ({fmt(f['design_net_cap_n'])} rows) and
  `thermal_capacity_mwt` ({fmt(f['thermal_cap_n'])} rows) are separate, narrower GEM figures, not alternate units
  of `capacity_mw` (median {f['cap_median']:.1f}, max {f['cap_max']:,.0f} MW, all {fmt(f['rows'])} rows populated).
- **Cancelled, shelved and retired units are included** (status counts above); filter on `status` before totalling
  capacity. Reference sum this release: operating capacity {fmt(f['cap_mw_operating'])} MW.
- **Retirement Year covers both the past and the future.** {fmt(f['retired_total'])} units are already retired
  (all carry a Retirement Year) and {fmt(f['planned_future_retirement'])} operating units carry a *planned*
  future Retirement Year (`planned_retirement = 'Y'`); {fmt(f['no_retirement'])} rows have no Retirement Year at
  all.
- **Locations are partly approximate**: {fmt(f['approx'])} of {fmt(f['rows'])} rows are `approximate`
  (`location_accuracy` values: `{'`, `'.join(f['accuracy_values'])}`).
- `data_center_ppa` holds 1 where GEM flags a unit as tied to a data-center power purchase agreement
  ({fmt(f['data_center_ppa'])} rows) and is null otherwise.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## Related collections in this catalog

- [Geothermal](../geothermal/README.md), [Bioenergy](../bioenergy/README.md), [Solar](../solar/README.md),
  [Wind](../wind/README.md) and [Hydropower](../hydropower/README.md): the other Renewables and Other Power
  trackers.
- [Power plants](../../energy-transition/power-plants/README.md): GEM's Global Integrated Power Tracker, which
  includes these same nuclear units alongside every other generating technology in one table.
- [Energy ownership](../../finance-and-corporates/energy-ownership/README.md): GEM's Global Energy Ownership
  Tracker, joinable by `gem_location_id` and by owner and operator entity IDs on other GEM trackers.

## More from GEM

- [Global Nuclear Power Tracker]({tpage}): GEM's source page, with its interactive map and download form.
- [Renewables and Other Power](https://globalenergymonitor.org/renewables-and-other-power): GEM's theme page
  for all six wind, solar, hydropower, geothermal, bioenergy and nuclear trackers.
- [Nuclear Power Capacity by Country/Area](https://docs.google.com/spreadsheets/d/1MOMXCpGhcgbAB7IwDHZ-h4fUld6kii2PPyauNzQyjmo/edit?usp=sharing):
  GEM's own summary-table spreadsheet.
- [GEM.Wiki: Nuclear power plants](https://www.gem.wiki/Category:Nuclear_power_plants) and
  [Nuclear capacity definitions](https://www.gem.wiki/Nuclear_capacity_definitions): GEM's wiki background pages.
- Related GEM trackers: [Global Wind Power Tracker](https://globalenergymonitor.org/projects/global-wind-power-tracker),
  [Global Hydropower Tracker](https://globalenergymonitor.org/projects/global-hydropower-tracker),
  [Global Solar Power Tracker](https://globalenergymonitor.org/projects/global-solar-power-tracker) and
  [Global Bioenergy Power Tracker](https://globalenergymonitor.org/projects/global-bioenergy-power-tracker).
"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(info: dict, tiles: dict, f: dict) -> None:
    rel = T["release"]
    url = f"{coll_url(ID)}/{ID}.parquet"
    recipe_md = "\n\n".join(
        f"### {i}. {t}\n\n{d}\n\n```sql\n{sql.format(url=url)}\n```" for i, (t, d, sql) in enumerate(RECIPES, 1)
    )
    group_lines = "\n".join(
        f"- `{grp}`: {', '.join(vals)}." for grp, vals in REACTOR_GROUPS.items()
    )
    notice = gem_notice()
    text = f"""# AGENTS.md: Nuclear power units, GEM {rel}

Guidance for agents and scripts using the `{ID}` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[{T['tracker_name']}]({T['tracker_page']}).
Public files: `{url}` and `{coll_url(ID)}/{ID}.pmtiles`.

License, quoted verbatim from this release's About sheet:

{quote(notice)}

## What a row is

One row per **reactor unit**: {fmt(f['rows'])} rows at {fmt(f['locations'])} distinct `gem_location_id` (a
plant). A plant with several units has several rows, often at the same point; {fmt(f['multi_unit_locations'])}
plant locations have more than one unit. Count plants with `count(DISTINCT gem_location_id)`, and never sum
`capacity_mw` across rows and call it a plant total without grouping (recipe 3).

## Why reactor_group exists

`reactor_type` has {fmt(f['n_reactor_types'])} distinct values in this release, GEM's own classification "by
coolant and moderator material". That is too many classes for a readable map legend, so `reactor_group` buckets
them into 6 classes, by physical similarity rather than by frequency:

{group_lines}

`reactor_group` is derived, not a GEM column. It never changes a `reactor_type` value, only adds a grouping next
to it. Counts this release: {fmt_counts(f['by_group'])}.

## Join keys

- `gem_unit_id` (GEM `GEM unit ID`) is unique per row here.
- `gem_location_id` (GEM `GEM location ID`) identifies the whole plant and repeats across its units. It is the
  same ID GEM uses across its other trackers, including
  [power-plants](../../energy-transition/power-plants/README.md) (GEM's Global Integrated Power Tracker), and
  the [Global Energy Ownership Tracker](../../finance-and-corporates/energy-ownership/README.md)'s asset sheets.
- `wiki_url` is the unit's GEM.wiki page.

## Quirks that give silently wrong answers

- **Three capacity columns, one canonical.** `capacity_mw` ("Nameplate capacity, or best available data") is the
  column to style, size or sum by. `reference_net_capacity_mw` ({fmt(f['ref_net_cap_n'])} of {fmt(f['rows'])} rows),
  `design_net_capacity_mw` ({fmt(f['design_net_cap_n'])} rows) and `thermal_capacity_mwt` ({fmt(f['thermal_cap_n'])}
  rows, in MWt, a thermal not electrical figure) are separate GEM measurements, not alternate units of
  `capacity_mw`; do not substitute one for another.
- **Status vocabulary**: {fmt_counts(f['by_status'])}. GEM infers `shelved - inferred 2 y` after 2 years and
  `cancelled - inferred 4 y` after 4 years without updates. Cancelled, shelved and retired units are in the file,
  so filter on `status` before totalling capacity. Reference sum this release: operating capacity
  {fmt(f['cap_mw_operating'])} MW.
- **Retirement Year is past and future.** All {fmt(f['retired_total'])} `retired` units carry an (actual)
  Retirement Year. {fmt(f['planned_future_retirement'])} `operating` units also carry a Retirement Year marked
  `planned_retirement = 'Y'`, a planned future date, not a retirement that already happened. Check
  `planned_retirement` before treating a Retirement Year as history. {fmt(f['no_retirement'])} rows have no
  Retirement Year at all (range where present: {int(f['retirement_min'])}-{int(f['retirement_max'])}).
- **Start Year is often missing.** {fmt(f['no_start'])} of {fmt(f['rows'])} rows have no `start_year` (range
  {int(f['start_min'])}-{int(f['start_max'])} where present); announced, cancelled and shelved units mostly have
  none. `start_era` buckets it for styling and mixes realised and planned starts.
- **Many lifecycle dates are free text, not plain years**, unlike `start_year`/`retirement_year`/
  `cancellation_year`: `construction_start_date`, `first_criticality_date`, `first_grid_connection` and
  `commercial_operation_date` are `yyyy-mm-dd` strings when GEM has the date, but at least one release holds a
  bare `yyyy` in `commercial_operation_date`. Parse defensively; do not assume a fixed-width format.
- **Flags are 1 or null.** `data_center_ppa` holds integer 1 where GEM flags the unit and null otherwise; null is
  "not flagged", not "no" ({fmt(f['data_center_ppa'])} rows flag a data center PPA).
- **Owner/operator pack ownership share into text.** `owner` and `operator` can hold several companies with a
  percentage in square brackets (e.g. `CompanyA [60%]; CompanyB [40%]`); {fmt(f['with_owner'])} rows have an
  `owner` value. There is no owner GEM entity ID column on this sheet, so joining to the
  [Global Energy Ownership Tracker](../../finance-and-corporates/energy-ownership/README.md) by name only is
  name-matching, not an ID join.
- **Location accuracy**: `{'`, `'.join(f['accuracy_values'])}` ({fmt(f['exact'])} exact, {fmt(f['approx'])}
  approximate); no casing duplicate in this release, unlike some sibling trackers.

## Columns

All {len(info['columns'])} columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`reactor_group`, `start_era`, `geometry` and `bbox`.

## Tested DuckDB queries
{recipe_md}

## Map styles

See `catalog/{ID}/styles/`: one MapLibre style per question (status, reactor type group, capacity, start year and
retirement year). Each points at `pmtiles://../{ID}.pmtiles`. The tiles keep every point at every zoom (no
thinning) and carry only these attributes: {', '.join(TILE_PROPS)}.

## How this was built

`tools/collections/build_{ID}.py` reads the `Data` sheet of `{T['file']}` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, derives `reactor_group` and
`start_era`, builds point geometry, sorts by Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1,
zstd) and tiles with:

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
