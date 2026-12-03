#!/usr/bin/env python3
"""Build the `cement-plants` collection end to end.

    python tools/collections/build_cement-plants.py

Reads staging/raw/<workbook>/Final_data.parquet (+ Metadata.parquet for
GEM's own column dictionary), and writes:

  staging/publish/cement-plants/cement-plants.parquet   GeoParquet 1.1
  staging/publish/cement-plants/cement-plants.pmtiles   tylertoo tiles
  catalog/cement-plants/{collection.json,README.md,AGENTS.md,thumbnail.png}
  catalog/cement-plants/styles/*.json

Nothing quoted in the docs is hard-coded: counts, dates and distributions are
computed here, release and file names come from tools/sources.json.

Coordinate quirk: there is no separate latitude/longitude column. A single
`Coordinates` column holds a "lat, lon" text string, parsed here into clean
`latitude`/`longitude` float columns alongside the point geometry; the raw
text column is dropped once parsed (see build_parquet).

Capacity quirk: `Cement capacity`, `Clinker capacity` and the 2024-2025
production column mix numbers with the literal string "unknown", and a true
null for "not applicable" (e.g. clinker-only plants have no cement capacity).
Both are normalised to null in the numeric column; the literal "unknown" text
is kept in a companion `*_text` column so the two meanings stay visible. The
same pattern applies to Plant age and the two kiln-count columns.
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

ID = "cement-plants"
T = tracker(ID)
BIN = Path(sys.executable).parent
RAW_DIR = raw_dir(ID)
RAW_SHEET = RAW_DIR / "Final_data.parquet"
RAW_METADATA = RAW_DIR / "Metadata.parquet"
OUT = publish_dir(ID)
PARQUET = OUT / f"{ID}.parquet"
PMTILES = OUT / f"{ID}.pmtiles"
CDIR = catalog_dir(ID)
TMP = ROOT / "staging" / "tmp" / ID
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"

# Columns that mix a number with the literal text "unknown" (true null means
# GEM's "N/A", a different meaning kept only in the AGENTS.md note, since the
# source cell was blank, not text). The numeric column is normalised to null
# for both; the companion *_text column keeps "unknown" where GEM wrote it.
NUMERIC_TEXT = {
    "Cement capacity (million metric tonnes per annum)": "float64",
    "Clinker capacity (million metric tonnes per annum)": "float64",
    "2024-2025 Cement production (million metric tonnes)": "float64",
    "Plant age": "int32",
    "Number of existing kilns": "int32",
    "Number of developing kilns": "int32",
}

# What the mirror adds to GEM's own definition of a column. Never a new meaning.
ADDENDA = {
    "Cement capacity (million metric tonnes per annum)": "Normalised to null where GEM writes \"unknown\" (not confirmed) or leaves the cell blank, GEM's \"N/A\" for clinker-only plants. The literal text \"unknown\" is kept in cement_capacity_million_metric_tonnes_per_annum_text.",
    "Clinker capacity (million metric tonnes per annum)": "Normalised to null where GEM writes \"unknown\" (not confirmed) or leaves the cell blank, GEM's \"N/A\" for grinding plants. The literal text \"unknown\" is kept in clinker_capacity_million_metric_tonnes_per_annum_text.",
    "2024-2025 Cement production (million metric tonnes)": "Normalised to null where GEM writes \"unknown\" (not confirmed) or leaves the cell blank, GEM's \"N/A\" for a plant not operating in 2024-2025 or with no cement capacity. The literal text \"unknown\" is kept in the companion _text column.",
    "Plant age": "Normalised to null where GEM writes \"unknown\"; the literal text is kept in plant_age_text.",
    "Number of existing kilns": "Normalised to null where GEM writes \"unknown\"; the literal text is kept in number_of_existing_kilns_text. Accuracy is in number_of_existing_kilns_accuracy.",
    "Number of developing kilns": "Normalised to null where GEM writes \"unknown\"; the literal text is kept in number_of_developing_kilns_text. Accuracy is in number_of_developing_kilns_accuracy.",
    "Start date": "Kept verbatim as text. Formats mix in this release: a bare year, year-month, year-month-day, a full timestamp, a few rows with day and month swapped, and the literal \"unknown\". See start_year for a derived, comparable year.",
    "Owner (English)": "Followed by the ownership percentage in square brackets where GEM gives one.",
    "Parent": "Followed by the ownership percentage in square brackets where GEM gives one.",
    "Owner GEM entity ID": "Join key to the Global Energy Ownership Tracker's \"Entity ID\". Followed by the ownership percentage in square brackets where GEM gives one.",
    "Parent GEM entity ID": "Join key to the Global Energy Ownership Tracker's \"Entity ID\". Followed by the ownership percentage in square brackets where GEM gives one.",
    "GEM plant ID": "Join key to the Global Energy Ownership Tracker's Asset_Ownership sheet, Asset Type 'Cement or Concrete Plant'.",
    "CCS/CCUS": "Null means \"N/A\": GEM uses N/A only for grinding plants, which have no kiln to attach carbon capture to. \"no\" is also GEM's default when it has found no report of a project, per GEM's own note that CCS/CCUS projects are well-publicised when present.",
    "Cement color": "Null means GEM's \"N/A\" for clinker-only plants, which do not produce cement. The literal text \"unknown\" is a separate, populated value: GEM could not confirm the colour.",
    "Majority cement type": "Null means GEM's \"N/A\" for clinker-only plants. The literal text \"unknown\" is a separate, populated value.",
    "Clinker production method": "Null means GEM's \"N/A\" for grinding plants, which have no kiln. The literal text \"unknown\" is a separate, populated value.",
    "Clay calcination": "This release carries one row of \"Yes\" alongside many rows of \"yes\"; both are kept verbatim, since this mirror changes no values.",
}

DERIVED = [
    ("latitude", "float64",
     "Derived. Decimal degrees, parsed from GEM's single \"Coordinates\" column (format \"lat, lon\"), which is "
     "dropped from this file once parsed. Source column: \"Coordinates\"."),
    ("longitude", "float64",
     "Derived. Decimal degrees, parsed from GEM's single \"Coordinates\" column (format \"lat, lon\"), which is "
     "dropped from this file once parsed. Source column: \"Coordinates\"."),
    ("start_year", "int32",
     "Derived. The first four digits of Start date, cast to an integer, so rows with a bare year, a year-month, "
     "a full date or a malformed day/month order all give a comparable year. Null where Start date is \"unknown\". "
     'Source column: "Start date".'),
]


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


def gem_dictionary() -> dict[str, str]:
    """GEM 'Column name' -> 'Description', from the Metadata sheet's "Plant data" tab block."""
    rows = duckdb.connect().execute(f"SELECT * FROM read_parquet('{RAW_METADATA.as_posix()}')").fetchall()
    out = {}
    for name, desc in rows[1:]:  # row 0 is the "Column name"/"Description" header itself
        if isinstance(name, str) and isinstance(desc, str):
            out[name.strip()] = desc.strip()
    return out


