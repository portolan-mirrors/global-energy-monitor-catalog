#!/usr/bin/env python3
"""Build the `chemical-plants` collection end to end.

    python tools/collections/build_chemical-plants.py

Reads staging/raw/<workbook>/Plant_Data.parquet (+ Chemical_Capacities.parquet
for per-product capacity, + Metadata.parquet for GEM's own column definitions),
and writes:

  staging/publish/chemical-plants/chemical-plants.parquet   GeoParquet 1.1
  staging/publish/chemical-plants/chemical-plants.pmtiles   tylertoo tiles
  catalog/chemical-plants/{collection.json,README.md,AGENTS.md,thumbnail.png}
  catalog/chemical-plants/styles/*.json

Nothing quoted in the docs is hard-coded: counts, dates and distributions are
computed here, release and file names come from tools/sources.json.

Layer decision: one row per plant, from `Plant_Data`. The companion sheet
`Chemical_Capacities` holds the per-product capacity rows (1,320 plants but
2,475 rows, since a plant can make several of GEM's eight tracked chemicals
at once). It has no coordinates and no row per plant, so it cannot be a
second map layer; instead this builder aggregates it, per plant, into four
derived columns (`primary_product_group`, `product_groups`,
`n_chemical_products`, `total_capacity_ttpa`, `operating_capacity_ttpa`).
See AGENTS.md for the full reasoning and the exact aggregation.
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
from gemcommon import browser_url, coll_path  # noqa: E402
from gemcommon import catalog_dir, coll_url, publish_dir  # noqa: E402
from gemcommon import raw_dir, snake, tracker, write_collection, write_readme  # noqa: E402

ID = "chemical-plants"
T = tracker(ID)
BIN = Path(sys.executable).parent
RAW_DIR = raw_dir(ID)
RAW_SHEET = RAW_DIR / "Plant_Data.parquet"
RAW_CAPACITIES = RAW_DIR / "Chemical_Capacities.parquet"
RAW_METADATA = RAW_DIR / "Metadata.parquet"
OUT = publish_dir(ID)
PARQUET = OUT / f"{ID}.parquet"
PMTILES = OUT / f"{ID}.pmtiles"
CDIR = catalog_dir(ID)
TMP = ROOT / "staging" / "tmp" / ID
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"

YEAR_RE = re.compile(r"\| Year$")  # matches "...Date | Year", not "...Date | Part of Year"
YEAR_NOTE = "Stored as integer (a year)."

# What the mirror adds to GEM's own definition of a column. Never a new meaning.
ADDENDA = {
    "Owner GEM Entity ID": "Entity IDs are separated by semicolons, with the ownership percentage in square brackets where GEM gives one. Join key to the Global Energy Ownership Tracker 'Entity ID'.",
    "Parent GEM Entity ID": "Entity IDs are separated by semicolons, with the ownership percentage in square brackets where GEM gives one. Join key to the Global Energy Ownership Tracker 'Entity ID'.",
    "GEM Plant ID": "Join key to the Global Energy Ownership Tracker's Asset_Ownership sheet, under Asset Type 'Chemicals'.",
    "GEM Wiki Page": "A URL on GEM.wiki.",
    "SFI ID": "Populated only for plants also tracked by the Spatial Finance Initiative's Global Ethylene Production Database. Most plants have none.",
}

DERIVED = [
    ("latitude", "float64",
     'Derived. Decimal degrees, parsed from the first number in GEM\'s "lat, lon" Coordinates string. '
     'Source column: "Coordinates" (dropped from this file). See also longitude and geometry.'),
    ("longitude", "float64",
     'Derived. Decimal degrees, parsed from the second number in GEM\'s "lat, lon" Coordinates string. '
     'Source column: "Coordinates" (dropped from this file). See also latitude and geometry.'),
    ("primary_product_group", "string",
     "Derived, for map styling. One of GEM's four product groups ('ammonia', 'methanol', 'olefins', "
     "'aromatics') when every row this plant has in the Chemical_Capacities sheet shares one Product "
     "Group, otherwise 'mixed'. Chemical_Capacities is not otherwise republished here (see AGENTS.md). "
     "This column, product_groups and n_chemical_products are rolled up from it by GEM Plant ID. "
     'Source columns: Chemical_Capacities "Product Group".'),
    ("product_groups", "string",
     "Derived. The distinct Product Group values this plant has in Chemical_Capacities, semicolon-"
     "joined in alphabetical order (e.g. 'ammonia;methanol' for a plant making both). Carries more "
     "detail than primary_product_group, which collapses more than one group to 'mixed'. "
     'Source columns: Chemical_Capacities "Product Group".'),
    ("n_chemical_products", "int32",
     "Derived. Count of distinct specific chemicals (GEM's Product column, e.g. ethylene, ammonia, "
     "benzene) this plant has a capacity row for in Chemical_Capacities, any capacity status. "
     'Source columns: Chemical_Capacities "Product".'),
    ("total_capacity_ttpa", "float64",
     "Derived. Sum of Capacity (ttpa) across every row this plant has in Chemical_Capacities, any "
     "capacity status (operating, announced, construction, developing, mothballed, cancelled, "
     "retired, or the pre-retirement variants), so it mixes built and planned capacity. Null where "
     "every one of the plant's capacity rows is itself null. GEM's own note on Capacity (ttpa): a "
     "blank cell means capacity is known to exist for that chemical but the exact value could not be "
     "determined, not that no capacity exists. This sum inherits that caveat, so a non-null total can "
     "still understate the plant's real capacity. Filter on operating_status or use "
     'operating_capacity_ttpa before totalling built capacity. Source columns: Chemical_Capacities '
     '"Capacity (ttpa)".'),
    ("operating_capacity_ttpa", "float64",
     "Derived. Sum of Capacity (ttpa) across this plant's Chemical_Capacities rows whose Capacity "
     "Status is 'operating'. Null where the plant has no operating capacity row, or every one of its "
     "operating rows has a null capacity (same caveat as total_capacity_ttpa). "
     'Source columns: Chemical_Capacities "Capacity (ttpa)", "Capacity Status".'),
]


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


def gem_dictionary() -> dict[str, str]:
    """Column Name -> Description, read from Metadata's two data-dictionary tabs
    ("Plant Data" and "Chemical Capacities"), each a block starting at a
    "Column Name" header row and running until the next blank row."""
    df = pd.read_parquet(RAW_METADATA)
    rows = df.values.tolist()
    out: dict[str, str] = {}
    i = 0
    while i < len(rows):
        b = rows[i][1]
        if isinstance(b, str) and b.strip() == "Column Name":
            j = i + 1
            while j < len(rows) and isinstance(rows[j][1], str) and rows[j][1].strip():
                name = rows[j][1].strip()
                desc = rows[j][2].strip() if isinstance(rows[j][2], str) else ""
                out.setdefault(name, desc)
                j += 1
            i = j
        else:
            i += 1
    return out


def build_parquet() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")
    src = RAW_SHEET.as_posix()
    cc = RAW_CAPACITIES.as_posix()
    raw_cols = con.execute(f"DESCRIBE SELECT * FROM '{src}'").fetchall()
    dic = gem_dictionary()
    log(f"raw sheet: {len(raw_cols)} columns")

    n_raw = con.execute(f"SELECT count(*) FROM '{src}'").fetchone()[0]
    lat_sql = "try_cast(split_part(\"Coordinates\", ',', 1) AS DOUBLE)"
    lon_sql = "try_cast(trim(split_part(\"Coordinates\", ',', 2)) AS DOUBLE)"
    bad = con.execute(
        f"""SELECT count(*) FROM '{src}' WHERE "Coordinates" IS NULL OR trim("Coordinates") = ''
            OR {lat_sql} IS NULL OR {lon_sql} IS NULL
            OR {lat_sql} NOT BETWEEN -90 AND 90 OR {lon_sql} NOT BETWEEN -180 AND 180"""
    ).fetchone()[0]
    log(f"rows in sheet {n_raw}; dropped for missing/invalid/unparseable coordinates: {bad}")

    select, cols = [], []

    def add(sql, name, typ, desc):
        select.append(f'{sql} AS "{name}"')
        cols.append({"name": name, "type": typ, "description": desc})

    for header, dtype, *_ in raw_cols:
        if header == "Coordinates":
            continue  # replaced by latitude, longitude and geometry below
        name = snake(header)
        gem = dic.get(header)
        desc = gem if gem else "GEM's Metadata sheet does not define this column."
        if header in ADDENDA:
            desc += " " + ADDENDA[header]
        q = f'"{header}"'
        if YEAR_RE.search(header):
            nonnum = con.execute(
                f"SELECT count(*) FROM '{src}' WHERE {q} IS NOT NULL AND try_cast({q} AS INTEGER) IS NULL"
            ).fetchone()[0]
            add(f"try_cast({q} AS INTEGER)", name, "int32", f"{desc} {YEAR_NOTE}".strip() + f' Source column: "{header}".')
            if nonnum:
                add(q, f"{name}_text", "string",
                    f'Text kept verbatim where {name} is not a year, for example "not found". Source column: "{header}".')
            continue
        if dtype == "DOUBLE":
            add(q, name, "float64", f'{desc} Source column: "{header}".')
        elif dtype == "VARCHAR":
            add(q, name, "string", f'{desc} Source column: "{header}".')
        else:
            add(q, name, dtype.lower(), f'{desc} Source column: "{header}".')

    # Derived columns (latitude, longitude, the Chemical_Capacities rollups, geometry, bbox) are added
    # to `cols` after the file is written, from the DERIVED table below.
    geom_sql = f"ST_AsWKB(ST_Point({lon_sql}, {lat_sql}))"
    cap_agg = f"""
        SELECT "GEM Plant ID" AS plant_id,
               CASE WHEN count(DISTINCT "Product Group") = 1 THEN min("Product Group") ELSE 'mixed' END
                   AS primary_product_group,
               string_agg(DISTINCT "Product Group", ';' ORDER BY "Product Group") AS product_groups,
               count(DISTINCT "Product") AS n_chemical_products,
               sum("Capacity (ttpa)") AS total_capacity_ttpa,
               sum("Capacity (ttpa)") FILTER (WHERE "Capacity Status" = 'operating') AS operating_capacity_ttpa
        FROM '{cc}'
        GROUP BY 1
    """

    tmp_in = TMP / "unsorted.parquet"
    con.execute(
        f"""COPY (
                SELECT {', '.join(select)}, {lat_sql} AS "latitude", {lon_sql} AS "longitude",
                       a.primary_product_group, a.product_groups, a.n_chemical_products,
                       a.total_capacity_ttpa, a.operating_capacity_ttpa,
                       {geom_sql} AS geometry
                FROM '{src}' p
                LEFT JOIN ({cap_agg}) a ON a.plant_id = p."GEM Plant ID"
                WHERE {lat_sql} BETWEEN -90 AND 90 AND {lon_sql} BETWEEN -180 AND 180
            ) TO '{tmp_in.as_posix()}' (FORMAT parquet, COMPRESSION zstd)"""
    )
    subprocess.run(
        [str(BIN / "gpio"), "sort", "hilbert", "--add-bbox", "--geoparquet-version", "1.1",
         "--compression", "zstd", "--overwrite", str(tmp_in), str(PARQUET)],
        check=True, capture_output=True, text=True,
    )
    tmp_in.unlink()
    chk = subprocess.run([str(BIN / "gpio"), "check", "all", str(PARQUET)], capture_output=True, text=True)
    log("gpio check: " + " | ".join(l.strip() for l in chk.stdout.splitlines() if l.strip())[:600])

    for name, typ, desc in DERIVED:
        cols.append({"name": name, "type": typ, "description": desc})
    cols.append({"name": "geometry", "type": "geometry",
                 "description": "Derived. Point geometry (WKB, OGC:CRS84, longitude/latitude order) built "
                                'from latitude and longitude, parsed from GEM\'s own "lat, lon" Coordinates '
                                'string. Source column: "Coordinates" (dropped from this file).'})
    cols.append({"name": "bbox", "type": "struct",
                 "description": "Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax) of "
                                "geometry; for a point it repeats the coordinates. Use it to filter by bounding box."})
    return {"columns": cols, "rows_dropped": bad, "rows_in": n_raw}


# ---------------------------------------------------------------------------
# Part 2: PMTiles
# ---------------------------------------------------------------------------
TILE_PROPS = [
    "plant_name_english", "gem_plant_id", "country_area", "operating_status", "plant_type",
    "ccs_ccus", "primary_product_group", "product_groups", "total_capacity_ttpa",
    "operating_capacity_ttpa", "feedstock", "gem_wiki_page",
]


def tile_command() -> list[str]:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN / "tylertoo"), "tiles", str(PARQUET), str(PMTILES),
        "--layer-name", ID, "--max-zoom", "auto:12",
        # ~1,300 points: keep every point at every zoom, big plants win any ties
        "--no-density-drop", "--point-thinning", "0",
        "--sort-key", "total_capacity_ttpa", "--sort-direction", "desc",
        "--feature-order", "total_capacity_ttpa:desc",
        "--name", "GEM chemical plants",
        "--description", f"{T['tracker_name']}, {T['release']} release, one point per chemical plant",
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
STROKE = "#1c1033"
CAP = ["coalesce", ["get", "total_capacity_ttpa"], 300]


def cap_radius(z_small_mid_big):
    """Radius in px that grows with zoom and, within each zoom, with capacity (ttpa)."""
    out = ["interpolate", ["linear"], ["zoom"]]
    for z, (lo, mid, hi) in z_small_mid_big:
        out += [z, ["interpolate", ["linear"], CAP, 0, lo, 1500, mid, 10000, hi]]
    return out


RADIUS_CAP = cap_radius([(1, (1.2, 2.0, 3.2)), (5, (2.2, 3.8, 6.5)), (10, (3.8, 6.5, 11))])
SORT_BIG_ON_TOP = ["coalesce", ["get", "total_capacity_ttpa"], 0]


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


def rank_sort(order: list[str], field: str = "operating_status"):
    expr = ["match", ["get", field]]
    for i, v in enumerate(order):
        expr += [v, len(order) - i]
    return expr + [0]


# Eight-colour bright, high-contrast categorical palette assigned to this collection
# (dark purple to warm red), used whole or in part by every style below.
PALETTE = ["#30123b", "#4662d7", "#36aaf9", "#1ae4b6", "#a4fc3c", "#fabc2a", "#ef7e32", "#a52b19"]
NEUTRAL = "#9199a6"  # for "no"/baseline classes only; not part of the bright palette above

STATUS_ORDER = ["operating", "construction", "announced", "operating pre-retirement", "mothballed",
                "mothballed pre-retirement", "cancelled", "retired"]
STATUS_COLORS = {
    "operating": "#1ae4b6", "announced": "#36aaf9", "construction": "#fabc2a",
    "operating pre-retirement": "#a4fc3c", "mothballed": "#ef7e32",
    "mothballed pre-retirement": "#a52b19", "retired": "#30123b", "cancelled": "#4662d7",
}
PLANT_TYPE_COLORS = {
    "chemicals only": "#1ae4b6", "integrated refinery and chemicals": "#fabc2a", "refinery only": "#a52b19",
}
CCS_COLORS = {"no": NEUTRAL, "developing": "#36aaf9", "yes": "#1ae4b6"}
PRODUCT_GROUP_COLORS = {
    "ammonia": "#4662d7", "methanol": "#fabc2a", "olefins": "#a4fc3c", "aromatics": "#a52b19", "mixed": "#30123b",
}
# Capacity bands (ttpa), edges from this release's distribution: see facts()["cap_quantiles"].
CAP_BANDS = [(0, "#30123b"), (300, "#4662d7"), (660, "#36aaf9"), (1300, "#1ae4b6"),
             (2200, "#a4fc3c"), (5700, "#fabc2a"), (10000, "#ef7e32")]

STYLES = [
    {"file": "status.json", "default": True,
     "title": "Operating status",
     "description": "Colour is GEM's operating status for each plant: operating, construction, announced, mothballed, retired, cancelled, or the operating/mothballed pre-retirement variants. Size follows total capacity in thousand tonnes per year (ttpa)."},
    {"file": "plant-type.json", "default": False,
     "title": "Plant type",
     "description": "Whether the plant produces chemicals only, is an integrated refinery and chemicals site, or is a refinery that also happens to produce one of GEM's eight tracked chemicals."},
    {"file": "ccs.json", "default": False,
     "title": "Carbon capture (CCS/CCUS)",
     "description": "Grey plants have no CCS/CCUS project, cyan plants are developing one (announced, under construction or only pilot scale) and green plants operate one at full scale."},
    {"file": "product-group.json", "default": False,
     "title": "Primary chemical product group",
     "description": "Which of GEM's four tracked product groups (ammonia, methanol, olefins, aromatics) the plant makes. Plants that make more than one group show as mixed. The grouping and colours are derived for this map. See AGENTS.md."},
    {"file": "capacity.json", "default": False,
     "title": "Total capacity (thousand tonnes per year)",
     "description": "Darker, larger dots are plants with more capacity on GEM's normalized ttpa scale, summed across every tracked chemical and development stage. Grey dots have no capacity value recorded."},
]


def write_styles() -> None:
    sd = CDIR / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    out = {}
    out["status.json"] = style("Chemical plants by operating status", [circle(
        "plants", match("operating_status", [(s, STATUS_COLORS[s]) for s in STATUS_ORDER]),
        opacity=0.85, sort=rank_sort(STATUS_ORDER))])
    out["plant-type.json"] = style("Chemical plants by plant type", [circle(
        "plants", match("plant_type", list(PLANT_TYPE_COLORS.items())), opacity=0.82)])
    out["ccs.json"] = style("Chemical plants by CCS/CCUS status", [circle(
        "plants", match("ccs_ccus", list(CCS_COLORS.items())), opacity=0.85,
        sort=["match", ["get", "ccs_ccus"], "yes", 3, "developing", 2, 1])])
    out["product-group.json"] = style("Chemical plants by primary product group", [circle(
        "plants", match("primary_product_group", list(PRODUCT_GROUP_COLORS.items())), opacity=0.85)])
    has_cap = ["has", "total_capacity_ttpa"]
    cap_expr = ["step", ["get", "total_capacity_ttpa"], CAP_BANDS[0][1]]
    for edge, col in CAP_BANDS[1:]:
        cap_expr += [edge, col]
    out["capacity.json"] = style("Chemical plants by total capacity (ttpa)", [
        circle("no-capacity", NEUTRAL, radius=["interpolate", ["linear"], ["zoom"], 1, 1.2, 5, 2.2, 10, 3.8],
               opacity=0.6, stroke_w=0.4, stroke_op=0.5, flt=["!", has_cap]),
        circle("plants", cap_expr, opacity=0.88, flt=has_cap)])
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
    f["by_ccs"] = dict(q(con, f"SELECT ccs_ccus, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_group"] = dict(q(con, f"SELECT primary_product_group, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["bbox"] = list(q(con, f"SELECT min(bbox.xmin),min(bbox.ymin),max(bbox.xmax),max(bbox.ymax) FROM '{p}'")[0])
    f["no_cap"] = q(con, f"SELECT count(*) FROM '{p}' WHERE total_capacity_ttpa IS NULL")[0][0]
    f["cap_median"], f["cap_max"] = q(con, f"SELECT median(total_capacity_ttpa), max(total_capacity_ttpa) FROM '{p}'")[0]
    f["cap_quantiles"] = q(con, f"""SELECT quantile_cont(total_capacity_ttpa, 0.25),
                                            quantile_cont(total_capacity_ttpa, 0.5),
                                            quantile_cont(total_capacity_ttpa, 0.75)
                                     FROM '{p}'""")[0]
    f["operating_cap_sum"] = q(con, f"SELECT round(sum(operating_capacity_ttpa)) FROM '{p}'")[0][0]
    f["no_op_cap"] = q(con, f"SELECT count(*) FROM '{p}' WHERE operating_capacity_ttpa IS NULL")[0][0]
    f["accuracy"] = dict(q(con, f"SELECT coordinates_accuracy, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["mixed"] = q(con, f"SELECT count(*) FROM '{p}' WHERE primary_product_group = 'mixed'")[0][0]
    f["multi_product"] = q(con, f"SELECT count(*) FROM '{p}' WHERE n_chemical_products > 1")[0][0]
    f["top_countries"] = q(con, f"SELECT country_area, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3")
    f["with_owner_ids"] = q(con, f"SELECT count(*) FROM '{p}' WHERE owner_gem_entity_id IS NOT NULL")[0][0]
    f["with_sfi"] = q(con, f"SELECT count(*) FROM '{p}' WHERE sfi_id IS NOT NULL")[0][0]
    f["age_max"] = q(con, f"SELECT max(plant_age_years) FROM '{p}'")[0][0]
    f["start_year_not_found"] = q(con, f"SELECT count(*) FROM '{p}' WHERE start_date_year IS NULL AND start_date_year_text IS NOT NULL")[0][0]
    f["cc_rows"] = q(con, f"SELECT count(*) FROM '{RAW_CAPACITIES.as_posix()}'")[0][0]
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
KEYWORDS = ["chemical plant", "chemicals", "petrochemicals", "ammonia", "methanol", "olefins",
            "aromatics", "ethylene", "propylene", "carbon capture", "CCS", "CCUS",
            "energy infrastructure", "Global Energy Monitor", "Global Chemicals Tracker"]

RECIPES = [
    ("Plants by operating status and type",
     "Cross-tabulate GEM's operating status and plant type.",
     """SELECT operating_status, plant_type, count(*) AS plants
