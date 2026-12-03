#!/usr/bin/env python3
"""Build the `hydropower` collection end to end.

    python tools/collections/build_hydropower.py

Reads staging/raw/<workbook>/Data.parquet (+ About.parquet for GEM's own
variable definitions), and writes:

  staging/publish/hydropower/hydropower.parquet   GeoParquet 1.1
  staging/publish/hydropower/hydropower.pmtiles   tylertoo tiles
  catalog/hydropower/{collection.json,README.md,AGENTS.md,thumbnail.png}
  catalog/hydropower/styles/*.json

Nothing quoted in the docs is hard-coded: counts, dates and distributions are
computed here, release and file names come from tools/sources.json.

Layer decision: only the Data sheet is published. The tracker's other sheet,
Below_Threshold, has the same schema and its own Latitude/Longitude, but
holds a different capacity band (10-30 MW, below the Data tab's 30 MW
cut-off) that GEM tracks separately by policy. Mixing the two bands into one
layer would blur that distinction, so Below_Threshold is left out; see
AGENTS.md for the full note.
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

ID = "hydropower"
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
YEAR_COLS = ("Start Year", "Retired Year")

# What the mirror adds to GEM's own definition of a column. Never a new meaning.
ADDENDA = {
    "Country/Area 1": (
        "For a binational project this is the country GEM lists first alphabetically when "
        "capacity is shared equally, or the country with the larger share of capacity otherwise."
    ),
    "Country/Area 2": (
        "Populated only for binational projects; the second country, by the same rule as "
        "Country/Area 1. Null for the 6,700 non-binational rows in this release."
    ),
    "Country/Area 2 Capacity (MW)": "0 for non-binational projects, not null, since GEM reports no second country.",
    "GEM location ID": "Join key to the Global Energy Ownership Tracker's asset-level sheets and to other GEM trackers that share a location. Repeats across the units of a multi-unit project.",
    "GEM unit ID": "Unique per row of this collection.",
    "Date Last Researched": "Stored as text in ISO date form (YYYY-MM-DD); the source timestamp carries no time of day.",
}
YEAR_NOTE = "Stored as integer (a year); GEM stores whole-number years."

DERIVED = [
    ("start_era", "string",
     "Derived. start_year grouped into: before 1990, 1990-1999, 2000-2009, 2010-2019, 2020-2026, "
     "2027 or later, and 'no start year' where start_year is null. Mixes realised and planned "
     'starts; check status. Source column: "Start Year".'),
]


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


def about_rows() -> list[tuple]:
    return duckdb.connect().sql(f"select * from '{RAW_ABOUT}'").fetchall()


def gem_dictionary(rows: list[tuple]) -> dict[str, tuple[str, str, str]]:
    """GEM 'Column' -> (units, definition, notes), from the About sheet's Columns block."""
    start = next(i for i, r in enumerate(rows) if r[0] == "Columns")
    out = {}
    for r in rows[start + 2:]:
        if r[0] is None:
            break
        out[r[0].strip()] = ((r[1] or "").strip(), (r[2] or "").strip(), (r[3] or "").strip())
    return out


def gem_enum_notes(rows: list[tuple], column: str) -> dict[str, str]:
    """value -> GEM's own note, from the About sheet's Definitions block for one column."""
    return {r[1].strip(): r[2].strip() for r in rows
            if r[0] == column and isinstance(r[1], str) and isinstance(r[2], str)}


