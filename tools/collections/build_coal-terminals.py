#!/usr/bin/env python3
"""Build the `coal-terminals` collection end to end.

    python tools/collections/build_coal-terminals.py

Reads staging/raw/<workbook>/Terminals.parquet (+ About.parquet for GEM's own
status definitions and units), and writes:

  staging/publish/coal-terminals/coal-terminals.parquet   GeoParquet 1.1
  staging/publish/coal-terminals/coal-terminals.pmtiles   tylertoo tiles
  catalog/coal-terminals/{collection.json,README.md,AGENTS.md,thumbnail.png}
  catalog/coal-terminals/styles/*.json

Nothing quoted in the docs is hard-coded: counts, dates and distributions are
computed here, release and file names come from tools/sources.json.

Null geometry decision: 2 of 521 rows carry the sentinel "-" for both
Latitude and Longitude instead of a coordinate. Following the precedent set
by gas-pipelines and oil-ngl-pipelines, these rows are KEPT with NULL
geometry and NULL bbox rather than dropped, so the row count here matches
GEM's workbook (521). The tiles skip them (tylertoo cannot place a point
with no coordinate); the GeoParquet keeps them.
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
from gemcommon import browser_url, coll_path  # noqa: E402
from gemcommon import catalog_dir, coll_url, publish_dir  # noqa: E402
from gemcommon import RAW, snake, tracker, write_collection, write_readme  # noqa: E402

ID = "coal-terminals"
T = tracker(ID)
BIN = Path(sys.executable).parent
RAW_DIR = RAW / Path(T["file"]).stem
RAW_SHEET = RAW_DIR / "Terminals.parquet"
RAW_ABOUT = RAW_DIR / "About.parquet"
OUT = publish_dir(ID)
PARQUET = OUT / f"{ID}.parquet"
PMTILES = OUT / f"{ID}.pmtiles"
CDIR = catalog_dir(ID)
TMP = ROOT / "staging" / "tmp" / ID
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"

# Headers whose cells use GEM's own sentinel for "not reported" instead of a
# blank cell. try_cast turns the sentinel into NULL; nothing else in these
# columns is non-numeric, so no companion "_text" column is needed (checked
# against the raw sheet before writing this builder).
SENTINEL_NUMERIC = {"Capacity (Mt)": "*", "Start Year": "-", "Retired Year": "-"}

# What the mirror adds to GEM's own definition (or the lack of one) for a
# column. Never a new meaning, only an explanation of what is in the cell.
NOT_DEFINED = {
    "Coal Terminal Name": "GEM's About sheet does not define this column. It holds the terminal's primary name.",
    "Coal Terminal Name (detail or other)": (
        "GEM's About sheet does not define this column. It holds a secondary name, alias or detail GEM "
        "records for the terminal, where one exists."),
    "Parent Port Name": (
        "GEM's About sheet does not define this column. It holds the name of the port the terminal sits "
        "within, as GEM gives it."),
    "Wiki URL": (
        "GEM's About sheet does not define this column. It holds a URL on GEM.wiki with background and "
        "references (About sheet Note 3)."),
    "Project Type": (
        "GEM's About sheet does not define this column. The only value in this release is \"Expansion\", "
        "flagging an expansion of an existing terminal. Null means GEM did not flag the row, not that GEM "
        "confirmed a new terminal."),
    "Owner": "GEM's About sheet does not define this column. It holds the company or companies GEM records as owner, as free text.",
    "Product Type": (
        "GEM's About sheet does not define this column. It holds what the terminal moves: Coal, All Cargo "
        "(coal plus other bulk cargo) or Dry Bulk."),
    "Terminal Type": (
        "GEM's About sheet does not define this column. It holds which trade flows the terminal serves "
        "(Exports, Imports, Domestic), comma-separated where more than one applies. The same combination is "
        "sometimes written in a different word order or with a trailing comma or space. See the derived "
        "terminal_type_combo column for a normalized version used for styling."),
    "Start Year": "GEM's About sheet does not define this column. It holds the year the terminal started or is planned to start.",
    "Retired Year": "GEM's About sheet does not define this column. It holds the year the terminal retired, where GEM records one.",
    "Location": "GEM's About sheet does not define this column. It holds the place name GEM gives for the terminal.",
    "State/Province": "GEM's About sheet does not define this column. It holds the state or province name GEM gives for the terminal.",
    "Country/Area": "GEM's About sheet does not define this column. It holds the country or area name GEM gives for the terminal.",
    "Subregion": "GEM's About sheet does not define this column. It holds a subregion name such as \"Eastern Asia\".",
    "Region": "GEM's About sheet does not define this column. It holds a region name such as \"Asia\".",
    "Location Accuracy": "GEM's About sheet does not define this column. It holds whether the coordinates are Exact or Approximate.",
    "Coal Source": (
        "GEM's About sheet does not define this column. It holds the country or countries GEM records as "
        "the source of coal the terminal handles, as free text. A literal \"-\" (5 rows) is GEM's own "
        "sentinel for unknown within this text column and is kept verbatim. This mirror changes no "
        "values in text columns."),
    "GEM Terminal ID": (
        "GEM's About sheet does not define this column. It identifies the whole terminal and repeats across "
        "every unit or phase row of that terminal."),
    "GEM Unit/Phase ID": "GEM's About sheet does not define this column. It is unique per row of this collection.",
}

DERIVED = [
    ("terminal_type_combo", "string",
     "Derived. Normalizes \"Terminal Type\": splits the comma-separated value, trims whitespace, drops empty "
     "parts, removes duplicates and sorts the remaining parts alphabetically, so combinations written in a "
     "different word order or with stray punctuation collapse to one value. Used for map styling. Null where "
     "Terminal Type is null or GEM's own sentinel \"-\". Source column: \"Terminal Type\"."),
]


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


def about_section(con, marker: str) -> dict[str, str]:
    """key -> value rows directly under a one-cell marker row in the About sheet, up to the next blank row."""
    rows = con.execute(f"SELECT * FROM read_parquet('{RAW_ABOUT.as_posix()}')").fetchall()
    start = next(i for i, r in enumerate(rows) if r[0] == marker)
    out: dict[str, str] = {}
    for r in rows[start + 1:]:
        if r[0] is None:
            break
        out[r[0].strip()] = (r[1] or "").strip()
    return out


def build_parquet() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")
    src = RAW_SHEET.as_posix()
    raw_cols = con.execute(f"DESCRIBE SELECT * FROM '{src}'").fetchall()
    log(f"raw sheet: {len(raw_cols)} columns")

    status_defs = about_section(con, "Status Definitions")
    units = about_section(con, "Units")

    n_raw = con.execute(f"SELECT count(*) FROM '{src}'").fetchone()[0]
    bad = con.execute(
        f"""SELECT count(*) FROM '{src}' WHERE try_cast("Latitude" AS DOUBLE) IS NULL
            OR try_cast("Longitude" AS DOUBLE) IS NULL
            OR try_cast("Latitude" AS DOUBLE) NOT BETWEEN -90 AND 90
            OR try_cast("Longitude" AS DOUBLE) NOT BETWEEN -180 AND 180"""
    ).fetchone()[0]
    log(f"rows in sheet {n_raw}; rows with missing/invalid coordinates (kept, NULL geometry): {bad}")

    for header, sentinel in SENTINEL_NUMERIC.items():
        nonnum = con.execute(
            f'SELECT count(*) FROM \'{src}\' WHERE "{header}" IS NOT NULL '
            f'AND "{header}" <> \'{sentinel}\' AND try_cast("{header}" AS DOUBLE) IS NULL'
        ).fetchone()[0]
        if nonnum:
            raise SystemExit(f'"{header}" has {nonnum} non-numeric value(s) other than the {sentinel!r} sentinel')

    select, cols = [], []

    def add(sql, name, typ, desc):
        select.append(f'{sql} AS "{name}"')
        cols.append({"name": name, "type": typ, "description": desc})

    for header, dtype, *_ in raw_cols:
        if header in ("Latitude", "Longitude"):
            continue
        name = snake(header)
        q = f'"{header}"'
        if header == "Status":
            vals = ", ".join(f"{k}: {v}" for k, v in status_defs.items())
            desc = f'GEM\'s Status Definitions (About sheet): {vals} Source column: "{header}".'
        elif header == "Capacity (Mt)":
            unit = units.get("Mt", "Million tonnes")
            desc = (f'Capacity in Mt (GEM\'s Units section defines Mt as "{unit}"). GEM\'s own sentinel "*" '
                     f'(see AGENTS.md) marks capacity not reported and becomes NULL here. Source column: "{header}".')
        else:
            desc = NOT_DEFINED.get(header, "GEM's About sheet does not define this column.") + f' Source column: "{header}".'
        if header in SENTINEL_NUMERIC:
            add(f"try_cast({q} AS DOUBLE)", name, "float64", desc)
        elif dtype == "DOUBLE":
            add(q, name, "float64", desc)
        else:
            add(q, name, "string", desc)

    # Derived columns (marked "Derived." in their descriptions).
    normalize_sql = (
        "CASE WHEN \"Terminal Type\" IS NULL OR trim(\"Terminal Type\") = '-' THEN NULL ELSE list_aggr("
        "list_sort(list_distinct(list_filter(list_transform(string_split(\"Terminal Type\", ','), "
        "x -> trim(x)), x -> x <> ''))), 'string_agg', ', ') END"
    )
    derived_sql = {"terminal_type_combo": normalize_sql}
    for name, typ, desc in DERIVED:
        add(derived_sql[name], name, typ, desc)

    geom_sql = (
        'CASE WHEN try_cast("Latitude" AS DOUBLE) IS NULL OR try_cast("Longitude" AS DOUBLE) IS NULL '
        'THEN NULL ELSE ST_AsWKB(ST_Point(try_cast("Longitude" AS DOUBLE), try_cast("Latitude" AS DOUBLE))) END'
    )
    tmp_in = TMP / "unsorted.parquet"
    con.execute(
        f"""COPY (SELECT {', '.join(select)}, {geom_sql} AS geometry FROM '{src}')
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
                                "GEM's own coordinates. NULL for rows where GEM recorded the sentinel \"-\" "
                                "instead of a coordinate (kept so the row count matches GEM's workbook). "
                                'Source columns: "Longitude", "Latitude" (both dropped from this file).'})
    cols.append({"name": "bbox", "type": "struct",
                 "description": "Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax) "
                                "of geometry. For a point it repeats the coordinates. NULL where geometry is "
                                "NULL. Use it to filter by bounding box."})
    return {"columns": cols, "rows_kept_null_geom": bad, "rows_in": n_raw}