FROM read_parquet('{url}')
GROUP BY ALL
ORDER BY operating_status, plants DESC;"""),
    ("Operating capacity by country, for one product group",
     "Sum operating_capacity_ttpa for ammonia plants, by country. Swap the product group to ask the same "
     "question for methanol, olefins or aromatics.",
     """SELECT country_area, count(*) AS plants, round(sum(operating_capacity_ttpa)) AS operating_ttpa
FROM read_parquet('{url}')
WHERE primary_product_group = 'ammonia' AND operating_status = 'operating'
GROUP BY country_area
ORDER BY operating_ttpa DESC NULLS LAST
LIMIT 10;"""),
    ("Plants with carbon capture, operating or developing",
     "CCS/CCUS is 'no', 'developing' or 'yes'. This excludes 'no'.",
     """SELECT plant_name_english, country_area, ccs_ccus, plant_type, feedstock
FROM read_parquet('{url}')
WHERE ccs_ccus <> 'no'
ORDER BY ccs_ccus DESC, country_area
LIMIT 15;"""),
    ("Plants making more than one product group",
     "primary_product_group is 'mixed' when a plant's Chemical_Capacities rows span more than one of "
     "GEM's four groups. product_groups lists which ones.",
     """SELECT plant_name_english, country_area, product_groups, n_chemical_products, total_capacity_ttpa
