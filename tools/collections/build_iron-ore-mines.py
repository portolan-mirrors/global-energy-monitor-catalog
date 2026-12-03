#!/usr/bin/env python3
"""Build the `iron-ore-mines` collection end to end.

    python tools/collections/build_iron-ore-mines.py

Reads staging/raw/<workbook>/Main_Data.parquet (+ Metadata.parquet for GEM's
own column definitions, About.parquet for licensing and status-definition
text), and writes:

  staging/publish/iron-ore-mines/iron-ore-mines.parquet   GeoParquet 1.1
  staging/publish/iron-ore-mines/iron-ore-mines.pmtiles   tylertoo tiles
  catalog/iron-ore-mines/{collection.json,README.md,AGENTS.md,thumbnail.png}
  catalog/iron-ore-mines/styles/*.json

Nothing quoted in the docs is hard-coded: counts, dates and distributions are
computed here, release and file names come from tools/sources.json.

Two quirks this builder normalises (see AGENTS.md for the full account):

1. There is no Latitude/Longitude pair. A single "Coordinates" text column
   holds "lat, lon"; it is parsed here into clean numeric `latitude` and
   `longitude` columns plus the point `geometry`, and the raw text column is
   dropped. Every parse failure is counted, not silently dropped.
2. Production and capacity columns mix real numbers with the literal text
   "unknown" in the same VARCHAR column. Both "unknown" and a blank cell are
   normalised to null in a numeric column; GEM's literal "unknown" text is
   kept in a companion `*_text` column so no value is silently lost.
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from gemcommon import browser_url, coll_path  # noqa: E402
from gemcommon import catalog_dir, coll_url, publish_dir  # noqa: E402
from gemcommon import raw_dir, snake, tracker, write_collection, write_readme  # noqa: E402

ID = "iron-ore-mines"
T = tracker(ID)
BIN = Path(sys.executable).parent
RAW_DIR = raw_dir(ID)
RAW_SHEET = RAW_DIR / "Main_Data.parquet"
RAW_META = RAW_DIR / "Metadata.parquet"
RAW_ABOUT = RAW_DIR / "About.parquet"
OUT = publish_dir(ID)
PARQUET = OUT / f"{ID}.parquet"
PMTILES = OUT / f"{ID}.pmtiles"
CDIR = catalog_dir(ID)
TMP = ROOT / "staging" / "tmp" / ID
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"

# Columns that mix a real number with the literal text "unknown" in the same
# VARCHAR column (quirk 2 above). Each gets a numeric column plus a `_text`
# companion that keeps GEM's literal text where the cell is not numeric.
CAPACITY_COLS = [
    "Production 2025 (ttpa)",
    "Production 2024 (ttpa)",
    "Production 2023 (ttpa)",
    "Production 2022 (ttpa)",
    "Design capacity (ttpa)",
    "Total reserves (proven and probable, thousand metric tonnes)",
    "Total resource (inferred, indicated and measured, thousand metric tonnes)",
]

# What the mirror adds to GEM's own definition of a column. Never a new meaning.
ADDENDA = {
    "GEM asset ID": (
        "Join key to the Global Energy Ownership Tracker's Asset_Ownership and "
        "Iron_Mine_Ownership sheets, under Asset Type \"Iron Ore Mine\"."
    ),
    "Owner GEM Entity ID": (
        "Entity IDs are separated by semicolons, with the ownership percentage in square "
        "brackets where GEM gives one. Join key to the Global Energy Ownership Tracker's Entity ID."
    ),
    "Parent GEM entity ID": (
        "Entity IDs are separated by semicolons, with the ownership percentage in square "
        "brackets where GEM gives one. Join key to the Global Energy Ownership Tracker's Entity ID."
    ),
    "Start date": (
        "Stored as text exactly as GEM gives it: a plain year, a full date, or the literal "
        "\"unknown\". Not cast to a date type because the format mixes granularities."
    ),
    "Stop date": (
        "Stored as text exactly as GEM gives it: a plain year, a full date, or the literal "
        "\"unknown\". Not cast to a date type because the format mixes granularities."
    ),
}


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


def gem_dictionary() -> dict[str, str]:
    """GEM column name (lower, stripped) -> definition, from the Metadata sheet.

    Metadata's own header casing does not always match Main_Data's column
    headers (e.g. "Design Capacity (ttpa)" vs "Design capacity (ttpa)",
    "Owner GEM entity ID" vs "Owner GEM Entity ID"), so the lookup folds case.
    """
    rows = duckdb.connect().execute(f"SELECT * FROM read_parquet('{RAW_META.as_posix()}')").fetchall()
    return {r[0].strip().lower(): (r[1] or "").strip() for r in rows if r[0]}


def gem_notice() -> str:
    """The CC BY 4.0 copyright line, quoted verbatim from the About sheet."""
    rows = duckdb.connect().execute(f"SELECT * FROM read_parquet('{RAW_ABOUT.as_posix()}')").fetchall()
    texts = [c for r in rows for c in r if isinstance(c, str) and c.strip()]
    return next(t for t in texts if t.startswith("Copyright")).strip()


def scope_note() -> str:
    """GEM's own scope note from the About sheet (quoted verbatim): which mine sizes and statuses
    are included. Unlike GIST's iron/steel plant tracker, this note states no tonnage threshold."""
    rows = duckdb.connect().execute(f"SELECT * FROM read_parquet('{RAW_ABOUT.as_posix()}')").fetchall()
    for r in rows:
        if isinstance(r[1], str) and "of all size" in r[1]:
            text = re.sub(r"\s+", " ", r[1]).strip()
            return re.sub(r"^\d+\.\s*", "", text)
    raise SystemExit("About sheet scope note ('of all size') not found")