# ---------------------------------------------------------------------------
# Part 2: PMTiles
# ---------------------------------------------------------------------------
TILE_PROPS = [
    "coal_terminal_name", "parent_port_name", "gem_terminal_id", "gem_unit_phase_id", "country_area",
    "status", "terminal_type", "terminal_type_combo", "product_type", "capacity_mt", "location_accuracy",
]


def tile_command() -> list[str]:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN / "tylertoo"), "tiles", str(PARQUET), str(PMTILES),
        "--layer-name", ID, "--max-zoom", "auto:12",
        # 521 rows: keep every point at every zoom, bigger terminals win any ties
        "--no-density-drop", "--point-thinning", "0",
        "--sort-key", "capacity_mt", "--sort-direction", "desc",
        "--feature-order", "capacity_mt:desc",
        "--name", "GEM coal terminals",
        "--description", f"{T['tracker_name']}, {T['release']} release, one point per coal terminal unit or phase",
        "--attribution", ATTRIBUTION,
        "--spill-dir", str(spill), "--memory-limit", "700MB", "-f",
    ]
    for p in TILE_PROPS:
        cmd += ["--include-property", p]
    return cmd


def build_tiles() -> dict:
    cmd = tile_command()
    log("tylertoo: " + " ".join(cmd))
    r = subprocess.run(cmd, check=True, capture_output=True, text=True)
    if r.stderr.strip():
        log("tylertoo stderr: " + r.stderr.strip()[:400])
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
# Steel grey-blue to near-black, with one warm accent reserved for the single
# most salient class (Operating, in the status style). Checked against
# `grep -ho "#[0-9a-fA-F]\{6\}" catalog/*/styles/*.json | sort -u` before use:
# none of these hexes are reused from coal-mines or power-plants.
GREY_LIGHTEST = "#e3e7ea"
GREY_LIGHT = "#a9b4bd"
GREY_LIGHT_MID = "#c6cdd3"   # interpolated: GREY_LIGHTEST x GREY_LIGHT
GREY_MID = "#6b7a85"
GREY_MID_DARK = "#53606a"   # interpolated: GREY_MID x GREY_DARK
GREY_DARK = "#3b474f"
GREY_DARK_DARKEST = "#283137"  # interpolated: GREY_DARK x GREY_DARKEST
GREY_DARKEST = "#151b1f"
ACCENT = "#e6ab02"
NO_DATA = "#d9d4c9"  # warm neutral, off the blue-grey ramp: "not reported", not a class