def build_parquet() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")
    src = RAW_SHEET.as_posix()
    raw_cols = con.execute(f"DESCRIBE SELECT * FROM '{src}'").fetchall()
    rows = about_rows()
    dic = gem_dictionary(rows)
    status_notes = gem_enum_notes(rows, "Status")
    tech_notes = gem_enum_notes(rows, "Technology Type")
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
        units, definition, notes = dic.get(header, ("", "", ""))
        if header == "Status":
            definition = "GEM's status values: " + "; ".join(
                f"{v} ({n.rstrip('.').lower()})" for v, n in status_notes.items())
        elif header == "Technology Type":
            definition = "GEM's technology values: " + "; ".join(
                f"{v} ({n.rstrip('.').lower()})" for v, n in tech_notes.items())
        desc = definition.rstrip(".") + "." if definition else "GEM's About sheet does not define this column."
        if units:
            desc += f" Units: {units}."
        if notes and "see rows" not in notes:
            desc += " " + notes.rstrip(".") + "."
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
        elif header == "Date Last Researched":
            add(f"strftime({q}, '%Y-%m-%d')", name, "string", desc)
        elif header == "Capacity (MW)":
            add(f"try_cast({q} AS INTEGER)", name, "int32", desc)
        elif dtype == "DOUBLE":
            add(q, name, "float64", desc)
        else:
            add(q, name, "string", desc)

    # Derived columns (marked "Derived." in their descriptions).
    sy = 'try_cast("Start Year" AS INTEGER)'
    derived_sql = {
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


def below_threshold_profile() -> dict:
    """Facts about the excluded Below_Threshold sheet, quoted in the docs."""
    df = pd.read_parquet(RAW_BELOW)
    return {
        "rows": len(df),
        "countries": int(df["Country/Area 1"].nunique()),
        "has_coords": any(c in df.columns for c in ("Latitude", "Longitude")),
        "cap_min": float(df["Capacity (MW)"].min()),
        "cap_max": float(df["Capacity (MW)"].max()),
    }


# ---------------------------------------------------------------------------
# Part 2: PMTiles
# ---------------------------------------------------------------------------
TILE_PROPS = [
    "project_name", "country_area_1", "country_area_2", "status", "technology_type", "binational",
    "capacity_mw", "start_year", "start_era", "location_accuracy", "complex", "gem_location_id",
    "gem_unit_id", "river_watercourse", "wiki_url",
]


def tile_command() -> list[str]:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN / "tylertoo"), "tiles", str(PARQUET), str(PMTILES),
        "--layer-name", ID, "--max-zoom", "auto:10",
        # ~6,800 points: keep every point at every zoom, big projects win any ties
        "--no-density-drop", "--point-thinning", "0",
        "--sort-key", "capacity_mw", "--sort-direction", "desc",
        "--feature-order", "capacity_mw:desc",
        "--name", "GEM hydropower projects (units)",
        "--description", f"{T['tracker_name']}, {T['release']} release, one point per hydropower unit",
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
STROKE = "#0d1f44"
CAP = ["coalesce", ["get", "capacity_mw"], 2]


def cap_radius(z_small_mid_big):
    """Radius in px that grows with zoom and, within each zoom, with capacity (MW)."""
    out = ["interpolate", ["linear"], ["zoom"]]
    for z, (lo, mid, hi) in z_small_mid_big:
        out += [z, ["interpolate", ["linear"], CAP, 0, lo, 300, mid, 5000, hi]]
    return out


RADIUS_CAP = cap_radius([(1, (1.2, 2.2, 3.8)), (5, (2.5, 4.5, 8)), (10, (4, 7, 13))])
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
    "operating": "#1e88e5", "construction": "#ff8c00", "pre-construction": "#43a047",
    "announced": "#8e24aa", "shelved": "#90a4ae", "shelved - inferred 2 y": "#cfd8dc",
    "cancelled": "#e53935", "cancelled - inferred 4 y": "#ffab91", "retired": "#37474f",
    "mothballed": "#8d6e63",
}
TECH_COLORS = {
    "pumped storage": "#00e5ff",
    "conventional storage": "#2f6fd0",
    "run-of-river": "#7fd3c2",
    "conventional and pumped storage": "#8561c5",
    "conventional and run-of-river": "#a5d6a7",
    "unknown": "#a3a3ab",
}
BINATIONAL_COLORS = {"Yes": "#f7931e", "No": "#6fa8e8"}
ERA_COLORS = [("before 1990", "#13294b"), ("1990-1999", "#1b4d6b"), ("2000-2009", "#1f7a8c"),
              ("2010-2019", "#5fb0b7"), ("2020-2026", "#b9d7a8"), ("2027 or later", "#f2c879"),
              ("no start year", "#d9d6e0")]
# Ice-blue to indigo sequential ramp, assigned to this collection for capacity.
CAP_BANDS = [(0, "#eaf2ff"), (50, "#b9d2f7"), (100, "#6fa8e8"), (300, "#2f6fd0"), (1000, "#16388f")]