FROM read_parquet('{url}')
WHERE primary_product_group = 'mixed'
ORDER BY total_capacity_ttpa DESC NULLS LAST
LIMIT 10;"""),
    ("Bounding-box filter with the bbox covering column (US Gulf Coast)",
     "Filter on the bbox covering column so DuckDB can skip row groups, with no spatial extension needed.",
     """SELECT plant_name_english, country_area, operating_status, primary_product_group, total_capacity_ttpa
FROM read_parquet('{url}')
WHERE bbox.xmin > -98 AND bbox.xmax < -88
  AND bbox.ymin > 27 AND bbox.ymax < 31
ORDER BY total_capacity_ttpa DESC NULLS LAST
LIMIT 10;"""),
    ("Plants within 100 km of a point (needs spatial)",
     "Great-circle distance query using the spatial extension.",
     """INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT plant_name_english, country_area, operating_status,
       round(ST_Distance_Sphere(geometry, ST_Point(-95.0, 29.7)) / 1000) AS km_from_houston
FROM read_parquet('{url}')
WHERE bbox.xmin BETWEEN -97 AND -93 AND bbox.ymin BETWEEN 28 AND 31
  AND ST_Distance_Sphere(geometry, ST_Point(-95.0, 29.7)) < 100000
ORDER BY km_from_houston
LIMIT 10;"""),
    ("Join to the Global Energy Ownership Tracker (owner entity IDs)",
     "owner_gem_entity_id can hold several IDs with percentages in brackets, so extract the `E...` IDs "
     "first. The Ownership Tracker's `Entity ID` column lives in GEM's separate workbook. This query "
     "only splits the IDs.",
     """SELECT gem_plant_id, plant_name_english,
       regexp_extract_all(owner_gem_entity_id, 'E[0-9]+') AS owner_entity_ids