GLYPHS = "https://protomaps.github.io/basemaps-assets/fonts/{fontstack}/{range}.pbf"
STROKE = "#1b2227"
CAP = ["coalesce", ["get", "capacity_mt"], 3]


def cap_radius(z_small_mid_big):
    """Radius in px that grows with zoom and, within each zoom, with capacity (Mt)."""
    out = ["interpolate", ["linear"], ["zoom"]]
    for z, (lo, mid, hi) in z_small_mid_big:
        out += [z, ["interpolate", ["linear"], CAP, 0, lo, 10, mid, 60, hi]]
    return out


RADIUS_CAP = cap_radius([(1, (1.5, 2.5, 4)), (5, (3, 5, 9)), (9, (5, 9, 16))])
SORT_SMALL_ON_TOP = ["-", 0, CAP]


def style(name: str, layers: list[dict]) -> dict:
    return {
        "version": 8,
        "name": name,
        "metadata": {"portolan:collection": ID},
        "sources": {ID: {"type": "vector", "url": f"pmtiles://../{PMTILES.name}",
                         "attribution": ATTRIBUTION}},
        "layers": layers,
    }


def circle(layer_id, color, radius=None, opacity=0.85, sort=None, flt=None, stroke_w=0.7,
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
             "layout": {"circle-sort-key": sort if sort is not None else SORT_SMALL_ON_TOP}}
    if flt:
        layer["filter"] = flt
    return layer