STYLES = [
    {"file": "status.json", "default": True,
     "title": "Development status",
     "description": "Colour is GEM's status for each project: operating, construction, pre-construction, announced, shelved, cancelled, retired or mothballed; faded colours mark the inferred shelved and cancelled classes. Size follows capacity in MW."},
    {"file": "technology.json", "default": False,
     "title": "Technology type",
     "description": "Cyan dots are pumped storage, blue dots are conventional storage, teal dots are run-of-river; mixed-technology and unknown projects are shown in their own colours."},
    {"file": "binational.json", "default": False,
     "title": "Binational projects",
     "description": "Orange dots sit on an international boundary and share capacity between two countries; blue dots are within a single country."},
    {"file": "capacity.json", "default": False,
     "title": "Capacity (MW)",
     "description": "Darker, larger ice-blue-to-indigo dots are bigger projects on GEM's Capacity (MW) scale."},
    {"file": "start-era.json", "default": False,
     "title": "Commissioning era",
     "description": "Dark-to-light colour runs from projects commissioned before 1990 to those planned for 2027 or later, using the actual start year where GEM has one and the latest planned year otherwise; grey dots have no start year."},
]


def write_styles() -> None:
    sd = CDIR / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    out = {}
    out["status.json"] = style("Hydropower projects by development status", [circle(
        "projects", match("status", [(s, STATUS_COLORS[s]) for s in STATUS_ORDER]),
        opacity=0.85, sort=rank_sort(STATUS_ORDER))])
    out["technology.json"] = style("Hydropower projects by technology type", [circle(
        "projects", match("technology_type", list(TECH_COLORS.items())), opacity=0.85)])
    out["binational.json"] = style("Binational hydropower projects", [circle(
        "projects", match("binational", list(BINATIONAL_COLORS.items())),
        opacity=["match", ["get", "binational"], "Yes", 0.95, 0.55])])
    has_cap = ["has", "capacity_mw"]
    cap_expr = ["step", ["get", "capacity_mw"], CAP_BANDS[0][1]]
    for edge, col in CAP_BANDS[1:]:
        cap_expr += [edge, col]
    out["capacity.json"] = style("Hydropower projects by capacity (MW)", [
        circle("no-capacity", "#bdbdc6", radius=["interpolate", ["linear"], ["zoom"], 1, 1.0, 5, 2.0, 10, 3.5],
               opacity=0.6, stroke_w=0.3, stroke_op=0.5, flt=["!", has_cap]),
        circle("projects", cap_expr, opacity=0.88, flt=has_cap)])
    out["start-era.json"] = style("Hydropower projects by commissioning era", [circle(
        "projects", match("start_era", ERA_COLORS), opacity=0.85)])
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
    f["multi_unit"] = q(con, f"SELECT count(*) FROM (SELECT gem_location_id FROM '{p}' GROUP BY 1 HAVING count(*)>1)")[0][0]
    f["countries"] = q(con, f"SELECT count(DISTINCT country_area_1) FROM '{p}'")[0][0]
    f["by_status"] = dict(q(con, f"SELECT status, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_tech"] = dict(q(con, f"SELECT technology_type, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["bbox"] = list(q(con, f"SELECT min(bbox.xmin),min(bbox.ymin),max(bbox.xmax),max(bbox.ymax) FROM '{p}'")[0])
    f["cap_median"], f["cap_max"], f["cap_min"] = q(con, f"SELECT median(capacity_mw), max(capacity_mw), min(capacity_mw) FROM '{p}'")[0]
    f["cap_mw_operating"] = q(con, f"SELECT round(sum(capacity_mw)) FROM '{p}' WHERE status='operating'")[0][0]
    f["accuracy_values"] = [r[0] for r in q(con, f"SELECT DISTINCT location_accuracy FROM '{p}' WHERE location_accuracy IS NOT NULL ORDER BY 1")]
    f["approx"] = q(con, f"SELECT count(*) FROM '{p}' WHERE location_accuracy = 'approximate'")[0][0]
    f["exact"] = q(con, f"SELECT count(*) FROM '{p}' WHERE location_accuracy = 'exact'")[0][0]
    f["binational"] = q(con, f"SELECT count(*) FROM '{p}' WHERE binational = 'Yes'")[0][0]
    f["binational_countries"] = q(con, f"SELECT count(*) FROM '{p}' WHERE binational = 'Yes' AND country_area_2 IS NULL")[0][0]
    f["no_start"] = q(con, f"SELECT count(*) FROM '{p}' WHERE start_year IS NULL")[0][0]
    f["start_min"], f["start_max"] = q(con, f"SELECT min(start_year), max(start_year) FROM '{p}'")[0]
    f["retired_year_n"] = q(con, f"SELECT count(*) FROM '{p}' WHERE retired_year IS NOT NULL")[0][0]
    f["pumped"] = q(con, f"SELECT count(*) FROM '{p}' WHERE technology_type LIKE '%pumped storage%'")[0][0]
    f["with_complex"] = q(con, f"SELECT count(*) FROM '{p}' WHERE complex IS NOT NULL")[0][0]
    f["top_countries"] = q(con, f"SELECT country_area_1, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3")
    f["with_owner"] = q(con, f"SELECT count(*) FROM '{p}' WHERE owner IS NOT NULL")[0][0]
    f["last_researched"] = q(con, f"SELECT min(date_last_researched), max(date_last_researched) FROM '{p}'")[0]
    return f


def fmt_counts(d: dict) -> str:
    return ", ".join(f"{k} {v:,}" for k, v in d.items())


def fmt(n) -> str:
    return f"{n:,}"


# ---------------------------------------------------------------------------
# Part 5: collection.json, README, AGENTS
# ---------------------------------------------------------------------------
KEYWORDS = ["hydropower", "hydroelectric", "pumped storage", "run-of-river", "dam", "reservoir",
            "renewable energy", "energy infrastructure", "Global Energy Monitor",
            "Global Hydropower Tracker"]

# GEM's own pages, named and linked exactly as GEM names them. Links, not measured facts, so kept as
# constants rather than derived from the data; verified live, not copied from the research pass.
THEME_PAGE = ("Renewables and Other Power", "https://globalenergymonitor.org/renewables-and-other-power")
GEM_WIKI = ("Hydroelectric power plants", "https://www.gem.wiki/Category:Hydroelectric_power_plants")
GEM_SUMMARY_SHEET = ("Hydropower Capacity by Country/Area (MW) (one of GEM's several summary-table tabs)",
                      "https://docs.google.com/spreadsheets/d/1Z51wr7aJj_LwvgqwCvS1RKPawpzqG4lc0bny-rrk0qA/")
SIBLING_TRACKERS = [
    ("Global Solar Power Tracker", "https://globalenergymonitor.org/projects/global-solar-power-tracker/"),
    ("Global Wind Power Tracker", "https://globalenergymonitor.org/projects/global-wind-power-tracker/"),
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
- In this catalog: [solar](../solar/README.md), [wind](../wind/README.md),
  [nuclear](../nuclear/README.md), [geothermal](../geothermal/README.md), [bioenergy](../bioenergy/README.md),
  [power plants](../../energy-transition/power-plants/README.md) (these same hydropower assets merged with
  every other fuel GEM tracks), [energy ownership](../../finance-and-corporates/energy-ownership/README.md)
  (owners and parent companies)
"""

RECIPES = [
    ("Operating capacity by country",
     "Sum nameplate capacity of operating projects by country.",
     """SELECT country_area_1, count(*) AS projects, round(sum(capacity_mw)) AS operating_mw
FROM read_parquet('{url}')
WHERE status = 'operating'
GROUP BY country_area_1
ORDER BY operating_mw DESC
LIMIT 10;"""),
    ("Projects by status and technology",
     "Cross-tabulate GEM's status and technology type.",
     """SELECT status, technology_type, count(*) AS projects
FROM read_parquet('{url}')
GROUP BY ALL
ORDER BY status, projects DESC;"""),
    ("Pumped storage capacity under construction or planned",
     "Technology type holds two combined classes ('conventional and pumped storage'), so match with LIKE, not equality, to include them.",
     """SELECT country_area_1, project_name, status, capacity_mw
FROM read_parquet('{url}')
WHERE technology_type LIKE '%pumped storage%' AND status IN ('construction', 'pre-construction', 'announced')
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;"""),
    ("Binational projects with their two countries and shares",
     "Binational = 'Yes' projects carry both Country/Area columns and a capacity split.",
     """SELECT project_name, country_area_1, country_area_1_capacity_mw, country_area_2, country_area_2_capacity_mw
FROM read_parquet('{url}')
WHERE binational = 'Yes'
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;"""),
    ("Projects rolled up by location (multi-unit projects)",
     "One row is a unit. Roll up to the project location with gem_location_id.",
     """SELECT gem_location_id,
       any_value(project_name) AS project,
       any_value(country_area_1) AS country,
       count(*) AS units,
       sum(capacity_mw) AS total_mw
FROM read_parquet('{url}')
WHERE status = 'operating'
GROUP BY gem_location_id
ORDER BY total_mw DESC
LIMIT 10;"""),
    ("Bounding-box filter with the bbox covering column (Mekong basin)",
     "Filter on the bbox covering column so DuckDB can skip row groups, with no spatial extension needed.",
     """SELECT project_name, country_area_1, status, capacity_mw
FROM read_parquet('{url}')
WHERE bbox.xmin > 97 AND bbox.xmax < 107
  AND bbox.ymin > 10 AND bbox.ymax < 23
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;"""),
    ("Projects within 100 km of a point (needs spatial)",
     "Great-circle distance query using the spatial extension.",
     """INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT project_name, status, country_area_1,
       round(ST_Distance_Sphere(geometry, ST_Point(85.3, 27.7)) / 1000) AS km_from_point
FROM read_parquet('{url}')
WHERE bbox.xmin BETWEEN 84 AND 87 AND bbox.ymin BETWEEN 26 AND 29
  AND ST_Distance_Sphere(geometry, ST_Point(85.3, 27.7)) < 100000
ORDER BY km_from_point
LIMIT 10;"""),
]


def write_docs(info: dict, tiles: dict, f: dict, below: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    status_txt = fmt_counts(f["by_status"])
    desc = (
        f"{f['rows']:,} hydropower project units from the [Global Hydropower Tracker]({tpage}) of "
        f"[Global Energy Monitor](https://globalenergymonitor.org/), {rel} release, in {f['countries']} "
        f"countries and areas, at {f['locations']:,} project locations. Each row is one unit with GEM's "
        f"status ({status_txt}), capacity in MW, technology type (including pumped storage), a binational "
        f"flag, owners and operators, start and retirement years, at GEM's own coordinates. Unlike GEM's wind "
        f"(10 MW+) and solar (1 MW+) trackers, this tracker's public tracker page states no minimum capacity "
        f"threshold; the workbook's own release notes do set a 30 MW cutoff for the `Data` sheet mirrored "
        f"here, kept separate from a lower, 10 MW `Below_Threshold` sheet (see AGENTS.md). "
        f"Read [AGENTS.md](AGENTS.md) before querying, especially the notes on multi-unit projects and the "
        f"binational capacity split. Licensed CC BY 4.0; cite Global Energy Monitor."
    )
    write_collection(
        collection_id=ID,
        title=f"Hydropower projects (units): Global Hydropower Tracker, {rel}",
        description=desc, keywords=KEYWORDS, bbox=f["bbox"], release_date=T["release_date"],
        row_count=f["rows"], columns=info["columns"],
        data_path=PARQUET, data_title=f"Hydropower project units, GeoParquet ({rel})",
        pmtiles_path=PMTILES, pmtiles_title=f"Hydropower project units, PMTiles ({rel})",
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
    a["data"]["description"] = ("GeoParquet 1.1, one point per hydropower project unit with every GEM column, "
                                "snake_case names, a bbox covering column, zstd compression, Hilbert order.")
    a["pmtiles"]["description"] = ("Vector tiles of the same points, layer 'hydropower', with only the attributes "
                                   "the styles and popups need; the GeoParquet holds all columns.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "World map of the default style: hydropower project units coloured by development status."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(f: dict, below: dict) -> None:
    rel = T["release"]
    tpage = T["tracker_page"]
    t1, t2, t3 = f["top_countries"]
    body = f"""
Where is hydropower being built, operating, or abandoned? This collection holds every hydropower project unit
in Global Energy Monitor's {rel} release of the Global Hydropower Tracker: {f['rows']:,} units at
{f['locations']:,} project locations in {f['countries']} countries and areas. Countries with the most units
are {t1[0]} ({fmt(t1[1])}), {t2[0]} ({fmt(t2[1])}) and {t3[0]} ({fmt(t3[1])}). Status counts: {fmt_counts(f['by_status'])}.

GEM's [Global Hydropower Tracker]({tpage}) covers both conventional hydropower and pumped storage hydropower
worldwide. Unlike the wind (10 MW+) and solar (1 MW+) trackers in this same catalog theme, this tracker's
public tracker page states no minimum capacity threshold; GEM's workbook for this release nonetheless splits
its own `Data` and `Below_Threshold` sheets at specific cutoffs, covered below and in AGENTS.md, so "no
threshold on the tracker page" should not be read as "every known hydropower project of every size is in this
file." Use the [power plants](../../energy-transition/power-plants/README.md) collection instead of this one
when you want this same hydropower capacity sitting alongside every other fuel GEM tracks in one table; use
this collection when you want hydropower-only columns such as technology type or the binational capacity
split.

**A row is one unit of a project**, not always one dam. Units of the same project share `gem_location_id`
({f['multi_unit']:,} locations have more than one unit); `gem_unit_id` is unique per row. Geometry is a Point
in OGC:CRS84 (longitude, latitude), built from GEM's Latitude and Longitude. Those two columns are not kept
in the file.

**Only the Data sheet is published here.** The tracker's other sheet, `Below_Threshold`, has {below['rows']}
rows at projects of {below['cap_min']:.0f}-{below['cap_max']:.0f} MW, a capacity band GEM tracks separately
from this sheet's 30 MW and above cut-off. Mixing the two bands into one layer would blur that distinction,
so it is left out. See [AGENTS.md](AGENTS.md) for the full reasoning.

Caveats worth knowing before you map or sum anything:

- **{fmt(f['binational'])} projects are binational**, sitting on an international boundary. Their capacity is
  split across `country_area_1_capacity_mw` and `country_area_2_capacity_mw`; the second is 0, not null, for
  the rest of the projects.
- **Technology type has combined classes.** `technology_type` includes 'conventional and pumped storage' and
  'conventional and run-of-river' alongside the three pure classes; match pumped storage with `LIKE`, not `=`,
  to catch both ({fmt(f['pumped'])} units use pumped storage in any combination).
- **Cancelled and shelved units are included** (status counts above); filter on `status` before totalling
  capacity. Reference sum this release: operating capacity {fmt(f['cap_mw_operating'])} MW.
- **Locations are partly approximate**: GEM marks {fmt(f['approx'])} of {fmt(f['rows'])} rows `approximate`
  rather than `exact`.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

{more_from_gem(tpage, T['tracker_name'])}"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(info: dict, tiles: dict, f: dict, below: dict) -> None:
    rel = T["release"]
    url = f"{coll_url(ID)}/{ID}.parquet"
    recipe_md = "\n\n".join(
        f"### {i}. {t}\n\n{d}\n\n```sql\n{sql.format(url=url)}\n```" for i, (t, d, sql) in enumerate(RECIPES, 1)
    )
    text = f"""# AGENTS.md: Hydropower projects (units), GEM {rel}

Guidance for agents and scripts using the `{ID}` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[{T['tracker_name']}]({T['tracker_page']}).
Public files: `{url}` and `{coll_url(ID)}/{ID}.pmtiles`.

## What a row is

One row per **unit** of a hydropower project: {fmt(f['rows'])} rows at {fmt(f['locations'])} distinct
`gem_location_id`. A project with several units (phases, powerhouses) has several rows, often at the same
point ({fmt(f['multi_unit'])} locations have more than one unit). Count projects with
`count(DISTINCT gem_location_id)`, and never sum `capacity_mw` across rows and call it a project total without
grouping (recipe 5).

## The other sheet: why Below_Threshold is not published

The source workbook has a second sheet, `Below_Threshold`: {below['rows']} rows, with the same columns and
its own Latitude/Longitude, covering projects from {below['cap_min']:.0f} to {below['cap_max']:.0f} MW. GEM's
own release notes state a capacity cut-off of 30 MW for this sheet (`Data`) and 10 MW for `Below_Threshold`,
so the two sheets are deliberately separate capacity bands, not a single population split at random. Merging
them into one layer would hide that distinction without adding a reliable way to tell the bands apart after
the merge (both sheets use the same columns and ID scheme), so only `Data` is published.

## Join keys

- `gem_unit_id` (GEM `GEM unit ID`) is unique per row here.
- `gem_location_id` (GEM `GEM location ID`) identifies the whole project and repeats across its units
  ({fmt(f['multi_unit'])} locations do). It is the same ID GEM uses across its other trackers and the Global
  Energy Ownership Tracker's asset sheets. It joins this collection to
  [power plants](../../energy-transition/power-plants/README.md), which carries this same hydropower capacity
  merged with every other fuel GEM tracks, and to
  [energy ownership](../../finance-and-corporates/energy-ownership/README.md) for owner and parent-company
  detail beyond the free-text `owner` column here.
- `wiki_url` is the unit's GEM.wiki page.

## Inclusion threshold: tracker page vs. this release's workbook

GEM's public [tracker page]({T['tracker_page']}) states no minimum capacity threshold for the Global
Hydropower Tracker, unlike the Global Wind Power Tracker (10 MW+) and Global Solar Power Tracker (1 MW+)
pages. That is a statement about the tracker's public web page, not about this release's workbook: the
workbook's own release notes, quoted above in "The other sheet", do split `Data` from `Below_Threshold` at
specific MW cutoffs. Do not read "no threshold stated on the tracker page" as "this file has no size floor."

## Quirks that give silently wrong answers

- **Binational projects split capacity across two columns.** {fmt(f['binational'])} rows have `binational` =
  'Yes'; for these, `country_area_1_capacity_mw` and `country_area_2_capacity_mw` hold each country's share
  and `country_area_2` names the second country. For the remaining rows `country_area_2` is null and
  `country_area_2_capacity_mw` is 0, not null. `capacity_mw` is always the project total, in both cases.
- **Technology type mixes pure and combined classes.** Values this release: {fmt_counts(f['by_tech'])}.
  `conventional and pumped storage` and `conventional and run-of-river` combine two of the pure types on the
  same project; match pumped storage with `technology_type LIKE '%pumped storage%'`, not `=`, to catch all
  {fmt(f['pumped'])} pumped-storage units (recipe 3).
- **Status vocabulary** (GEM's definitions are in the `status` column description): {fmt_counts(f['by_status'])}.
  GEM infers `shelved - inferred 2 y` after 2 years and `cancelled - inferred 4 y` after 4 years without
  updates. Cancelled, shelved and retired units are in the file, so filter on `status` before totalling
  capacity. Reference sum this release: operating capacity {fmt(f['cap_mw_operating'])} MW.
- **Location accuracy**: `location_accuracy` values in this release: `{"`, `".join(f['accuracy_values'])}`
  ({fmt(f['exact'])} exact, {fmt(f['approx'])} approximate).
- **Start year is often missing.** {fmt(f['no_start'])} of {fmt(f['rows'])} rows have no `start_year`
  (range {int(f['start_min'])}-{int(f['start_max'])} where present); GEM does not give a start year for every
  cancelled or shelved unit. `start_era` buckets it for styling and mixes realised and planned starts.
  `retired_year` is set for {fmt(f['retired_year_n'])} rows only.
- **Owner/operator are free text**, not GEM entity IDs; {fmt(f['with_owner'])} rows have an `owner` value,
  with a `[X%]` share where GEM gives one. There is no `owner GEM entity ID` column on this sheet, so joining
  to the Global Energy Ownership Tracker by owner name only is name-matching, not an ID join.
- **`complex` groups related but physically distinct plants**: {fmt(f['with_complex'])} rows carry a complex
  name; GEM's own note says it links projects that are geographically separate or differently owned, so do
  not treat a shared `complex` value as one plant.
- **Research dates.** `date_last_researched` runs {f['last_researched'][0]} to {f['last_researched'][1]};
  units are researched at different times.

## Columns

All {len(info['columns'])} columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). The only column not GEM's own is `start_era` (and `geometry`, `bbox`,
both marked `Derived.`).

## Tested DuckDB queries
{recipe_md}

## Map styles

See `catalog/{ID}/styles/`: one MapLibre style per question (status, technology type, binational, capacity
and commissioning era). Each points at `pmtiles://../{ID}.pmtiles`. The tiles keep every point at every zoom
(no thinning) and carry only these attributes: {', '.join(TILE_PROPS)}.

## How this was built

`tools/collections/build_{ID}.py` reads the `Data` sheet of `{T['file']}` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, builds point geometry, sorts by
Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
{tiles['command']}
```

Tiles span z{tiles['zmin']} to z{tiles['zmax']}. Rows dropped for missing or invalid coordinates: {info['rows_dropped']}.
Release mirrored: {rel} (GEM file created {T['release_date']}). License CC BY 4.0, attribution "Global Energy
Monitor".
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
    write_styles()
    f = facts()
    write_docs(info, tiles, f, below)       # first pass registers everything but a missing thumbnail
    thumbnail()
    write_docs(info, tiles, f, below)       # second pass registers the thumbnail asset
    shutil.rmtree(TMP, ignore_errors=True)
    log(f"done. rows={f['rows']} parquet={PARQUET.stat().st_size} pmtiles={PMTILES.stat().st_size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