FROM read_parquet('{url}')
WHERE owner_gem_entity_id IS NOT NULL AND operating_status = 'operating'
LIMIT 10;"""),
]


def write_docs(info: dict, tiles: dict, f: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    status_txt = fmt_counts(f["by_status"])
    desc = (
        f"{f['rows']:,} chemical plants from the [Global Chemicals Tracker]({tpage}) of "
        f"[Global Energy Monitor](https://globalenergymonitor.org/), {rel} release, in {f['countries']} "
        f"countries and areas. Each row is one plant with GEM's operating status ({status_txt}), plant "
        f"type, feedstock, main production equipment, CCS/CCUS and other decarbonization flags, owners "
        f"and parents with their GEM entity IDs, at GEM's own coordinates. The product group a plant "
        f"makes (ammonia, methanol, olefins, aromatics, or a mix) and its total and operating capacity "
        f"in thousand tonnes per year (ttpa) are rolled up here from GEM's companion per-product "
        f"capacity table. GEM's tracker covers standalone chemical plants, crude oil refineries, and "
        f"integrated refinery-chemical operations that make any of eight 'building block' chemicals: "
        f"ethylene, propylene and butadiene (olefins); benzene, toluene and xylene (aromatics); ammonia; "
        f"and methanol. Open it in the [data browser]({browser_url(coll_path(ID) + '/collection.json')}). "
        f"Read [AGENTS.md](AGENTS.md) before querying, especially the notes on capacity and the product "
        f"group rollup. Licensed CC BY 4.0. Cite Global Energy Monitor."
    )
    write_collection(
        collection_id=ID,
        title=f"Chemical plants: Global Chemicals Tracker, {rel}",
        description=desc, keywords=KEYWORDS, bbox=f["bbox"], release_date=T["release_date"],
        row_count=f["rows"], columns=info["columns"],
        data_path=PARQUET, data_title=f"Chemical plants, GeoParquet ({rel})",
        pmtiles_path=PMTILES, pmtiles_title=f"Chemical plants, PMTiles ({rel})",
        styles=[{k: s[k] for k in ("file", "title", "description", "default")} for s in STYLES],
    )
    patch_collection()
    log("wrote collection.json")
    write_agents(info, tiles, f)
    write_readme_file(info, f)


def patch_collection() -> None:
    path = CDIR / "collection.json"
    c = json.loads(path.read_text())
    ext = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"
    if ext not in c["stac_extensions"]:
        c["stac_extensions"].append(ext)
    a = c["assets"]
    a["data"]["description"] = ("GeoParquet 1.1, one point per chemical plant with every GEM Plant_Data "
                                "column, snake_case names, a bbox covering column, zstd compression, "
                                "Hilbert order, plus product-group and capacity columns rolled up from "
                                "Chemical_Capacities.")
    a["pmtiles"]["description"] = ("Vector tiles of the same points, layer 'chemical-plants', with only "
                                   "the attributes the styles and popups need. The GeoParquet holds all "
                                   "columns.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "World map of the default style: chemical plants coloured by operating status."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(info: dict, f: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    t1, t2, t3 = f["top_countries"]
    body = f"""