def match(field, pairs, fallback=NO_DATA):
    expr = ["match", ["get", field]]
    for k, v in pairs:
        expr += [k, v]
    return expr + [fallback]


def rank_sort(order: list[str]):
    """circle-sort-key from a list of values, first = drawn on top."""
    expr = ["match", ["get", "status"]]
    for i, v in enumerate(order):
        expr += [v, len(order) - i]
    return expr + [0]


STATUS_ORDER = ["Operating", "Construction", "Proposed", "Shelved", "Cancelled", "Retired", "Mothballed"]
STATUS_COLORS = {
    "Operating": ACCENT, "Construction": GREY_DARK, "Proposed": GREY_LIGHT, "Shelved": GREY_MID,
    "Cancelled": GREY_LIGHTEST, "Retired": GREY_DARKEST, "Mothballed": GREY_DARK_DARKEST,
}
TERMINAL_TYPE_COLORS = {
    "Exports": GREY_DARK, "Imports": GREY_MID, "Domestic": GREY_LIGHT,
    "Exports, Imports": GREY_DARKEST, "Domestic, Imports": GREY_MID_DARK,
    "Domestic, Exports": GREY_LIGHT_MID, "Domestic, Exports, Imports": GREY_LIGHTEST,
}
PRODUCT_TYPE_COLORS = {"Coal": GREY_DARKEST, "All Cargo": GREY_MID, "Dry Bulk": GREY_LIGHT}
CAP_BANDS = [(0, GREY_LIGHTEST), (2, GREY_LIGHT_MID), (5, GREY_LIGHT), (10, GREY_MID),
             (25, GREY_DARK), (60, GREY_DARKEST)]

STYLES = [
    {"file": "status.json", "default": True,
     "title": "Development status",
     "description": "Gold marks operating terminals. Shades of steel grey-blue to near-black mark construction, proposed, shelved, cancelled, retired and mothballed terminals. Size follows capacity in Mt."},
    {"file": "terminal-type.json", "default": False,
     "title": "Terminal type (export, import, domestic)",
     "description": "Colour is the normalized set of trade flows the terminal serves (terminal_type_combo): export, import, domestic, or a combination of two or three."},
    {"file": "product-type.json", "default": False,
     "title": "Product type",
     "description": "Near-black marks terminals that move Coal, grey marks All Cargo (coal plus other bulk cargo) and light grey marks Dry Bulk."},
    {"file": "capacity.json", "default": False,
     "title": "Capacity (million tonnes)",
     "description": "Darker, larger dots are bigger terminals on GEM's Capacity (Mt) scale. A separate light warm-grey dot marks terminals with no capacity reported."},
]