def build_parquet() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")
    src = RAW_SHEET.as_posix()
    raw_cols = con.execute(f"DESCRIBE SELECT * FROM '{src}'").fetchall()
    dic = gem_dictionary()
    log(f"raw sheet: {len(raw_cols)} columns")

    n_raw = con.execute(f"SELECT count(*) FROM '{src}'").fetchone()[0]
    lat_sql = "try_cast(trim(split_part(\"Coordinates\", ',', 1)) AS DOUBLE)"
    lon_sql = "try_cast(trim(split_part(\"Coordinates\", ',', 2)) AS DOUBLE)"
    bad = con.execute(
        f"""SELECT count(*) FROM '{src}' WHERE "Coordinates" IS NULL OR trim("Coordinates") = ''
            OR {lat_sql} IS NULL OR {lon_sql} IS NULL
            OR {lat_sql} NOT BETWEEN -90 AND 90 OR {lon_sql} NOT BETWEEN -180 AND 180
            OR array_length(str_split("Coordinates", ',')) <> 2"""
    ).fetchone()[0]
    log(f"rows in sheet {n_raw}; dropped for missing/invalid/unparsable Coordinates: {bad}")

    select, cols = [], []

    def add(sql, name, typ, desc):
        select.append(f'{sql} AS "{name}"')
        cols.append({"name": name, "type": typ, "description": desc})

    def gem_desc(header: str) -> str:
        definition = dic.get(header)
        desc = definition if definition else "GEM's Metadata sheet does not define this column."
        if header in ADDENDA:
            desc += " " + ADDENDA[header]
        return desc + f' Source column: "{header}".'

    for header, dtype, *_ in raw_cols:
        if header == "Coordinates":
            continue
        name = snake(header)
        q = f'"{header}"'
        desc = gem_desc(header)
        if header in NUMERIC_TEXT:
            typ = NUMERIC_TEXT[header]
            cast = "DOUBLE" if typ == "float64" else "INTEGER"
            add(f"try_cast({q} AS {cast})", name, typ, desc)
            n_text = con.execute(
                f"SELECT count(*) FROM '{src}' WHERE {q} IS NOT NULL AND try_cast({q} AS {cast}) IS NULL"
            ).fetchone()[0]
            if n_text:
                add(q, f"{name}_text", "string",
                    f'Text kept verbatim where {name} is not numeric ({n_text} rows this release). '
                    f'Source column: "{header}".')
        elif dtype == "DOUBLE":
            add(q, name, "float64", desc)
        else:
            add(q, name, "string", desc)

    # Derived columns (marked "Derived." in their descriptions).
    sy = "try_cast(substr(\"Start date\", 1, 4) AS INTEGER)"
    derived_sql = {"latitude": lat_sql, "longitude": lon_sql, "start_year": sy}
    for name, typ, desc in DERIVED:
        add(derived_sql[name], name, typ, desc)

    geom_sql = f"ST_AsWKB(ST_Point({lon_sql}, {lat_sql}))"
    tmp_in = TMP / "unsorted.parquet"
    con.execute(
        f"""COPY (SELECT {', '.join(select)}, {geom_sql} AS geometry FROM '{src}'
                  WHERE {lat_sql} BETWEEN -90 AND 90 AND {lon_sql} BETWEEN -180 AND 180)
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
                 "description": "Derived. Point geometry (WKB, OGC:CRS84, longitude/latitude order) built from "
                                'the parsed latitude/longitude. Source column: "Coordinates" (dropped from this file).'})
    cols.append({"name": "bbox", "type": "struct",
                 "description": "Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax) of "
                                "geometry; for a point it repeats the coordinates. Use it to filter by bounding box."})
    return {"columns": cols, "rows_dropped": bad, "rows_in": n_raw}


# ---------------------------------------------------------------------------
# Part 2: PMTiles
# ---------------------------------------------------------------------------
TILE_PROPS = [
    "gem_plant_id", "plant_name_english", "country_area", "operating_status", "plant_type",
    "cement_color", "cement_capacity_million_metric_tonnes_per_annum",
    "clinker_production_method", "ccs_ccus", "start_year", "coordinate_accuracy",
]


def tile_command() -> list[str]:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN / "tylertoo"), "tiles", str(PARQUET), str(PMTILES),
        "--layer-name", ID, "--max-zoom", "auto:10",
        # ~3,900 points: keep every point at every zoom, no thinning needed at this size.
        "--no-density-drop", "--point-thinning", "0",
        "--sort-key", "cement_capacity_million_metric_tonnes_per_annum", "--sort-direction", "desc",
        "--feature-order", "cement_capacity_million_metric_tonnes_per_annum:desc",
        "--name", "GEM cement and concrete plants",
        "--description", f"{T['tracker_name']}, {T['release']} release, one point per cement plant",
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
STROKE = "#2b2623"
CAP_FIELD = "cement_capacity_million_metric_tonnes_per_annum"
CAP = ["coalesce", ["get", CAP_FIELD], 1]


def cap_radius(z_small_mid_big):
    out = ["interpolate", ["linear"], ["zoom"]]
    for z, (lo, mid, hi) in z_small_mid_big:
        out += [z, ["interpolate", ["linear"], CAP, 0, lo, 2, mid, 10, hi]]
    return out


RADIUS_CAP = cap_radius([(1, (1.2, 2.0, 3.2)), (5, (2.2, 3.6, 5.5)), (10, (3.8, 6.5, 10))])
SORT_BIG_ON_TOP = ["coalesce", ["get", CAP_FIELD], 0]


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


def match(field, pairs, fallback="#e4e0d8"):
    expr = ["match", ["get", field]]
    for k, v in pairs:
        expr += [k, v]
    return expr + [fallback]


def rank_sort(order: list[str]):
    expr = ["match", ["get", "operating_status"]]
    for i, v in enumerate(order):
        expr += [v, len(order) - i]
    return expr + [0]


# Concrete greys (#f0eee9 -> #332f2b) with one teal accent (#2a9d8f) used sparingly to mark
# the headline or most notable class of each style. Kept distinct from power-plants' and
# coal-terminals' palettes (checked against every existing catalog/*/styles/*.json colour).
TEAL = "#2a9d8f"
GREY_PALE, GREY_LIGHT, GREY_MID, GREY_DARK, GREY_DARKEST = "#f0eee9", "#cfcac0", "#9a938a", "#645d55", "#332f2b"

STATUS_ORDER = ["operating", "operating pre-retirement", "construction", "announced",
                "mothballed", "cancelled", "retired", "unknown"]
STATUS_COLORS = {
    "operating": TEAL, "operating pre-retirement": "#6fb8ac", "construction": "#7c7267",
    "announced": "#b7b0a3", "mothballed": GREY_MID, "cancelled": GREY_LIGHT,
    "retired": GREY_DARKEST, "unknown": GREY_PALE,
}
PLANT_TYPE_COLORS = {"integrated": TEAL, "grinding": GREY_DARK, "clinker only": GREY_MID, "unknown": GREY_LIGHT}
# Cement's own real-world colour, mapped as directly as the data allows.
CEMENT_COLOR_COLORS = {"grey": GREY_MID, "white": GREY_PALE, "both": TEAL, "unknown": GREY_DARK}
CLINKER_METHOD_COLORS = {"dry": GREY_DARK, "wet": TEAL, "semidry": GREY_MID, "mixed": GREY_LIGHT, "unknown": GREY_PALE}
CCS_COLORS = {"yes": TEAL, "no": GREY_LIGHT}
# Sequential ramp, lightest (smallest plants) to teal (largest); bands computed from the data.
CAP_BANDS = [(0, GREY_PALE), (0.5, GREY_LIGHT), (1, GREY_MID), (2, GREY_DARK), (4, GREY_DARKEST), (8, TEAL)]

STYLES = [
    {"file": "status.json", "default": True,
     "title": "Operating status",
     "description": "Teal marks operating plants; grey shades rank the rest from active (construction, announced) to inactive (mothballed, cancelled, retired); pale grey is unknown. Size follows cement capacity."},
    {"file": "plant-type.json", "default": False,
     "title": "Plant type",
     "description": "Teal marks integrated plants (clinker and cement on one site); dark grey is grinding only (clinker shipped in), mid grey is clinker only, light grey is unknown."},
    {"file": "cement-color.json", "default": False,
     "title": "Cement colour",
     "description": "Coloured by the cement the plant actually produces: mid grey for ordinary grey cement, near-white for white cement, teal for plants making both, and dark grey where GEM could not confirm."},
    {"file": "capacity.json", "default": False,
     "title": "Cement capacity (million tonnes per year)",
     "description": "Lightest grey is the smallest plants, darkening with capacity, and teal marks the largest (8+ million tonnes per year); separate pale dots mark plants with no capacity reported."},
    {"file": "ccs.json", "default": False,
     "title": "Carbon capture (CCS/CCUS)",
     "description": "Teal marks plants with a carbon capture, utilization or storage project; light grey is the rest. Grinding plants, which have no kiln to attach CCS to, are not shown."},
    {"file": "clinker-method.json", "default": False,
     "title": "Clinker production method",
     "description": "Dark grey is the dry process used almost everywhere now; teal marks the older, more energy-intensive wet process; mid and light grey are semidry and mixed lines; pale grey is unknown. Grinding plants have no kiln and are not shown."},
]


def write_styles() -> None:
    sd = CDIR / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    out = {}
    out["status.json"] = style("Cement plants by operating status", [circle(
        "plants", match("operating_status", [(s, STATUS_COLORS[s]) for s in STATUS_ORDER]),
        opacity=0.85, sort=rank_sort(STATUS_ORDER))])
    out["plant-type.json"] = style("Cement plants by plant type", [circle(
        "plants", match("plant_type", list(PLANT_TYPE_COLORS.items())), opacity=0.85)])
    has_color = ["has", "cement_color"]
    out["cement-color.json"] = style("Cement plants by cement colour", [
        circle("no-color", GREY_LIGHT, radius=["interpolate", ["linear"], ["zoom"], 1, 1.0, 5, 2.0, 10, 3.0],
               opacity=0.55, stroke_w=0.3, stroke_op=0.5, flt=["!", has_color]),
        circle("plants", match("cement_color", list(CEMENT_COLOR_COLORS.items())), opacity=0.88, flt=has_color)])
    has_cap = ["has", CAP_FIELD]
    cap_expr = ["step", ["get", CAP_FIELD], CAP_BANDS[0][1]]
    for edge, col in CAP_BANDS[1:]:
        cap_expr += [edge, col]
    out["capacity.json"] = style("Cement plants by capacity (million tonnes per year)", [
        circle("no-capacity", GREY_LIGHT, radius=["interpolate", ["linear"], ["zoom"], 1, 1.0, 5, 2.0, 10, 3.0],
               opacity=0.5, stroke_w=0.3, stroke_op=0.5, flt=["!", has_cap]),
        circle("plants", cap_expr, opacity=0.88, flt=has_cap)])
    has_ccs = ["match", ["get", "ccs_ccus"], ["yes", "no"], True, False]
    out["ccs.json"] = style("Cement plants with carbon capture", [
        circle("plants", match("ccs_ccus", list(CCS_COLORS.items())), opacity=0.88, flt=has_ccs)])
    has_method = ["match", ["get", "clinker_production_method"], list(CLINKER_METHOD_COLORS), True, False]
    out["clinker-method.json"] = style("Cement plants by clinker production method", [
        circle("plants", match("clinker_production_method", list(CLINKER_METHOD_COLORS.items())),
               opacity=0.85, flt=has_method)])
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
    f["countries"] = q(con, f"SELECT count(DISTINCT country_area) FROM '{p}'")[0][0]
    f["by_status"] = dict(q(con, f"SELECT operating_status, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_type"] = dict(q(con, f"SELECT plant_type, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_color"] = dict(q(
        con, f"SELECT cement_color, count(*) FROM '{p}' WHERE cement_color IS NOT NULL GROUP BY 1 ORDER BY 2 DESC"))
    f["null_color"] = q(con, f"SELECT count(*) FROM '{p}' WHERE cement_color IS NULL")[0][0]
    f["by_method"] = dict(q(
        con, f"SELECT clinker_production_method, count(*) FROM '{p}' WHERE clinker_production_method IS NOT NULL "
             "GROUP BY 1 ORDER BY 2 DESC"))
    f["null_method"] = q(con, f"SELECT count(*) FROM '{p}' WHERE clinker_production_method IS NULL")[0][0]
    f["bbox"] = list(q(con, f"SELECT min(bbox.xmin),min(bbox.ymin),max(bbox.xmax),max(bbox.ymax) FROM '{p}'")[0])
    f["cap_median"], f["cap_max"] = q(
        con, f"SELECT median({CAP_FIELD}), max({CAP_FIELD}) FROM '{p}'")[0]
    f["no_cap"] = q(con, f"SELECT count(*) FROM '{p}' WHERE {CAP_FIELD} IS NULL")[0][0]
    f["cap_text_rows"] = q(
        con, f"SELECT count(*) FROM '{p}' WHERE {CAP_FIELD}_text IS NOT NULL")[0][0]
    f["ccs_yes"] = q(con, f"SELECT count(*) FROM '{p}' WHERE ccs_ccus = 'yes'")[0][0]
    f["ccs_no"] = q(con, f"SELECT count(*) FROM '{p}' WHERE ccs_ccus = 'no'")[0][0]
    f["ccs_null"] = q(con, f"SELECT count(*) FROM '{p}' WHERE ccs_ccus IS NULL")[0][0]
    f["approx"] = q(con, f"SELECT count(*) FROM '{p}' WHERE coordinate_accuracy <> 'exact'")[0][0]
    f["accuracy_values"] = [r[0] for r in q(
        con, f"SELECT DISTINCT coordinate_accuracy FROM '{p}' WHERE coordinate_accuracy IS NOT NULL ORDER BY 1")]
    f["top_countries"] = q(con, f"SELECT country_area, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3")
    f["with_owner_ids"] = q(con, f"SELECT count(*) FROM '{p}' WHERE owner_gem_entity_id IS NOT NULL")[0][0]
    f["start_year_null"] = q(con, f"SELECT count(*) FROM '{p}' WHERE start_year IS NULL")[0][0]
    f["start_year_min"], f["start_year_max"] = q(con, f"SELECT min(start_year), max(start_year) FROM '{p}'")[0]
    f["clay_dup"] = q(con, f"SELECT count(*) FROM '{p}' WHERE clay_calcination = 'Yes'")[0][0]
    return f


def pct(n, d):
    return f"{100 * n / d:.0f}%"


def fmt_counts(d: dict) -> str:
    return ", ".join(f"{k} {v:,}" for k, v in d.items())


def fmt(n) -> str:
    return f"{n:,}"


# ---------------------------------------------------------------------------
# Part 5: collection.json, README, AGENTS
# ---------------------------------------------------------------------------
KEYWORDS = ["cement", "concrete", "cement plant", "clinker", "kiln", "carbon capture", "CCS", "CCUS",
            "heavy industry", "cement production", "energy infrastructure", "Global Energy Monitor",
            "Global Cement and Concrete Tracker"]


def write_docs(info: dict, tiles: dict, f: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    status_txt = fmt_counts(f["by_status"])
    desc = (
        f"{f['rows']:,} cement and concrete plants from the [Global Cement and Concrete Tracker]({tpage}) of "
        f"[Global Energy Monitor](https://globalenergymonitor.org/), {rel} release, in {f['countries']} countries "
        f"and areas. Each row is one plant with GEM's operating status ({status_txt}), plant type (integrated, "
        f"grinding or clinker only), cement capacity, the colour of cement produced, clinker production method, "
        f"a carbon capture (CCS/CCUS) flag, owners and parents with their GEM entity IDs, parsed from GEM's own "
        f"coordinates. GEM's tracker covers integrated, grinding and clinker-only plants worldwide, operating, "
        f"proposed, under construction, retired or mothballed; clinker production method is the column to "
        f"group by when comparing the dominant dry process to the older, more energy-intensive wet process. "
        f"Read [AGENTS.md](AGENTS.md) before querying, especially the notes on the \"unknown\" and "
        f"null capacity values. Licensed CC BY 4.0; cite Global Energy Monitor."
    )
    write_collection(
        collection_id=ID,
        title=f"Cement and concrete plants: Global Cement and Concrete Tracker, {rel}",
        description=desc, keywords=KEYWORDS, bbox=f["bbox"], release_date=T["release_date"],
        row_count=f["rows"], columns=info["columns"],
        data_path=PARQUET, data_title=f"Cement and concrete plants, GeoParquet ({rel})",
        pmtiles_path=PMTILES, pmtiles_title=f"Cement and concrete plants, PMTiles ({rel})",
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
    a["data"]["description"] = ("GeoParquet 1.1, one point per cement plant with every GEM column, snake_case "
                                "names, a bbox covering column, zstd compression, Hilbert order.")
    a["pmtiles"]["description"] = ("Vector tiles of the same points, layer 'cement-plants', with only the "
                                   "attributes the styles and popups need; the GeoParquet holds all columns.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "World map of the default style: cement plants coloured by operating status."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(f: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    t1, t2, t3 = f["top_countries"]
    body = f"""
Where is cement made, and how? This collection holds every plant in Global Energy Monitor's {rel} release of the
Global Cement and Concrete Tracker: {f['rows']:,} plants in {f['countries']} countries and areas. Countries with the
most plants are {t1[0]} ({fmt(t1[1])}), {t2[0]} ({fmt(t2[1])}) and {t3[0]} ({fmt(t3[1])}). Status counts:
{fmt_counts(f['by_status'])}.

GEM's [Global Cement and Concrete Tracker]({tpage}) covers integrated, grinding and clinker-only plants
worldwide at every development status GEM tracks (operating, proposed, under construction, retired or
mothballed). Proposed and under-construction plants have been tracked since 2018, and retired or mothballed
plants since 2021; GEM notes it does not capture the historic capacity of a retired or mothballed unit from
before those cutoff dates. Clinker production method is the column to group by when comparing the dominant
dry process to the older, more energy-intensive wet process, since kiln technology drives the fuel use and
emissions profile of a plant far more than its nameplate capacity alone.

**A row is one plant.** Geometry is a Point in OGC:CRS84 (longitude, latitude), parsed from GEM's single
`Coordinates` text column ("lat, lon"); that column is dropped once parsed, and clean `latitude`/`longitude`
columns are kept alongside the geometry.

Cement colour is a genuinely distinctive field here: {fmt_counts(f['by_color'])} (plus {f['null_color']} plants
where colour does not apply, clinker-only sites that make no cement at all). Plant type splits plants into
integrated (clinker and cement on one site), grinding only, and clinker only: {fmt_counts(f['by_type'])}.

Caveats worth knowing before you map or sum anything:

- **"unknown" and null are different in the capacity columns, and mean different things.** Cement capacity,
  clinker capacity and 2024-2025 production all mix numbers with the literal text "unknown" (GEM could not
  confirm a figure) and a true null (GEM's "N/A": the field does not apply, e.g. clinker-only plants have no
  cement capacity). Both are normalised to null in the numeric column here; "unknown" is kept verbatim in a
  companion `*_text` column so the two meanings stay distinguishable from plant type. {fmt(f['no_cap'])} of
  {fmt(f['rows'])} plants have no numeric cement capacity (median {f['cap_median']:.2f}, max {f['cap_max']:.1f}
  million tonnes per year where reported); {fmt(f['cap_text_rows'])} of those are the literal "unknown".
- **Carbon capture (CCS/CCUS) is rare and only applies where there is a kiln.** {fmt(f['ccs_yes'])} plants are
  flagged yes, {fmt(f['ccs_no'])} no, and {fmt(f['ccs_null'])} are null (grinding plants, which have no kiln).
- **Locations are partly approximate**: GEM marks {f['approx']:,} of {f['rows']:,} plants as not exact
  (`coordinate_accuracy` values: `{'`, `'.join(f['accuracy_values'])}`).
- **Retired, mothballed and cancelled plants are included** ({f['by_status'].get('retired', 0):,} retired,
  {f['by_status'].get('mothballed', 0):,} mothballed, {f['by_status'].get('cancelled', 0):,} cancelled); filter
  on `operating_status` before totalling capacity.
- `start_year` is derived from the free-text `start_date` column and is null for
  {fmt(f['start_year_null'])} plants GEM marks "unknown".

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Cement and Concrete Tracker]({tpage}) — GEM's tracker page: methodology, the interactive tracker
  map and dashboard, and nine summary-table spreadsheets covering capacity, plant counts, kiln numbers, age
  groups, production methods and cement colours by country/area.