Where are the world's chemical plants, what do they make, and are they capturing carbon? This collection
holds every plant in Global Energy Monitor's {rel} release of the Global Chemicals Tracker: {f['rows']:,}
plants in {f['countries']} countries and areas. Countries with the most plants are {t1[0]} ({fmt(t1[1])}),
{t2[0]} ({fmt(t2[1])}) and {t3[0]} ({fmt(t3[1])}). Status counts: {fmt_counts(f['by_status'])}.

GEM's [Global Chemicals Tracker]({tpage}) covers standalone chemical plants, crude oil refineries, and
integrated refinery-chemical operations that make any of eight "building block" chemicals: ethylene,
propylene and butadiene (olefins); benzene, toluene and xylene (aromatics); ammonia; and methanol.
`primary_product_group` is the column to group by when comparing plants, since it is the single field that
rolls GEM's per-chemical capacity rows up to one dominant product group per plant.

**A row is one plant.** Geometry is a Point in OGC:CRS84 (longitude, latitude), parsed from GEM's single
`Coordinates` field, a `"lat, lon"` text string. `latitude` and `longitude` are published as plain numeric
columns alongside it. Of {info['rows_in']:,} rows in the source sheet, **{info['rows_dropped']} were
dropped** for a missing, unparseable, or out-of-range coordinate. This count is computed at build time,
never hard-coded.