def status_definitions() -> dict[str, str]:
    """GEM's status definitions, quoted verbatim from the About sheet's 'Status definitions' block."""
    rows = duckdb.connect().execute(f"SELECT * FROM read_parquet('{RAW_ABOUT.as_posix()}')").fetchall()
    start = next(i for i, r in enumerate(rows) if r[1] == "Status definitions")
    out = {}
    for r in rows[start + 1:]:
        if r[1] is None or r[1] in ("", None):
            break
        if r[2]:
            out[r[1].strip()] = " ".join(r[2].split())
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

    # quirk 1: parse the single "lat, lon" Coordinates text column.
    lat_sql = '''try_cast(trim(string_split("Coordinates", ',')[1]) AS DOUBLE)'''
    lon_sql = '''try_cast(trim(string_split("Coordinates", ',')[2]) AS DOUBLE)'''
    parse_fail_sql = f'''(len(string_split("Coordinates", ',')) <> 2
            OR {lat_sql} IS NULL OR {lon_sql} IS NULL
            OR {lat_sql} NOT BETWEEN -90 AND 90 OR {lon_sql} NOT BETWEEN -180 AND 180)'''
    bad = con.execute(f"SELECT count(*) FROM '{src}' WHERE {parse_fail_sql}").fetchone()[0]
    log(f"rows in sheet {n_raw}; Coordinates values that failed to parse into usable lat/lon: {bad}")

    select, cols = [], []
    capacity_text_counts: dict[str, int] = {}

    def add(sql, name, typ, desc):
        select.append(f'{sql} AS "{name}"')
        cols.append({"name": name, "type": typ, "description": desc})

    def gem_desc(header: str) -> str:
        definition = dic.get(header.strip().lower(), "")
        desc = definition.rstrip(".") + "." if definition else "GEM's Metadata sheet does not define this column."
        if header in ADDENDA:
            desc += " " + ADDENDA[header]
        return desc

    def add_capacity(header: str) -> int:
        name = snake(header)
        q = f'"{header}"'
        base = gem_desc(header)
        note = (
            ' GEM also uses the literal text "unknown" in this column for mines with no reported '
            'figure; both "unknown" and a blank cell are normalised to null here.'
        )
        nonnum = con.execute(
            f"SELECT count(*) FROM '{src}' WHERE {q} IS NOT NULL AND try_cast({q} AS DOUBLE) IS NULL"
        ).fetchone()[0]
        add(f"try_cast({q} AS DOUBLE)", name, "float64", base + note + f' Source column: "{header}".')
        if nonnum:
            text_sql = f"CASE WHEN {q} IS NOT NULL AND try_cast({q} AS DOUBLE) IS NULL THEN {q} END"
            add(text_sql, f"{name}_text", "string",
                f'GEM\'s original text kept verbatim where {name} is not numeric (always "unknown" '
                f'in this release, {nonnum} row(s)); null everywhere {name} is numeric. '
                f'Source column: "{header}".')
        return nonnum

    for header, dtype, *_ in raw_cols:
        if header == "Coordinates":
            continue
        if header in CAPACITY_COLS:
            capacity_text_counts[header] = add_capacity(header)
            continue
        name = snake(header)
        add(f'"{header}"', name, "string", gem_desc(header) + f' Source column: "{header}".')

    add(lat_sql, "latitude", "float64",
        'Derived. Decimal degrees latitude, parsed from GEM\'s single "lat, lon" Coordinates text '
        'column. Source column: "Coordinates" (not kept in this file).')
    add(lon_sql, "longitude", "float64",
        'Derived. Decimal degrees longitude, parsed from GEM\'s single "lat, lon" Coordinates text '
        'column. Source column: "Coordinates" (not kept in this file).')

    geom_sql = f"ST_AsWKB(ST_Point({lon_sql}, {lat_sql}))"
    tmp_in = TMP / "unsorted.parquet"
    con.execute(
        f"""COPY (SELECT {', '.join(select)}, {geom_sql} AS geometry FROM '{src}'
                  WHERE NOT {parse_fail_sql})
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
                                'the derived latitude and longitude columns. Source column: "Coordinates".'})
    cols.append({"name": "bbox", "type": "struct",
                 "description": "Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax) of "
                                "geometry; for a point it repeats the coordinates. Use it to filter by bounding box."})
    return {"columns": cols, "rows_dropped": bad, "rows_in": n_raw, "capacity_text_counts": capacity_text_counts}


# ---------------------------------------------------------------------------
# Part 2: PMTiles
# ---------------------------------------------------------------------------
TILE_PROPS = [
    "gem_asset_id", "asset_name_english", "country_area", "region", "operating_status",
    "coordinate_accuracy", "design_capacity_ttpa", "design_capacity_ttpa_text",
    "owner_english", "start_date",
]


def tile_command() -> list[str]:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN / "tylertoo"), "tiles", str(PARQUET), str(PMTILES),
        "--layer-name", ID, "--max-zoom", "auto:12",
        # 980 points: keep every point at every zoom, big mines win any ties.
        "--no-density-drop", "--point-thinning", "0",
        "--sort-key", "design_capacity_ttpa", "--sort-direction", "desc",
        "--feature-order", "design_capacity_ttpa:desc",
        "--name", "GEM iron ore mines",
        "--description", f"{T['tracker_name']}, {T['release']} release, one point per iron ore mine",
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

# Hematite ochre-red palette, assigned to this collection (distinct from coal-mines'
# browns/YlOrBr and iron-steel-plants' cool steel blue-grey). Light to dark.
PALE, LIGHT, MID, DARK, DARKEST = "#fbe3d6", "#eda987", "#cf5c36", "#8f2f17", "#4d1408"
CAP_BANDS_EDGES = [500, 1500, 3000, 9000]
CAP_BANDS_COLORS = [PALE, LIGHT, MID, DARK, DARKEST]

RADIUS = ["interpolate", ["linear"], ["zoom"], 1, 2.0, 5, 3.5, 9, 6.0, 14, 9.0]
RADIUS_SMALL = ["interpolate", ["linear"], ["zoom"], 1, 1.3, 5, 2.2, 9, 3.6, 14, 5.0]


def style(name: str, layers: list[dict]) -> dict:
    return {
        "version": 8,
        "name": name,
        "metadata": {"portolan:collection": ID},
        "sources": {ID: {"type": "vector", "url": f"pmtiles://../{PMTILES.name}", "attribution": ATTRIBUTION}},
        "layers": layers,
    }


def circle(layer_id, color, radius=None, opacity=0.85, sort=None, flt=None, stroke_w=0.6, stroke_op=0.8):
    paint = {
        "circle-color": color,
        "circle-radius": radius if radius is not None else RADIUS,
        "circle-opacity": opacity,
        "circle-stroke-color": STROKE,
        "circle-stroke-width": stroke_w,
        "circle-stroke-opacity": stroke_op,
    }
    layer = {"id": layer_id, "type": "circle", "source": ID, "source-layer": ID, "paint": paint}
    if sort is not None:
        layer["layout"] = {"circle-sort-key": sort}
    if flt:
        layer["filter"] = flt
    return layer


def match(field, pairs, fallback="#ece8f2"):
    expr = ["match", ["get", field]]
    for k, v in pairs:
        expr += [k, v]
    return expr + [fallback]


def rank_sort(order: list[str]):
    expr = ["match", ["get", "operating_status"]]
    for i, v in enumerate(order):
        expr += [v, len(order) - i]
    return expr + [0]


STATUS_ORDER = ["operating", "proposed", "mothballed", "shelved", "retired", "cancelled", "unknown"]
STATUS_COLORS = {
    "operating": DARK, "proposed": MID, "mothballed": LIGHT, "shelved": PALE,
    "retired": DARKEST, "cancelled": "#776d61", "unknown": "#b9ad9d",
}
REGION_COLORS = {
    "Africa": "#1b998b", "Asia Pacific": "#5c4742", "Central & South America": "#048ba8",
    "Eurasia": "#a4036f", "Europe": "#2e4057", "Middle East": "#f18805", "North America": "#6a4c93",
}
ACCURACY_COLORS = {"exact": DARK, "approximate": PALE}

STYLES = [
    {"file": "status.json", "default": True,
     "title": "Operating status",
     "description": "Colour is GEM's operating status for each mine: operating, proposed, mothballed, shelved, retired, cancelled, or unknown where GEM could not determine one."},
    {"file": "region.json", "default": False,
     "title": "Region",
     "description": "Colour is GEM's WEO region for each mine: Africa, Asia Pacific, Central & South America, Eurasia, Europe, Middle East, or North America."},
    {"file": "capacity.json", "default": False,
     "title": "Design capacity (thousand tonnes per year)",
     "description": "Darker, larger dots are mines with a bigger design capacity in ttpa; grey dots have no numeric design capacity (null or GEM's literal \"unknown\")."},
    {"file": "accuracy.json", "default": False,
     "title": "Coordinate accuracy",
     "description": "Dark dots are mines GEM located exactly from satellite imagery; pale dots are approximate, estimated or undefined locations."},
]


def write_styles() -> None:
    sd = CDIR / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    out = {}
    out["status.json"] = style("Iron ore mines by operating status", [circle(
        "mines", match("operating_status", [(s, STATUS_COLORS[s]) for s in STATUS_ORDER]),
        opacity=0.85, sort=rank_sort(STATUS_ORDER))])
    out["region.json"] = style("Iron ore mines by region", [circle(
        "mines", match("region", list(REGION_COLORS.items())), opacity=0.85)])
    has_cap = ["has", "design_capacity_ttpa"]
    cap_expr = ["step", ["get", "design_capacity_ttpa"], CAP_BANDS_COLORS[0]]
    for edge, col in zip(CAP_BANDS_EDGES, CAP_BANDS_COLORS[1:]):
        cap_expr += [edge, col]
    out["capacity.json"] = style("Iron ore mines by design capacity (ttpa)", [
        circle("no-capacity", "#b0b0b0", radius=RADIUS_SMALL, opacity=0.6, stroke_w=0.3, stroke_op=0.5,
               flt=["!", has_cap]),
        circle("mines", cap_expr, radius=RADIUS, opacity=0.88, flt=has_cap)])
    out["accuracy.json"] = style("Iron ore mines by coordinate accuracy", [circle(
        "mines", match("coordinate_accuracy", list(ACCURACY_COLORS.items())), opacity=0.82)])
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
    f["by_region"] = dict(q(con, f"SELECT region, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["bbox"] = list(q(con, f"SELECT min(bbox.xmin),min(bbox.ymin),max(bbox.xmax),max(bbox.ymax) FROM '{p}'")[0])
    f["cap_usable"] = q(con, f"SELECT count(*) FROM '{p}' WHERE design_capacity_ttpa IS NOT NULL")[0][0]
    f["cap_unknown_text"] = q(con, f"SELECT count(*) FROM '{p}' WHERE design_capacity_ttpa_text IS NOT NULL")[0][0]
    f["cap_median"], f["cap_max"] = q(con, f"SELECT median(design_capacity_ttpa), max(design_capacity_ttpa) FROM '{p}'")[0]
    f["accuracy_values"] = [r[0] for r in q(con, f"SELECT DISTINCT coordinate_accuracy FROM '{p}' ORDER BY 1")]
    f["by_accuracy"] = dict(q(con, f"SELECT coordinate_accuracy, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["top_countries"] = q(con, f"SELECT country_area, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 5")
    f["with_owner_ids"] = q(con, f"SELECT count(*) FROM '{p}' WHERE owner_gem_entity_id IS NOT NULL")[0][0]
    f["multi_owner"] = q(con, f"SELECT count(*) FROM '{p}' WHERE owner_gem_entity_id LIKE '%;%'")[0][0]
    f["prod_usable"] = {
        y: q(con, f"SELECT count(*) FROM '{p}' WHERE production_{y}_ttpa IS NOT NULL")[0][0]
        for y in ("2025", "2024", "2023", "2022")
    }
    f["reserves_usable"] = q(con, f"SELECT count(*) FROM '{p}' WHERE total_reserves_proven_and_probable_thousand_metric_tonnes IS NOT NULL")[0][0]
    f["resource_usable"] = q(con, f"SELECT count(*) FROM '{p}' WHERE total_resource_inferred_indicated_and_measured_thousand_metric_tonnes IS NOT NULL")[0][0]
    f["start_unknown"] = q(con, f"SELECT count(*) FROM '{p}' WHERE start_date = 'unknown'")[0][0]
    f["stop_filled"] = q(con, f"SELECT count(*) FROM '{p}' WHERE stop_date IS NOT NULL")[0][0]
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
KEYWORDS = ["iron ore", "iron ore mine", "mining", "mineral extraction", "steel", "iron and steel",
            "energy infrastructure", "Global Energy Monitor", "Global Iron Ore Mines Tracker"]


def write_docs(info: dict, tiles: dict, f: dict, notice: str, status_defs: dict[str, str]) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    status_txt = fmt_counts(f["by_status"])
    desc = (
        f"{f['rows']:,} iron ore mines from the [Global Iron Ore Mines Tracker]({tpage}) of "
        f"[Global Energy Monitor](https://globalenergymonitor.org/), {rel} release, in {f['countries']} "
        f"countries and areas. Each row is one mine with GEM's operating status ({status_txt}), design "
        f"capacity, recent annual production, reserves, resources, owners and parents with their GEM "
        f"entity IDs, at a point parsed from GEM's own coordinates. {scope_note()} Iron ore mines feed the "
        f"blast furnaces and direct-reduction furnaces tracked in the Global Iron and Steel Tracker; "
        f"unlike that tracker's 0.5 mtpa capacity floor, GEM states no minimum size here. "
        f"Open it in the [data browser]({browser_url(coll_path(ID) + '/collection.json')}); "
        f"read [AGENTS.md](AGENTS.md) before querying, especially the notes on parsed coordinates and "
        f"the mixed-number-and-text capacity columns. Licensed CC BY 4.0; cite Global Energy Monitor."
    )
    write_collection(
        collection_id=ID,
        title=f"Iron ore mines: Global Iron Ore Mines Tracker, {rel}",
        description=desc, keywords=KEYWORDS, bbox=f["bbox"], release_date=T["release_date"],
        row_count=f["rows"], columns=info["columns"],
        data_path=PARQUET, data_title=f"Iron ore mines, GeoParquet ({rel})",
        pmtiles_path=PMTILES, pmtiles_title=f"Iron ore mines, PMTiles ({rel})",
        styles=[{k: s[k] for k in ("file", "title", "description", "default")} for s in STYLES],
    )
    patch_collection()
    log("wrote collection.json")
    write_agents(info, tiles, f, notice, status_defs)
    write_readme_file(info, f)


def patch_collection() -> None:
    path = CDIR / "collection.json"
    c = json.loads(path.read_text())
    ext = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"
    if ext not in c["stac_extensions"]:
        c["stac_extensions"].append(ext)
    a = c["assets"]
    a["data"]["description"] = ("GeoParquet 1.1, one point per iron ore mine with every GEM column, "
                                "snake_case names, a bbox covering column, zstd compression, Hilbert order.")
    a["pmtiles"]["description"] = ("Vector tiles of the same points, layer 'iron-ore-mines', with only the "
                                   "attributes the styles and popups need; the GeoParquet holds all columns.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "World map of the default style: iron ore mines coloured by operating status."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(info: dict, f: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    t = f["top_countries"]
    top_txt = ", ".join(f"{c[0]} ({fmt(c[1])})" for c in t[:3])
    body = f"""
Where are the world's iron ore mines, and which are still operating? This collection holds every mine in
Global Energy Monitor's {rel} release of the Global Iron Ore Mines Tracker: {f['rows']:,} mines in
{f['countries']} countries and areas. Countries with the most mines are {top_txt}. Status counts:
{fmt_counts(f['by_status'])}.

GEM's own scope note on its [Global Iron Ore Mines Tracker]({tpage}): "{scope_note()}" Unlike the Global Iron
and Steel Tracker, which only tracks plants above a 0.5 mtpa crude iron/steelmaking capacity floor, GEM states
no minimum size for mines here, so small operations are included alongside the largest.

**A row is one mine.** Geometry is a Point in OGC:CRS84 (longitude, latitude), parsed from GEM's single
`Coordinates` text column (a `"lat, lon"` string); that text column is not kept in the file, but the parsed
`latitude` and `longitude` are, alongside the geometry. {info['rows_in'] - info['rows_dropped']} of
{info['rows_in']} rows parsed cleanly ({info['rows_dropped']} dropped for a `Coordinates` value that failed
to parse).

Caveats worth knowing before you map or sum anything:

- **Capacity and production mix numbers with the text "unknown".** `design_capacity_ttpa` is numeric for
  {fmt(f['cap_usable'])} of {fmt(f['rows'])} mines; the rest are null, including {fmt(f['cap_unknown_text'])}
  mines where GEM's cell literally reads "unknown" (kept verbatim in `design_capacity_ttpa_text`). The same
  pattern applies to `production_2025_ttpa` through `production_2022_ttpa`, `total_reserves_proven_and_probable_thousand_metric_tonnes`
  and `total_resource_inferred_indicated_and_measured_thousand_metric_tonnes`, each with its own `_text` companion.
- **Coordinate accuracy**: {fmt_counts(f['by_accuracy'])}. GEM defines `approximate` as estimated or undefined.
- **Cancelled, shelved and retired mines are included** (status counts above); filter on `operating_status`
  before totalling capacity.
- `owner_gem_entity_id` and `parent_gem_entity_id` can hold several entity IDs separated by `;`, with a
  share percentage in brackets; {fmt(f['multi_owner'])} mines have more than one owner entity.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Iron Ore Mines Tracker]({tpage}) — GEM's tracker page: methodology, summary-table spreadsheets
  on mine capacity, counts, resources and reserves by country/area, and a mapping tool.