def write_styles() -> None:
    sd = CDIR / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    out = {}
    out["status.json"] = style("Coal terminals by development status", [circle(
        "terminals", match("status", [(s, STATUS_COLORS[s]) for s in STATUS_ORDER]),
        opacity=0.85, sort=rank_sort(STATUS_ORDER))])
    out["terminal-type.json"] = style("Coal terminals by terminal type", [circle(
        "terminals", match("terminal_type_combo", list(TERMINAL_TYPE_COLORS.items())), opacity=0.85)])
    out["product-type.json"] = style("Coal terminals by product type", [circle(
        "terminals", match("product_type", list(PRODUCT_TYPE_COLORS.items())), opacity=0.85)])
    has_cap = ["has", "capacity_mt"]
    cap_expr = ["step", ["get", "capacity_mt"], CAP_BANDS[0][1]]
    for edge, col in CAP_BANDS[1:]:
        cap_expr += [edge, col]
    out["capacity.json"] = style("Coal terminals by capacity (Mt)", [
        circle("no-capacity", NO_DATA, radius=["interpolate", ["linear"], ["zoom"], 1, 1.5, 5, 3, 9, 5],
               opacity=0.6, stroke_w=0.4, stroke_op=0.5, flt=["!", has_cap]),
        circle("terminals", cap_expr, opacity=0.88, flt=has_cap)])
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
    f["terminals"] = q(con, f"SELECT count(DISTINCT gem_terminal_id) FROM '{p}'")[0][0]
    f["countries"] = q(con, f"SELECT count(DISTINCT country_area) FROM '{p}'")[0][0]
    f["by_status"] = dict(q(con, f"SELECT status, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_product"] = dict(q(con, f"SELECT product_type, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_type_combo"] = dict(q(con, f"SELECT terminal_type_combo, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["bbox"] = list(q(con, f"SELECT min(bbox.xmin),min(bbox.ymin),max(bbox.xmax),max(bbox.ymax) FROM '{p}'")[0])
    f["no_cap"] = q(con, f"SELECT count(*) FROM '{p}' WHERE capacity_mt IS NULL")[0][0]
    f["cap_median"], f["cap_max"] = q(con, f"SELECT median(capacity_mt), max(capacity_mt) FROM '{p}'")[0]
    f["no_start_year"] = q(con, f"SELECT count(*) FROM '{p}' WHERE start_year IS NULL")[0][0]
    f["with_retired_year"] = q(con, f"SELECT count(*) FROM '{p}' WHERE retired_year IS NOT NULL")[0][0]
    f["location_accuracy"] = dict(q(con, f"SELECT location_accuracy, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["approx"] = q(con, f"SELECT count(*) FROM '{p}' WHERE location_accuracy = 'Approximate'")[0][0]
    f["multi_unit_terminals"] = q(
        con, f"SELECT count(*) FROM (SELECT gem_terminal_id FROM '{p}' GROUP BY 1 HAVING count(*)>1)")[0][0]
    f["null_geom"] = q(con, f"SELECT count(*) FROM '{p}' WHERE geometry IS NULL")[0][0]
    f["null_geom_names"] = [r[0] for r in q(con, f"SELECT coal_terminal_name FROM '{p}' WHERE geometry IS NULL ORDER BY 1")]
    f["coal_source_sentinel"] = q(con, f"SELECT count(*) FROM '{p}' WHERE coal_source = '-'")[0][0]
    f["expansion"] = q(con, f"SELECT count(*) FROM '{p}' WHERE project_type = 'Expansion'")[0][0]
    f["top_countries"] = q(con, f"SELECT country_area, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3")
    f["op_capacity"] = q(con, f"SELECT round(sum(capacity_mt), 1) FROM '{p}' WHERE status = 'Operating'")[0][0]
    f["terminal_type_raw_distinct"] = q(con, f"SELECT count(DISTINCT terminal_type) FROM '{p}'")[0][0]
    f["terminal_type_combo_distinct"] = q(
        con, f"SELECT count(DISTINCT terminal_type_combo) FROM '{p}' WHERE terminal_type_combo IS NOT NULL")[0][0]
    f["terminal_type_null"] = q(con, f"SELECT count(*) FROM '{p}' WHERE terminal_type_combo IS NULL")[0][0]
    return f


def fmt_counts(d: dict) -> str:
    return ", ".join(f"{k} {v:,}" for k, v in d.items())


def fmt_combo_counts(d: dict) -> str:
    """Like fmt_counts, but quotes each key so combo values with their own embedded commas stay readable."""
    return ", ".join((f"null {v:,}" if k is None else f'"{k}" {v:,}') for k, v in d.items())


def fmt(n) -> str:
    return f"{n:,}"


# ---------------------------------------------------------------------------
# Part 5: collection.json, README, AGENTS
# ---------------------------------------------------------------------------
KEYWORDS = ["coal terminal", "coal export terminal", "coal import terminal", "coal port",
            "bulk terminal", "coal", "coal trade", "energy infrastructure", "Global Energy Monitor",
            "Global Coal Terminals Tracker"]


def write_docs(info: dict, tiles: dict, f: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    status_txt = fmt_counts(f["by_status"])
    desc = (
        f"{f['rows']:,} coal terminal units or phases from the [Global Coal Terminals Tracker]({tpage}) of "
        f"[Global Energy Monitor](https://globalenergymonitor.org/), {rel} release: terminals of 1 million "
        f"tonnes capacity or more, grouped into {f['terminals']:,} terminals in {f['countries']} countries "
        f"and areas. GEM's tracker catalogues import, export and domestic coal terminals worldwide, "
        f"including each terminal's capacity and development status; GEM documents its inclusion criteria "
        f"and research process on the tracker page. Each row carries GEM's status ({status_txt}), terminal "
        f"type (export, import, domestic, or a combination), product type, capacity in Mt and location "
        f"accuracy, at GEM's own coordinates. "
        f"Open it in the [data browser]({browser_url(coll_path(ID) + '/collection.json')}). "
        f"Read [AGENTS.md](AGENTS.md) before querying, especially the notes on sentinel values and the two "
        f"rows with no coordinates. Licensed CC BY 4.0. Cite Global Energy Monitor."
    )
    write_collection(
        collection_id=ID,
        title=f"Coal terminals: Global Coal Terminals Tracker, {rel}",
        description=desc, keywords=KEYWORDS, bbox=f["bbox"], release_date=T["release_date"],
        row_count=f["rows"], columns=info["columns"],
        data_path=PARQUET, data_title=f"Coal terminals, GeoParquet ({rel})",
        pmtiles_path=PMTILES, pmtiles_title=f"Coal terminals, PMTiles ({rel})",
        styles=[{k: s[k] for k in ("file", "title", "description", "default")} for s in STYLES],
        extra_links=[
            {"rel": "related", "href": "https://globalenergymonitor.org/coal",
             "type": "text/html", "title": "Coal theme, Global Energy Monitor"},
            {"rel": "related", "href": "https://www.gem.wiki",
             "type": "text/html", "title": "GEM.Wiki"},
        ],
    )
    patch_collection()
    log("wrote collection.json")
    write_agents(info, tiles, f)
    write_readme_file(f)


def patch_collection() -> None:
    """Post-process what write_collection cannot take: the web-map-links extension that the
    rel:'pmtiles' link needs, and descriptions for the data, tiles and thumbnail assets."""
    path = CDIR / "collection.json"
    c = json.loads(path.read_text())
    ext = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"
    if ext not in c["stac_extensions"]:
        c["stac_extensions"].append(ext)
    a = c["assets"]
    a["data"]["description"] = ("GeoParquet 1.1, one point per coal terminal unit or phase with every GEM "
                                "column, snake_case names, a bbox covering column, zstd compression, Hilbert "
                                "order. 2 rows carry NULL geometry and NULL bbox (see AGENTS.md).")
    a["pmtiles"]["description"] = ("Vector tiles of the same points, layer 'coal-terminals', with only the "
                                   "attributes the styles and popups need. The GeoParquet holds all columns. "
                                   "The 2 rows with no coordinates are not in the tiles.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "World map of the default style: coal terminals coloured by development status, gold marking operating terminals."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(f: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    t1, t2, t3 = f["top_countries"]
    body = f"""
Where is coal being exported, imported or moved domestically through terminals? This collection holds every
coal terminal of 1 million tonnes capacity or more in Global Energy Monitor's {rel} release of the Global Coal
Terminals Tracker: {f['rows']:,} rows at {f['terminals']:,} terminals in {f['countries']} countries and areas.
Countries with the most rows are {t1[0]} ({fmt(t1[1])}), {t2[0]} ({fmt(t2[1])}) and {t3[0]} ({fmt(t3[1])}).
Status counts: {fmt_counts(f['by_status'])}.

GEM's [Global Coal Terminals Tracker]({tpage}) catalogues import, export and domestic coal terminals
worldwide, including each terminal's capacity and development status. GEM documents its inclusion
criteria, research process and terminology on the tracker page; this mirror does not restate them. This
collection sits alongside the mines that supply this coal and the plants that burn it: see
[coal mines](../coal-mines/README.md) and, for coal-fired power, the coal rows of
[power plants](../../energy-transition/power-plants/README.md) (GEM's Global Coal Plant Tracker is not a
separate collection in this catalog).

**A row is one unit or phase of a terminal**, not always a whole terminal. Units of the same terminal share
`gem_terminal_id`. `gem_unit_phase_id` is unique per row. {fmt(f['multi_unit_terminals'])} terminals have more
than one row. Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's Latitude and Longitude.
Those two columns are not kept in the file.

Caveats worth knowing before you map or sum anything:

- **Two rows have no coordinates.** GEM recorded the sentinel `-` for both Latitude and Longitude for
  {f['null_geom']} rows ({', '.join(f['null_geom_names'])}). They are **kept**, with NULL `geometry` and NULL
  `bbox`, so the row count here matches GEM's workbook. The tiles do not include them.
- **Capacity uses a sentinel.** `capacity_mt` is NULL for {fmt(f['no_cap'])} rows where GEM recorded `*`
  instead of a number (median {f['cap_median']:.1f}, max {f['cap_max']:.0f} Mt where reported). Reference sum
  this release: operating capacity {fmt(f['op_capacity'])} Mt.
- **Start Year and Retired Year use the same sentinel.** `-` means not reported. {fmt(f['no_start_year'])} of
  {fmt(f['rows'])} rows have no `start_year`. Only {fmt(f['with_retired_year'])} rows have a `retired_year`.
- **Terminal type needs normalizing.** `terminal_type` ({f['terminal_type_raw_distinct']} distinct raw values)
  writes the same combination of export, import and domestic in different word orders or with stray
  punctuation. `terminal_type_combo` collapses this to {f['terminal_type_combo_distinct']} normalized values
  (plus {f['terminal_type_null']} null) and is the field the map styles use.
- **Locations are partly approximate**: {fmt_counts(f['location_accuracy'])}.

Tiles carry only the attributes the map styles and popups need. The GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Coal Terminals Tracker]({tpage}) — the tracker this collection mirrors.
- [Coal theme](https://globalenergymonitor.org/coal) — GEM's overview of coal mining, power, terminals and methane.
- GEM's interactive tracker map, embedded on the tracker page above (no separate stable URL).
- Summary tables: [Global Coal Terminal Capacity by Country](https://docs.google.com/spreadsheets/d/1CeehRR2QQCk_Rqp9ApriJQ5ra4K59fU8blQqTzzJVgs/edit?usp=sharing), [Number of Global Coal Terminals by Status](https://docs.google.com/spreadsheets/d/1ZDBFOySdksraf8C_m6x_K_g-Ax9TMqOKfmpGENsET6U/edit?gid=0#gid=0).
- [GEM.Wiki](https://www.gem.wiki)
- Related GEM trackers: [Global Coal Mine Tracker](https://globalenergymonitor.org/projects/global-coal-mine-tracker), mirrored here as [coal mines](../coal-mines/README.md); [Global Methane Emitters Tracker](https://globalenergymonitor.org/projects/global-methane-emitters-tracker), mirrored here as [methane emitters](../methane-emitters/README.md); [Global Coal Plant Tracker](https://globalenergymonitor.org/projects/global-coal-plant-tracker), mirrored in this catalog as the coal rows of [power plants](../../energy-transition/power-plants/README.md); [Global Coal Project Finance Tracker](https://globalenergymonitor.org/projects/global-coal-project-finance-tracker), mirrored here as [coal finance](../../finance-and-corporates/coal-finance/README.md).
"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(info: dict, tiles: dict, f: dict) -> None:
    rel = T["release"]
    url = f"{coll_url(ID)}/{ID}.parquet"
    recipes = f"""
### 1. Rows by status and product type

```sql
SELECT status, product_type, count(*) AS rows
FROM read_parquet('{url}')
GROUP BY ALL
ORDER BY status, rows DESC;
```

### 2. Operating capacity by country

```sql
SELECT country_area, count(DISTINCT gem_terminal_id) AS terminals,
       round(sum(capacity_mt), 1) AS operating_mt
FROM read_parquet('{url}')
WHERE status = 'Operating'
GROUP BY country_area
ORDER BY operating_mt DESC
LIMIT 10;
```

### 3. Terminal type, normalized

`terminal_type` writes the same mix of flows in different word orders. `terminal_type_combo` collapses
that to one value per combination.

```sql
SELECT terminal_type_combo, count(*) AS rows
FROM read_parquet('{url}')
GROUP BY 1
ORDER BY rows DESC;
```

### 4. Terminals with more than one row, rolled up

```sql
SELECT gem_terminal_id, any_value(coal_terminal_name) AS terminal, any_value(country_area) AS country,
       count(*) AS rows, round(sum(capacity_mt), 1) AS mt_all_rows,
       string_agg(DISTINCT status, ', ') AS statuses
FROM read_parquet('{url}')
GROUP BY gem_terminal_id
HAVING count(*) > 1
ORDER BY mt_all_rows DESC NULLS LAST
LIMIT 10;
```

### 5. The two rows with no coordinates

```sql
SELECT coal_terminal_name, country_area, status
FROM read_parquet('{url}')
WHERE geometry IS NULL;
```

### 6. Bounding-box filter with the bbox covering column (China coast)

```sql
SELECT coal_terminal_name, status, product_type, capacity_mt
FROM read_parquet('{url}')
WHERE bbox.xmin > 110 AND bbox.xmax < 125
  AND bbox.ymin > 20 AND bbox.ymax < 42
ORDER BY capacity_mt DESC NULLS LAST
LIMIT 10;
```

### 7. Terminals within 300 km of a point (needs spatial)

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT coal_terminal_name, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(103.8, 1.3)) / 1000) AS km_from_singapore
FROM read_parquet('{url}')
WHERE geometry IS NOT NULL
  AND bbox.xmin BETWEEN 95 AND 115 AND bbox.ymin BETWEEN -10 AND 10
  AND ST_Distance_Sphere(geometry, ST_Point(103.8, 1.3)) < 300000
ORDER BY km_from_singapore
LIMIT 10;
```
"""
    text = f"""# AGENTS.md: Coal terminals, GEM {rel}

Guidance for agents and scripts using the `{ID}` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[{T['tracker_name']}]({T['tracker_page']}).
Public files: `{url}` and `{coll_url(ID)}/{ID}.pmtiles`.

## What a row is

One row per **unit or phase** of a coal terminal of 1 million tonnes capacity or more. There are
{fmt(f['rows'])} rows and {fmt(f['terminals'])} terminals. {fmt(f['multi_unit_terminals'])} terminals have
more than one row, sharing `gem_terminal_id`. `gem_unit_phase_id` is unique per row. Geometry is a Point in
OGC:CRS84 (longitude, latitude), built from GEM's Latitude and Longitude. Those two columns are not kept in
the file.

## Join keys

- `gem_unit_phase_id` (GEM `GEM Unit/Phase ID`) is unique per row here.
- `gem_terminal_id` (GEM `GEM Terminal ID`) identifies the whole terminal and repeats across its rows.
- `wiki_url` is the terminal's GEM.wiki page. `owner`, `parent_port_name` and `coal_source` are free text,
  not GEM entity IDs. This release has no owner GEM entity ID column, unlike several newer trackers, so
  joining to the Global Energy Ownership Tracker by name only is name-matching, not an ID join. This
  catalog's [`energy-ownership`](../../finance-and-corporates/energy-ownership/README.md) collection
  carries that tracker's entity IDs.
- This collection does not join by ID to this catalog's [`coal-mines`](../coal-mines/README.md) or
  [`methane-emitters`](../methane-emitters/README.md) collections; each is a separate GEM tracker with its
  own ID scheme. Coal-fired power plants are not a separate collection here: GEM's Global Coal Plant
  Tracker is mirrored as the coal rows of
  [`power-plants`](../../energy-transition/power-plants/README.md). Project financing for terminals and
  the mines and plants behind them is in
  [`coal-finance`](../../finance-and-corporates/coal-finance/README.md).

## Quirks that give silently wrong answers

- **This is the oldest release in the catalog** (December 2024). Check `tools/check_releases.py` before
  assuming a newer release exists. Do not add release-monitoring logic in this builder.
- **Two rows have no coordinates.** GEM recorded its own sentinel `-` for both Latitude and Longitude for
  {fmt(f['null_geom'])} rows ({', '.join(f['null_geom_names'])}). Following the precedent of gas-pipelines
  and oil-ngl-pipelines, they are **kept** with NULL `geometry` and NULL `bbox` rather than dropped, so the
  row count matches GEM's workbook ({fmt(f['rows'])}). GeoParquet 1.1 and gpio accept NULL geometry. tylertoo
  skips these rows with a warning, so they are in the GeoParquet but not in the tiles.
- **Capacity uses a `*` sentinel.** `capacity_mt` is NULL for {fmt(f['no_cap'])} of {fmt(f['rows'])} rows
  where GEM recorded `*` instead of a number (median {f['cap_median']:.1f}, max {f['cap_max']:.0f} Mt where
  reported). Reference sum this release: operating capacity {fmt(f['op_capacity'])} Mt. No other non-numeric
  text appears in this column, so there is no `capacity_mt_text` companion.
- **Start Year and Retired Year use a `-` sentinel**, the same way. `-` becomes NULL on cast.
  {fmt(f['no_start_year'])} of {fmt(f['rows'])} rows have no `start_year`. Only {fmt(f['with_retired_year'])}
  rows have a `retired_year` (most terminals in this release are not retired).
- **`coal_source` keeps its own `-` sentinel verbatim**, because it is a text column, not cast to a number
  ({fmt(f['coal_source_sentinel'])} rows). This mirror changes no values in text columns, so `-` reads as a
  literal string there, meaning "not reported" per GEM, not NULL.
- **Terminal type needs normalizing before use as a legend field.** `terminal_type`
  ({f['terminal_type_raw_distinct']} distinct raw values) writes the same combination of Exports, Imports and
  Domestic in different word orders, with a trailing comma, or with a trailing space.
  `terminal_type_combo` splits, trims, dedupes and alphabetically sorts the parts, collapsing this to
  {f['terminal_type_combo_distinct']} normalized values ({fmt_combo_counts(f['by_type_combo'])}). Use it, not
  `terminal_type`, for grouping or styling.
- **`project_type` is a flag, not a full classification.** The only value in this release is `Expansion`
  ({fmt(f['expansion'])} rows). NULL means GEM did not flag the row as an expansion, not that GEM confirmed a
  new terminal.
- **Locations are partly approximate**: `location_accuracy` is `Exact` or `Approximate`
  ({fmt_counts(f['location_accuracy'])}).
- **Status Definitions are GEM's own**, quoted in full in the `status` column description in
  `table:columns` of [collection.json](collection.json): Proposed, Construction, Shelved, Cancelled,
  Operating, Mothballed, Retired. Cancelled, shelved and retired rows are included, so filter on `status`
  before totalling capacity.

## Columns

All {len(info['columns'])} columns, with types and GEM's own definitions where it gives one, are in
`table:columns` of [collection.json](collection.json). Columns whose description begins with `Derived.` are
not GEM's: `terminal_type_combo`, `geometry` and `bbox`.

## Tested DuckDB queries
{recipes}

## Map styles

See `catalog/{ID}/styles/`: status (default), terminal type, product type and capacity. Each points at
`pmtiles://../{ID}.pmtiles`. The tiles keep every point at every zoom (no thinning, 521 rows) and carry only
these attributes: {', '.join(TILE_PROPS)}.

## How this was built

`tools/collections/build_{ID}.py` reads the `Terminals` sheet of `{T['file']}` (converted to raw Parquet by
`tools/extract_raw.py`), casts `Latitude`/`Longitude` and the sentinel-bearing numeric columns with
`try_cast`, renames columns with `snake()`, builds point geometry (NULL where no coordinate exists), sorts
by Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
{tiles['command']}
```

Tiles span z{tiles['zmin']} to z{tiles['zmax']}. Rows kept with NULL geometry (not dropped):
{info['rows_kept_null_geom']}. Release mirrored: {rel} (GEM file created {T['release_date']}). License CC BY
4.0, attribution "Global Energy Monitor".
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