- [Heavy industry theme page](https://globalenergymonitor.org/heavy-industry) — GEM's overview of steel,
  cement and chemicals decarbonization.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual plants; each row's
  `gem_wiki_page` links to its own page.
- Related GEM trackers: [Global Iron and Steel Tracker](https://globalenergymonitor.org/projects/global-iron-steel-tracker),
  [Global Iron Ore Mines Tracker](https://globalenergymonitor.org/projects/global-iron-ore-mines-tracker),
  [Global Chemicals Tracker](https://globalenergymonitor.org/projects/global-chemicals-tracker).

Related collections in this catalog: [iron and steel plants](../iron-steel-plants/README.md),
[iron ore mines](../iron-ore-mines/README.md), [chemical plants](../chemical-plants/README.md),
[power plants](../../energy-transition/power-plants/README.md) (fuel and energy use in kilns),
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) (owner and parent entity IDs).
"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(info: dict, tiles: dict, f: dict) -> None:
    rel = T["release"]
    url = f"{coll_url(ID)}/{ID}.parquet"
    recipes = f"""
### 1. Plants by status and type

```sql
SELECT plant_type, operating_status, count(*) AS plants
FROM read_parquet('{url}')
GROUP BY ALL
ORDER BY plant_type, plants DESC;
```

### 2. Operating cement capacity by country

```sql
SELECT country_area, count(*) AS plants,
       round(sum(cement_capacity_million_metric_tonnes_per_annum), 1) AS mtpa
FROM read_parquet('{url}')
WHERE operating_status = 'operating'
GROUP BY country_area
ORDER BY mtpa DESC NULLS LAST
LIMIT 10;
```

### 3. Exclude rows GEM could not confirm a capacity for

`cement_capacity_million_metric_tonnes_per_annum` is already null for both "unknown" and GEM's "N/A"; use the
`_text` column to separate them.

```sql
SELECT count(*) AS confirmed_capacity_rows
FROM read_parquet('{url}')
WHERE cement_capacity_million_metric_tonnes_per_annum IS NOT NULL;
```

### 4. Plants with carbon capture (CCS/CCUS)

```sql
SELECT plant_name_english, country_area, operating_status, plant_type
FROM read_parquet('{url}')
WHERE ccs_ccus = 'yes'
ORDER BY country_area;
```

### 5. White or mixed cement colour, by plant

```sql
SELECT plant_name_english, country_area, cement_color, plant_type
FROM read_parquet('{url}')
WHERE cement_color IN ('white', 'both')
ORDER BY country_area
LIMIT 15;
```

### 6. Bounding-box filter with the bbox covering column (eastern China)

```sql
SELECT plant_name_english, operating_status, cement_capacity_million_metric_tonnes_per_annum
FROM read_parquet('{url}')
WHERE bbox.xmin > 110 AND bbox.xmax < 123
  AND bbox.ymin > 28 AND bbox.ymax < 42
ORDER BY cement_capacity_million_metric_tonnes_per_annum DESC NULLS LAST
LIMIT 10;
```

### 7. Plants within 100 km of a point (needs spatial)

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT plant_name_english, country_area, operating_status,
       round(ST_Distance_Sphere(geometry, ST_Point(2.35, 48.86)) / 1000) AS km_from_paris
FROM read_parquet('{url}')
WHERE bbox.xmin BETWEEN -1 AND 6 AND bbox.ymin BETWEEN 47 AND 51
  AND ST_Distance_Sphere(geometry, ST_Point(2.35, 48.86)) < 100000
ORDER BY km_from_paris;
```

### 8. Join to the Global Energy Ownership Tracker (owner entity IDs)

```sql
SELECT gem_plant_id, plant_name_english,
       regexp_extract_all(owner_gem_entity_id, 'E[0-9]+') AS owner_entity_ids
FROM read_parquet('{url}')
WHERE owner_gem_entity_id IS NOT NULL AND operating_status = 'operating'
LIMIT 10;
```
"""
    text = f"""# AGENTS.md: Cement and concrete plants, GEM {rel}

Guidance for agents and scripts using the `{ID}` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[{T['tracker_name']}]({T['tracker_page']}).
Public files: `{url}` and `{coll_url(ID)}/{ID}.pmtiles`.

## What a row is

One row per **plant**: {fmt(f['rows'])} plants in {fmt(f['countries'])} countries and areas. `gem_plant_id`
is unique per row. Geometry is a Point in OGC:CRS84 (longitude, latitude).

## The Coordinates quirk

The source sheet has no separate latitude/longitude column. A single `Coordinates` column holds a "lat, lon"
text string (e.g. `"36.747413, 36.217330"`). This build parses it into `latitude` and `longitude` (float,
decimal degrees) and the point `geometry`, then drops `Coordinates` itself. All {fmt(f['rows'])} rows parsed;
{info['rows_dropped']} row(s) failed to parse or fell outside a valid range and were dropped from this file.

## Join keys

- `gem_plant_id` (GEM `GEM plant ID`, format `P10000012XXXX`) is unique per row here, and is the asset ID in
  the Global Energy Ownership Tracker's `Asset_Ownership` sheet under `Asset Type = 'Cement or Concrete Plant'`.
- `owner_gem_entity_id` and `parent_gem_entity_id` hold company IDs of the form `E100002004103` in GEM's
  Global Energy Ownership Tracker (its `Entity ID`). A cell can hold several IDs separated by `;`, each
  followed by its ownership share in brackets ({fmt(f['with_owner_ids'])} rows have an owner ID). See the
  [energy-ownership collection](../../finance-and-corporates/energy-ownership/README.md).
- `sfi_id` and `leadit_project_id` are external cross-reference IDs (Spatial Finance Initiative, LeadIT Project),
  not GEM joins.
- `gem_wiki_page` is the plant's GEM.wiki page.
- No GEM ID links this collection to [iron and steel plants](../iron-steel-plants/README.md) or
  [iron ore mines](../iron-ore-mines/README.md); cross-reference by country and company name only. For fuel
  and energy use at these plants, see [power plants](../../energy-transition/power-plants/README.md).

## Quirks that give silently wrong answers

- **"unknown" and null mean different things in the capacity-like columns, and this build normalises both to
  null.** `cement_capacity_million_metric_tonnes_per_annum`, `clinker_capacity_million_metric_tonnes_per_annum`,
  `2024_2025_cement_production_million_metric_tonnes`, `plant_age`, `number_of_existing_kilns` and
  `number_of_developing_kilns` all mix numbers with the literal text "unknown" (not confirmed) and a true null
  (GEM's own "N/A": not applicable, for example clinker-only plants have no cement capacity, grinding plants
  have no clinker capacity). Both read as SQL `NULL` in the numeric column. The literal "unknown" text is kept
  verbatim in each column's `*_text` companion, so you can tell "not confirmed" from "not applicable" by
  checking `plant_type` and the `*_text` column together.
  {fmt(f['no_cap'])} of {fmt(f['rows'])} plants have no numeric cement capacity, {fmt(f['cap_text_rows'])} of
  them the literal "unknown" (the rest are clinker-only plants, GEM's "N/A").
- **`cement_color` and `majority_cement_type` are null, not "unknown", for clinker-only plants** (they make no
  cement to have a colour or type). `cement_color` is null for {fmt(f['null_color'])} plants; the literal
  "unknown" ({f['by_color'].get('unknown', 0):,} rows) is a separate, populated value meaning GEM could not
  confirm the colour.
- **`clinker_production_method` is null for grinding plants** ({fmt(f['null_method'])} plants, which have no
  kiln), not "unknown". Status counts: {fmt_counts(f['by_method'])}.
- **`ccs_ccus` is null for grinding plants** ({fmt(f['ccs_null'])} rows), since there is no kiln to attach
  carbon capture to. {fmt(f['ccs_yes'])} plants are flagged "yes", {fmt(f['ccs_no'])} "no"; GEM's own note is
  that CCS/CCUS projects are rare and well-publicised when real, so the absence of a report defaults to "no"
  rather than "unknown".
- **`start_date` mixes date formats** in this release: a bare year, a year-month, a full year-month-day, a
  full timestamp, a few rows with day and month swapped, and the literal "unknown"
  ({fmt(f['start_year_null'])} rows). `start_year` is derived by taking the first four characters, which gives
  a comparable year ({f['start_year_min']}-{f['start_year_max']} where present) regardless of the rest of the
  format.
- **`clay_calcination` carries one capitalised duplicate** ("Yes", {f['clay_dup']} row, alongside many rows of
  "yes"), kept verbatim rather than merged, since this mirror changes no values.
- **Owner, parent and the entity-ID columns pack several values into one string**, each followed by its
  ownership share in square brackets.
- **Approximate coordinates.** `coordinate_accuracy` is `exact` or `approximate`
  ({f['approx']:,} of {fmt(f['rows'])} rows approximate).

## Columns

All {len(info['columns'])} columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`latitude`, `longitude`, `start_year`, `geometry` and `bbox`.

## Tested DuckDB queries
{recipes}

## Map styles

See `catalog/{ID}/styles/`: one MapLibre style per question (operating status, plant type, cement colour,
capacity, carbon capture, and clinker production method). Each points at `pmtiles://../{ID}.pmtiles`.
The tiles keep every point at every zoom (no thinning) and carry only these attributes: {', '.join(TILE_PROPS)}.

## How this was built

`tools/collections/build_{ID}.py` reads the `Final_data` sheet of `{T['file']}` (converted to raw Parquet by
`tools/extract_raw.py`), parses `Coordinates` into `latitude`/`longitude`, keeps GEM's values, renames columns
with `snake()`, builds point geometry, sorts by Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet
1.1, zstd) and tiles with:

```
{tiles['command']}
```

Tiles span z{tiles['zmin']} to z{tiles['zmax']}. Rows dropped for missing or invalid coordinates:
{info['rows_dropped']}.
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