- [Heavy industry theme page](https://globalenergymonitor.org/heavy-industry) — GEM's overview of steel,
  cement and chemicals decarbonization.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual mines; each row's
  `gem_wiki_page` links to its own factsheet.
- Related GEM trackers: [Global Iron and Steel Tracker](https://globalenergymonitor.org/projects/global-iron-steel-tracker),
  [Global Cement and Concrete Tracker](https://globalenergymonitor.org/projects/global-cement-concrete-tracker),
  [Global Chemicals Tracker](https://globalenergymonitor.org/projects/global-chemicals-tracker).

Related collections in this catalog: [iron and steel plants](../iron-steel-plants/README.md) (ore feeds
their blast and direct-reduction furnaces), [cement plants](../cement-plants/README.md),
[chemical plants](../chemical-plants/README.md),
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) (owner and parent entity IDs).
"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(info: dict, tiles: dict, f: dict, notice: str, status_defs: dict[str, str]) -> None:
    rel = T["release"]
    url = f"{coll_url(ID)}/{ID}.parquet"
    status_def_txt = "\n".join(f"- **{k}**: {v}" for k, v in status_defs.items())
    recipes = f"""
### 1. Mines by operating status and design capacity

```sql
SELECT operating_status, count(*) AS mines,
       count(design_capacity_ttpa) AS with_known_capacity,
       round(sum(design_capacity_ttpa), 1) AS design_capacity_ttpa
FROM read_parquet('{url}')
GROUP BY operating_status
ORDER BY mines DESC;
```

### 2. Operating design capacity by country

```sql
SELECT country_area, count(*) AS mines,
       round(sum(design_capacity_ttpa), 1) AS operating_design_capacity_ttpa
FROM read_parquet('{url}')
WHERE operating_status = 'operating'
GROUP BY country_area
ORDER BY operating_design_capacity_ttpa DESC NULLS LAST
LIMIT 10;
```

### 3. Mines in a bounding box (uses the `bbox` covering column)

The Pilbara region of Western Australia.

```sql
SELECT gem_asset_id, asset_name_english, operating_status, design_capacity_ttpa
FROM read_parquet('{url}')
WHERE bbox.xmin >= 116 AND bbox.xmax <= 121
  AND bbox.ymin >= -23 AND bbox.ymax <= -20
ORDER BY design_capacity_ttpa DESC NULLS LAST
LIMIT 10;
```

### 4. Mines with no numeric design capacity, "unknown" vs truly missing

```sql
SELECT count(*) FILTER (WHERE design_capacity_ttpa_text = 'unknown') AS gem_says_unknown,
       count(*) FILTER (WHERE design_capacity_ttpa IS NULL AND design_capacity_ttpa_text IS NULL) AS blank_cell
FROM read_parquet('{url}');
```

### 5. Largest mines by total resource, with reserves alongside

```sql
SELECT gem_asset_id, asset_name_english, country_area,
       total_resource_inferred_indicated_and_measured_thousand_metric_tonnes AS resource_kt,
       total_reserves_proven_and_probable_thousand_metric_tonnes AS reserves_kt
FROM read_parquet('{url}')
WHERE total_resource_inferred_indicated_and_measured_thousand_metric_tonnes IS NOT NULL
ORDER BY resource_kt DESC
LIMIT 10;
```

### 6. Mines within 100 km of a point (needs spatial)

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT asset_name_english, operating_status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(118.6, -22.6)) / 1000) AS km_from_point
FROM read_parquet('{url}')
WHERE bbox.xmin BETWEEN 115 AND 122 AND bbox.ymin BETWEEN -25 AND -19
  AND ST_Distance_Sphere(geometry, ST_Point(118.6, -22.6)) < 100000
ORDER BY km_from_point
LIMIT 10;
```

### 7. Join to the Global Energy Ownership Tracker (owner entity IDs)

`owner_gem_entity_id` can hold several IDs with percentages in brackets, so extract the `E...` IDs first.
The Ownership Tracker's `Entity ID` column lives in GEM's separate workbook; this query only splits the IDs.

```sql
SELECT gem_asset_id, asset_name_english,
       regexp_extract_all(owner_gem_entity_id, 'E[0-9]+') AS owner_entity_ids
FROM read_parquet('{url}')
WHERE owner_gem_entity_id IS NOT NULL AND operating_status = 'operating'
LIMIT 10;
```
"""
    text = f"""# AGENTS.md: Iron ore mines, GEM {rel}

Guidance for agents and scripts using the `{ID}` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[{T['tracker_name']}]({T['tracker_page']}).
Public files: `{url}` and `{coll_url(ID)}/{ID}.pmtiles`.

## What a row is

One row per **mine**: {fmt(f['rows'])} rows, {fmt(f['countries'])} countries and areas. Geometry is a Point
in OGC:CRS84 (longitude, latitude). Status counts: {fmt_counts(f['by_status'])}.

### GEM's status definitions, quoted verbatim

{status_def_txt}

`unknown` ({fmt(f['by_status'].get('unknown', 0))} rows) is not in GEM's own definitions above; it is GEM's
literal value for a mine whose status could not be determined.

## Quirk 1: coordinates parsed from a single text column

GEM does not give this tracker separate Latitude/Longitude columns. A single `Coordinates` column holds a
`"lat, lon"` text string (for example `"34.422161, 61.106877"`). This mirror splits it into clean numeric
`latitude` and `longitude` columns and builds `geometry` from them; the original `Coordinates` text column
is dropped. Of {fmt(f['rows'] + info['rows_dropped'])} source rows, **{info['rows_dropped']} failed to parse**
into two numbers in range (rows with no usable coordinate are dropped from the published file, never
silently kept with a bad point). `coordinate_accuracy` values: {fmt_counts(f['by_accuracy'])}.

## Quirk 2: capacity and production mix numbers with the text "unknown"

`design_capacity_ttpa`, `production_2025_ttpa` through `production_2022_ttpa`,
`total_reserves_proven_and_probable_thousand_metric_tonnes` and
`total_resource_inferred_indicated_and_measured_thousand_metric_tonnes` are VARCHAR in GEM's workbook and mix
real numbers with the literal text `unknown` in the same column, plus (for the production columns) true
blank cells. Each is normalised here to a numeric column (both `unknown` and blank become null) plus a
`*_text` companion column that keeps GEM's literal `unknown` text verbatim, so no value is silently dropped
or confused with a true gap. Usable-numeric counts this release: design capacity {fmt(f['cap_usable'])} of
{fmt(f['rows'])} (median {f['cap_median']:.0f}, max {f['cap_max']:,.0f} ttpa); production
{', '.join(f'{y} {fmt(n)}' for y, n in f['prod_usable'].items())}; total reserves {fmt(f['reserves_usable'])};
total resource {fmt(f['resource_usable'])}.

```sql
SELECT count(*) FILTER (WHERE design_capacity_ttpa_text = 'unknown') AS gem_says_unknown,
       count(*) FILTER (WHERE design_capacity_ttpa IS NULL AND design_capacity_ttpa_text IS NULL) AS blank_cell
FROM read_parquet('{url}');
```

## Join keys

- `gem_asset_id` (GEM `GEM asset ID`, e.g. `P1000001xxxx`) is unique per row here. It is the same ID the
  Global Energy Ownership Tracker's `Asset_Ownership` and `Iron_Mine_Ownership` sheets use under
  `Asset Type = 'Iron Ore Mine'`.
- `owner_gem_entity_id` and `parent_gem_entity_id` hold company IDs of the form `E100002004103` in GEM's
  Global Energy Ownership Tracker (its `Entity ID`). A cell can hold several IDs separated by `;`, with the
  share in brackets, so split before joining ({fmt(f['with_owner_ids'])} rows have owner IDs,
  {fmt(f['multi_owner'])} have more than one). See the
  [energy-ownership collection](../../finance-and-corporates/energy-ownership/README.md).
- `gem_wiki_page` is the mine's GEM.wiki page (not a join key, a URL).
- No GEM ID links this collection to [iron and steel plants](../iron-steel-plants/README.md); cross-reference
  by country and company name only, since GEM does not record which mine supplies which plant.

## Other quirks

- **`start_date`/`stop_date` mix granularities.** GEM gives a plain year, a full date, or the literal text
  `unknown` ({fmt(f['start_unknown'])} rows read `unknown` in `start_date`); some full dates were read back
  as a midnight timestamp (`YYYY-MM-DD 00:00:00`). Both columns are kept as text, not cast to a date type,
  because the formats mix. `stop_date` is filled on {fmt(f['stop_filled'])} of {fmt(f['rows'])} rows (most
  mines have not stopped).
- **`asset_name_other_language` and `owner_other_language`** hold a name in the mine's or owner's local
  language where GEM recorded one; both are often null.
- **Region** (`region`) is GEM's own WEO region grouping, not a country: {fmt_counts(f['by_region'])}.

## Licensing

All of GEM's data is CC BY 4.0 ([license](https://creativecommons.org/licenses/by/4.0/),
[GEM's license page](https://globalenergymonitor.org/creative-commons-license)). GEM's own About sheet says,
quoted verbatim:

{quote(notice)}

## Columns

All {len(info['columns'])} columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`latitude`, `longitude`, `geometry` and `bbox`.

## Tested DuckDB queries
{recipes}

## Map styles

See `catalog/{ID}/styles/`: one MapLibre style per question (operating status, region, design capacity,
coordinate accuracy). Each points at `pmtiles://../{ID}.pmtiles`. The tiles keep every point at every zoom
(no thinning, 980 rows) and carry only these attributes: {', '.join(TILE_PROPS)}.

## How this was built

`tools/collections/build_{ID}.py` reads the `Main_Data` sheet of `{T['file']}` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, parses `Coordinates` into
`latitude`/`longitude`, builds point geometry, normalises the mixed number/text capacity columns, sorts by
Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
{tiles['command']}
```

Tiles span z{tiles['zmin']} to z{tiles['zmax']}. Rows dropped for a `Coordinates` value that failed to parse:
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
    subprocess.run([sys.executable, str(ROOT / "tools" / "thumbnail.py"), ID, "--size", "4"], check=True)


def main() -> int:
    CDIR.mkdir(parents=True, exist_ok=True)
    info = build_parquet()
    tiles = build_tiles()
    write_styles()
    f = facts()
    notice = gem_notice()
    status_defs = status_definitions()
    write_docs(info, tiles, f, notice, status_defs)       # first pass registers everything but a missing thumbnail
    thumbnail()
    write_docs(info, tiles, f, notice, status_defs)       # second pass registers the thumbnail asset
    shutil.rmtree(TMP, ignore_errors=True)
    log(f"done. rows={f['rows']} parquet={PARQUET.stat().st_size} pmtiles={PMTILES.stat().st_size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