**Product group and capacity are rolled up from a companion sheet.** GEM tracks capacity per chemical, not
per plant: a separate table has {f['cc_rows']:,} rows for these {f['rows']:,} plants, since a plant can
make more than one of GEM's eight tracked chemicals. This mirror aggregates that table into one group per
plant, `primary_product_group` (ammonia {fmt(f['by_group'].get('ammonia', 0))}, olefins
{fmt(f['by_group'].get('olefins', 0))}, methanol {fmt(f['by_group'].get('methanol', 0))}, aromatics
{fmt(f['by_group'].get('aromatics', 0))}, mixed {fmt(f['mixed'])} where a plant spans more than one
group), plus `product_groups`, `n_chemical_products`, `total_capacity_ttpa` and
`operating_capacity_ttpa`. See [AGENTS.md](AGENTS.md) for the exact rule.

Caveats worth knowing before you map or sum anything:

- **Capacity can be null even where capacity exists.** GEM leaves a capacity cell blank when it knows a
  chemical is produced but could not find the tonnage. `total_capacity_ttpa` is null for {fmt(f['no_cap'])}
  of {fmt(f['rows'])} plants (median where known: {f['cap_median']:.0f} ttpa). Null is "unknown", not zero.
- **Totals mix built and planned capacity.** `total_capacity_ttpa` sums every development stage GEM
  tracks (operating, announced, construction, developing, mothballed, cancelled, retired and their
  pre-retirement variants). Use `operating_capacity_ttpa` ({fmt(f['no_op_cap'])} plants null) or filter on
  `operating_status` first if you want only what exists today. Reference sum this release: operating
  capacity {fmt(f['operating_cap_sum'])} ttpa.
- **Cancelled, retired and mothballed plants are included** (status counts above). Filter on
  `operating_status` before totalling capacity.
- **Coordinates are partly approximate**: `coordinates_accuracy` values this release:
  {fmt_counts(f['accuracy'])}.
- **CCS/CCUS, electrified process heat and the two feedstock-transition flags are three-state**
  (`no`/`developing`/`yes`), not boolean.
- `Date | Year` columns (announced, construction, start, pre-retirement, mothballed, retired) carry the
  literal text `not found` for plants where GEM could not determine the year. Those rows get a `*_text`
  companion column instead of a number.

Tiles carry only the attributes the map styles and popups need. The GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Chemicals Tracker]({tpage}) — GEM's tracker page: methodology, the "Explore the data" dashboard
  and map, and summary-table spreadsheets of operating and developing capacity by chemical, region,
  country/area and Chinese province.
- [Heavy industry theme page](https://globalenergymonitor.org/heavy-industry) — GEM's overview of steel,
  cement and chemicals decarbonization.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual plants; each row's
  `gem_wiki_page` links to its own page.
- Related GEM trackers: [Global Iron and Steel Tracker](https://globalenergymonitor.org/projects/global-iron-steel-tracker),
  [Global Cement and Concrete Tracker](https://globalenergymonitor.org/projects/global-cement-concrete-tracker),
  [Global Iron Ore Mines Tracker](https://globalenergymonitor.org/projects/global-iron-ore-mines-tracker).

Related collections in this catalog: [iron and steel plants](../iron-steel-plants/README.md),
[cement plants](../cement-plants/README.md), [iron ore mines](../iron-ore-mines/README.md),
[power plants](../../energy-transition/power-plants/README.md) (energy and feedstock use),
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) (owner and parent entity IDs).
"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(info: dict, tiles: dict, f: dict) -> None:
    rel = T["release"]
    url = f"{coll_url(ID)}/{ID}.parquet"
    recipe_md = "\n\n".join(
        f"### {i}. {t}\n\n{d}\n\n```sql\n{sql.format(url=url)}\n```" for i, (t, d, sql) in enumerate(RECIPES, 1)
    )
    q25, q50, q75 = f["cap_quantiles"]
    text = f"""# AGENTS.md: Chemical plants, GEM {rel}

Guidance for agents and scripts using the `{ID}` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[{T['tracker_name']}]({T['tracker_page']}).
Public files: `{url}` and `{coll_url(ID)}/{ID}.pmtiles`.

## What a row is

One row per **plant**: {fmt(f['rows'])} rows in {f['countries']} countries and areas, from the
`Plant_Data` sheet. GEM tracks eight chemicals here: ethylene, propylene and butadiene ("olefins"),
benzene, toluene and xylene ("aromatics"), methanol, and ammonia. `gem_plant_id` is unique per row.
Geometry is a Point in OGC:CRS84 (longitude, latitude).

## Coordinates: parsed from one text column

GEM gives one `Coordinates` column, a `"lat, lon"` string (for example `"36.871878, 7.764556"`), not
separate latitude and longitude columns. This builder splits it on the comma and casts each half to a
double, publishing `latitude` and `longitude` as plain numeric columns alongside the point geometry. The
original `Coordinates` text is dropped. Every row is checked: a row whose `Coordinates` is missing, not
splittable, or casts to a value outside -90..90 / -180..180 is dropped from the file and counted, never
silently kept with a bad point. This release: {info['rows_in']:,} rows in the sheet,
**{info['rows_dropped']} dropped** for a missing, unparseable, or out-of-range coordinate.

## The companion sheet: how product group and capacity are rolled up

GEM's capacity data lives in a second sheet, `Chemical_Capacities`, not in `Plant_Data`: {fmt(f['cc_rows'])}
rows for the same {fmt(f['rows'])} plants, one row per plant per chemical per development stage, because a
plant can produce more than one of the eight tracked chemicals, and can have separate operating and
developing capacity for the same chemical. It has no coordinates and no 1:1 relationship to `Plant_Data`'s
rows, so it cannot be a second map layer or simply appended as columns. Instead, this builder aggregates
it by `GEM Plant ID` into:

- `primary_product_group`: the plant's single Product Group (`ammonia`, `methanol`, `olefins`,
  `aromatics`) when every one of its Chemical_Capacities rows agrees, otherwise `mixed`
  ({fmt(f['mixed'])} plants). Counts this release: {fmt_counts(f['by_group'])}.
- `product_groups`: every distinct Product Group the plant has, semicolon-joined and sorted, for the
  {fmt(f['mixed'])} mixed plants that need more than one value.
- `n_chemical_products` ({fmt(f['multi_product'])} plants have more than 1): count of distinct specific
  chemicals (GEM's `Product` column) tracked for the plant, any status.
- `total_capacity_ttpa`: sum of `Capacity (ttpa)` across every one of the plant's rows, any status.
- `operating_capacity_ttpa`: the same sum, restricted to rows whose `Capacity Status` is `operating`.

Chemical_Capacities' own per-product, per-status granularity (for example a plant's separate operating
and developing capacity for the same chemical, or its planned start date for new capacity) is not
republished row-for-row here. Only these five aggregates are. Query GEM's workbook directly if you need
that detail.

## Join keys

- `gem_plant_id` (GEM `GEM Plant ID`, e.g. `P100000140001`) is unique per row here, and is the join key
  into the Global Energy Ownership Tracker's `Asset_Ownership` sheet under `Asset Type = 'Chemicals'`.
- `owner_gem_entity_id` and `parent_gem_entity_id` hold company IDs of the form `E100002018329` in GEM's
  Global Energy Ownership Tracker. A cell can hold several IDs separated by `;`, with the share in
  brackets, so split before joining ({fmt(f['with_owner_ids'])} of {fmt(f['rows'])} rows have owner IDs).
  See the [energy-ownership collection](../../finance-and-corporates/energy-ownership/README.md).
- `sfi_id` cross-references the Spatial Finance Initiative's Global Ethylene Production Database. Only
  {fmt(f['with_sfi'])} of {fmt(f['rows'])} plants have one, since that database covers ethylene only.
- `gem_wiki_page` is the plant's GEM.wiki page.
- No GEM ID links this collection to [iron and steel plants](../iron-steel-plants/README.md),
  [cement plants](../cement-plants/README.md) or [iron ore mines](../iron-ore-mines/README.md);
  cross-reference by country and company name only. For energy and feedstock use at these plants, see
  [power plants](../../energy-transition/power-plants/README.md).

## Quirks that give silently wrong answers

- **A null capacity does not mean zero.** GEM leaves `Capacity (ttpa)` blank in `Chemical_Capacities`
  when a chemical is known to be produced but the tonnage could not be found. This mirror's
  `total_capacity_ttpa` sum inherits that caveat (null for {fmt(f['no_cap'])} plants, quartiles
  {q25:.0f}/{q50:.0f}/{q75:.0f} ttpa where known). Unlike several sibling GEM trackers, this release's
  capacity column has no literal "unknown" text sentinel mixed in. The raw column is purely numeric,
  so this mirror publishes it as a plain float with no companion text column.
- **Totals mix every development stage.** `total_capacity_ttpa` sums operating, announced, construction,
  developing, mothballed, cancelled, retired and pre-retirement rows together. Use
  `operating_capacity_ttpa` ({fmt(f['no_op_cap'])} plants null) or filter `operating_status = 'operating'`
  before totalling built capacity. Reference sum this release: operating capacity
  {fmt(f['operating_cap_sum'])} ttpa.
- **Status vocabulary** (GEM's own definitions, from the About sheet): {fmt_counts(f['by_status'])}.
  `operating_status` reflects "the most recent verifiable status", including in active conflict zones.
  Cancelled, retired and mothballed plants are in the file, so filter before totalling.
- **CCS/CCUS, Electrified Process Heat, Low-Carbon Hydrogen Feedstock or Fuel and Bio- or Waste-Based
  Feedstock or Fuel are three-state text** (`no`/`developing`/`yes`), not boolean flags. Counts this
  release for `ccs_ccus`: {fmt_counts(f['by_ccs'])}.
- **`Date | Year` columns carry a text sentinel.** `announced_date_year`, `construction_date_year`,
  `start_date_year`, `pre_retirement_announcement_date_year`, `mothballed_date_year` and
  `retired_date_year` are integers, but GEM writes the literal text `not found` where it could not
  determine the year. Those rows get a `*_text` companion column (e.g. `start_date_year_text`) holding
  that text instead of a number, never a guessed year. A `null` in the plain column with no `*_text`
  sibling value for that row means the date does not apply (GEM's own "N/A"), not "not found".
- **`Feedstock` and `Primary Products` are free-text lists**, semicolon-joined where a plant uses or
  makes more than one (not split into separate columns here).
- **Plant age can be large and is sometimes 0.** `plant_age_years` runs up to
  {int(f['age_max']) if f['age_max'] is not None else 'n/a'} years in this release. Very old plants, for
  example legacy ammonia or soda works, are real. `plant_age_years_reason_empty` explains why it is
  blank for a given row when it is.

## Columns

All {len(info['columns'])} columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`latitude`, `longitude`, `primary_product_group`, `product_groups`, `n_chemical_products`,
`total_capacity_ttpa`, `operating_capacity_ttpa`, `geometry` and `bbox`.

## Tested DuckDB queries
{recipe_md}

## Map styles

See `catalog/{ID}/styles/`: one MapLibre style per question (operating status, plant type, CCS/CCUS,
primary product group, and total capacity). Each points at `pmtiles://../{ID}.pmtiles`. The palette
(`#30123b #4662d7 #36aaf9 #1ae4b6 #a4fc3c #fabc2a #ef7e32 #a52b19`) is assigned to this collection. A
neutral grey (`{NEUTRAL}`) is used only for "no"/no-data baseline classes, not part of that palette.
Tiles keep every point at every zoom (no thinning) and carry only these attributes: {', '.join(TILE_PROPS)}.

## How this was built

`tools/collections/build_{ID}.py` reads the `Plant_Data` sheet of `{T['file']}` (converted to raw Parquet
by `tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, parses `Coordinates` into
`latitude`/`longitude`, rolls up `Chemical_Capacities` by `GEM Plant ID` into the product-group and
capacity columns above, builds point geometry, sorts by Hilbert curve with `gpio sort hilbert --add-bbox`
(GeoParquet 1.1, zstd) and tiles with:

```
{tiles['command']}
```

Tiles span z{tiles['zmin']} to z{tiles['zmax']}. Rows dropped for missing, unparseable or out-of-range
coordinates: {info['rows_dropped']} of {info['rows_in']}.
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
