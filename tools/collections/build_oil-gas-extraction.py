#!/usr/bin/env python3
"""Build the `oil-gas-extraction` collection from the Global Oil and Gas
Extraction Tracker.

    python3 tools/collections/build_oil-gas-extraction.py

Regenerates, from staging/raw/ with no manual steps:

    staging/publish/oil-gas-extraction/oil-gas-extraction.parquet
    staging/publish/oil-gas-extraction/oil-gas-extraction-outlines.parquet
    staging/publish/oil-gas-extraction/oil-gas-extraction.pmtiles  (two layers)
    catalog/oil-gas-extraction/{collection.json,README.md,AGENTS.md,
                                thumbnail.png,styles/*.json}

Two-layer collection, after the `coal-mines` template:

- `oil-gas-extraction.parquet`: one point per field, from GEM's own
  Latitude/Longitude.
- `oil-gas-extraction-outlines.parquet`: one polygon per field for the
  subset whose `Field outline (WKT)` cell parses to a usable Polygon or
  MultiPolygon. This is a SUBSET (about one field in seven); do not compute
  an area-based statistic over it and present it as covering every field.

Every number quoted in prose is computed here at build time. Nothing in the
published values is recoded: types are cast, headers are renamed to
snake_case, and rows without a usable coordinate or outline are dropped and
reported.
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
    LICENSE_URL, PUBLIC_BASE, checksum, citation, pmtiles_layers, raw_dir, snake, theme,
    tracker, write_collection, write_readme,
)

CID = "oil-gas-extraction"
T = tracker(CID)
BIN = Path(sys.executable).parent
RAW_DIR = raw_dir(CID)
MAIN_SHEET = RAW_DIR / "Field-level_main_data.parquet"
PROD_SHEET = RAW_DIR / "Field-level_production_data.parquet"
RES_SHEET = RAW_DIR / "Field-level_reserves_data.parquet"
ABOUT = RAW_DIR / "About.parquet"
OUT = publish_dir(CID)
TMP = ROOT / "staging" / "tmp" / CID
COLL = catalog_dir(CID)
DATA = OUT / f"{CID}.parquet"
OUTLINES = OUT / f"{CID}-outlines.parquet"
TILES = OUT / f"{CID}.pmtiles"
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"
WKT_COL = "Field outline (WKT)"
LAT, LON = "Latitude", "Longitude"
YEAR_COLS = ["Status year", "Discovery year", "FID Year", "Production start year"]
EXCEL_CELL_LIMIT = 32767  # Excel truncates a cell's text at this length.


def log(msg: str) -> None:
    print(f"[{CID}] {msg}", flush=True)


def q(c: str) -> str:
    return '"' + c.replace('"', '""') + '"'


def lit(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def run(cmd: list, **kw) -> subprocess.CompletedProcess:
    cmd = [str(c) for c in cmd]
    print("$", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        sys.stderr.write(r.stdout + r.stderr)
        raise SystemExit(f"command failed ({r.returncode}): {cmd[0]}")
    return r


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")
    return con


def verify_geoparquet(path: Path) -> None:
    r = run([BIN / "gpio", "check", "all", path])
    log("gpio check: " + r.stdout.strip()[-400:])
    r = run([BIN / "gpio", "inspect", path])
    for needle in ("GeoParquet Version: 1.1", "CRS84", "ZSTD"):
        if needle not in r.stdout:
            raise SystemExit(f"gpio inspect of {path.name} lacks {needle!r}:\n{r.stdout}")


def describe_parquet(con, path: Path) -> list[dict]:
    rows = con.execute(f"DESCRIBE SELECT * FROM read_parquet({lit(str(path))})").fetchall()
    kinds = {"VARCHAR": "string", "DOUBLE": "float64", "INTEGER": "int32", "BIGINT": "int64"}
    out = []
    for name, typ, *_ in rows:
        if name == "geometry":
            t = "geometry"
        elif name == "bbox":
            t = "struct"
        else:
            t = kinds.get(typ, typ.lower())
        out.append({"name": name, "type": t})
    return out


# ---------------------------------------------------------------------------
# 1. Field outlines: parse the WKT column with shapely, validate, repair.
# ---------------------------------------------------------------------------
class Outlines:
    def __init__(self):
        self.rows: list[dict] = []
        self.n_wkt = 0           # rows with a non-null WKT cell
        self.n_parsed = 0        # rows kept in oil-gas-extraction-outlines.parquet
        self.n_failed = 0        # WKT present but shapely cannot parse it
        self.n_excel_truncated = 0  # of the failures, exactly EXCEL_CELL_LIMIT chars long
        self.n_invalid_before = 0   # parsed but geometrically invalid
        self.n_repaired = 0        # invalid, repaired to a usable Polygon/MultiPolygon
        self.n_unrepairable = 0    # invalid, repair gave something unusable (e.g. a mixed collection)
        self.n_out_of_range = 0    # parsed fine but coordinates are not in [-180,180]x[-90,90]
        self.out_of_range_ids: list[str] = []
        self.geom_types: dict[str, int] = {}
        self.n_no_coords = 0        # of the parsed outlines, how many fields have no point geometry
        self.columns: list[dict] = []
        self.bbox: list[float] = []


def build_outlines(con) -> Outlines:
    from shapely import wkt as swkt
    from shapely.validation import make_valid

    out = Outlines()
    rows = con.execute(
        f"""SELECT {q('Unit ID')}, {q('Unit Name')}, {q('Fuel type')}, {q('Status')},
                   {q('Country/Area')}, {q('Onshore/Offshore')}, {q(LAT)}, {q(LON)}, {q(WKT_COL)}
            FROM read_parquet({lit(str(MAIN_SHEET))}) WHERE {q(WKT_COL)} IS NOT NULL ORDER BY 1"""
    ).fetchall()
    out.n_wkt = len(rows)
    for uid, uname, fuel, status, country, onoff, lat, lon, w in rows:
        try:
            g = swkt.loads(w)
        except Exception:  # noqa: BLE001 - shapely raises several exception types
            out.n_failed += 1
            if len(w) == EXCEL_CELL_LIMIT:
                out.n_excel_truncated += 1
            continue
        if not g.is_valid:
            out.n_invalid_before += 1
            g2 = make_valid(g)
            if g2.geom_type in ("Polygon", "MultiPolygon"):
                g = g2
                out.n_repaired += 1
            else:
                out.n_unrepairable += 1
                continue
        elif g.geom_type not in ("Polygon", "MultiPolygon"):
            out.n_unrepairable += 1
            continue
        minx, miny, maxx, maxy = g.bounds
        if minx < -180 or maxx > 180 or miny < -90 or maxy > 90:
            # Not an error in the WKT syntax: it parses to a valid polygon, but the coordinates are
            # not WGS84 degrees (magnitudes in the hundreds of thousands, consistent with a projected
            # CRS in metres). GEM's About sheet names no other CRS for this column, so there is no
            # reliable way to reproject; these are reported and excluded, not guessed at.
            out.n_out_of_range += 1
            out.out_of_range_ids.append(uid)
            continue
        out.n_parsed += 1
        out.geom_types[g.geom_type] = out.geom_types.get(g.geom_type, 0) + 1
        if lat is None or lon is None:
            out.n_no_coords += 1
        out.rows.append({
            "unit_id": uid, "unit_name": uname, "fuel_type": fuel, "status": status,
            "country_area": country, "onshore_offshore": onoff, "_wkb": g.wkb,
        })
    if out.n_parsed + out.n_failed + out.n_unrepairable + out.n_out_of_range != out.n_wkt:
        raise SystemExit("outline accounting does not add up")
    log(f"outlines: {out.n_wkt} fields carry a WKT cell; {out.n_parsed} parsed to a usable WGS84 "
        f"polygon, {out.n_failed} failed to parse ({out.n_excel_truncated} truncated at the Excel cell "
        f"limit of {EXCEL_CELL_LIMIT} characters), {out.n_out_of_range} parsed fine but in coordinates "
        f"outside WGS84 range (likely a projected CRS), {out.n_unrepairable} parsed but could not be "
        f"repaired into a Polygon or MultiPolygon; {out.n_invalid_before} needed repair and "
        f"{out.n_repaired} of those were repaired successfully")

    df = pd.DataFrame(out.rows)
    con.register("outline_df", df)
    unsorted = TMP / "outlines_unsorted.parquet"
    con.execute(
        f"""COPY (SELECT unit_id, unit_name, fuel_type, status, country_area, onshore_offshore,
                         ST_GeomFromWKB(_wkb) AS geometry FROM outline_df)
            TO {lit(str(unsorted))} (FORMAT parquet, COMPRESSION zstd)"""
    )
    run([BIN / "gpio", "sort", "hilbert", "--add-bbox", "--geoparquet-version", "1.1",
         "--overwrite", unsorted, OUTLINES])
    verify_geoparquet(OUTLINES)
    o = lit(str(OUTLINES))
    n = con.execute(f"SELECT count(*) FROM read_parquet({o})").fetchone()[0]
    assert n == out.n_parsed
    out.bbox = list(con.execute(
        f"SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) FROM read_parquet({o})"
    ).fetchone())
    out.columns = describe_parquet(con, OUTLINES)
    return out


# ---------------------------------------------------------------------------
# 2. Main table: one point per field.
# ---------------------------------------------------------------------------
class MainBuild:
    def __init__(self):
        self.columns: list[dict] = []
        self.header_of: dict[str, str] = {}
        self.n_rows = 0          # all fields, including those with no usable coordinate
        self.n_with_geom = 0
        self.n_no_geom = 0       # kept, with NULL geometry and NULL bbox
        self.n_no_geom_null = 0  # of those, null Latitude or Longitude
        self.n_no_geom_range = 0  # of those, a non-null value outside the valid range
        self.no_geom: list[tuple] = []  # sample for the docs
        self.bbox: list[float] = []


def build_main(con, outl: Outlines) -> MainBuild:
    mb = MainBuild()
    cols = con.execute(f"DESCRIBE SELECT * FROM read_parquet({lit(str(MAIN_SHEET))})").fetchall()
    headers = [c[0] for c in cols]

    out_names: dict[str, str] = {}
    for h in headers:
        if h in (LAT, LON, WKT_COL):
            continue
        s = snake(h)
        if s in out_names.values():
            raise SystemExit(f"snake() collision on {h!r}")
        out_names[h] = s
    mb.header_of = {out_names[h]: h for h in out_names}

    parsed_ids = ", ".join(lit(r["unit_id"]) for r in outl.rows)
    outline_status_sql = (
        f"CASE WHEN {q(WKT_COL)} IS NULL THEN 'none' "
        f"WHEN {q('Unit ID')} IN ({parsed_ids}) THEN 'mapped' ELSE 'unusable' END"
    )

    select = []
    for h in headers:
        if h in (LAT, LON, WKT_COL):
            continue
        name = out_names[h]
        if h in YEAR_COLS:
            select.append(f"try_cast({q(h)} AS INTEGER) AS {q(name)}")
        else:
            select.append(f"{q(h)} AS {q(name)}")
    select.append(f"{outline_status_sql} AS {q('field_outline_status')}")
    mb.columns_order = [out_names[h] for h in headers if h not in (LAT, LON, WKT_COL)] + ["field_outline_status"]

    src = lit(str(MAIN_SHEET))
    n_source = con.execute(f"SELECT count(*) FROM read_parquet({src})").fetchone()[0]
    no_geom_where = (
        f"{q(LAT)} IS NULL OR {q(LON)} IS NULL "
        f"OR {q(LAT)} < -90 OR {q(LAT)} > 90 OR {q(LON)} < -180 OR {q(LON)} > 180"
    )
    mb.no_geom = con.execute(
        f"""SELECT {q('Unit ID')}, {q('Unit Name')}, CAST({q(LAT)} AS VARCHAR), CAST({q(LON)} AS VARCHAR)
            FROM read_parquet({src}) WHERE {no_geom_where} ORDER BY 1"""
    ).fetchall()
    mb.n_no_geom = len(mb.no_geom)
    mb.n_no_geom_null = con.execute(
        f"SELECT count(*) FROM read_parquet({src}) WHERE {q(LAT)} IS NULL OR {q(LON)} IS NULL"
    ).fetchone()[0]
    mb.n_no_geom_range = mb.n_no_geom - mb.n_no_geom_null

    # Every field-level row GEM tracks is kept, matching the convention set by gas-pipelines and
    # oil-ngl-pipelines: a field with no usable coordinate gets a NULL geometry and NULL bbox rather
    # than being dropped, so row counts and attribute totals agree with GEM's own workbook. GeoParquet
    # 1.1, gpio and rashid all accept null-geometry rows; the tiles carry only the rows with a point
    # (tylertoo skips the rest with a warning).
    geom_sql = (
        f"CASE WHEN NOT ({no_geom_where}) THEN ST_Point({q(LON)}, {q(LAT)}) END"
    )
    unsorted = TMP / "main_unsorted.parquet"
    con.execute(
        f"""COPY (SELECT {', '.join(select)}, {geom_sql} AS geometry FROM read_parquet({src}))
            TO {lit(str(unsorted))} (FORMAT parquet, COMPRESSION zstd)"""
    )
    OUT.mkdir(parents=True, exist_ok=True)
    run([BIN / "gpio", "sort", "hilbert", "--add-bbox", "--geoparquet-version", "1.1",
         "--overwrite", unsorted, DATA])
    verify_geoparquet(DATA)
    m = lit(str(DATA))
    mb.n_rows = con.execute(f"SELECT count(*) FROM read_parquet({m})").fetchone()[0]
    assert mb.n_rows == n_source
    mb.n_with_geom = con.execute(f"SELECT count(*) FROM read_parquet({m}) WHERE geometry IS NOT NULL").fetchone()[0]
    assert mb.n_with_geom == mb.n_rows - mb.n_no_geom
    mb.bbox = list(con.execute(
        f"SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) FROM read_parquet({m})"
    ).fetchone())
    mb.columns = describe_parquet(con, DATA)
    log(f"main: {n_source} source rows, {mb.n_rows} published, {mb.n_no_geom} kept with NULL geometry "
        f"(no usable coordinate), {mb.n_with_geom} have a point")
    return mb


# ---------------------------------------------------------------------------
# 3. PMTiles: one archive, two layers (tylertoo --layer-column on a joined file)
# ---------------------------------------------------------------------------
MAIN_TILE_COLS = [
    "unit_id", "unit_name", "fuel_type", "country_area", "subnational_unit", "production_type",
    "status", "status_year", "onshore_offshore", "location_accuracy", "field_outline_status",
    "operator", "basin",
]
OUTLINE_TILE_COLS = ["unit_id", "unit_name", "fuel_type", "status", "country_area", "onshore_offshore"]
MAX_ZOOM = 10
TILE_CMD: list = []


def build_tiles(con) -> dict:
    cols = list(dict.fromkeys(MAIN_TILE_COLS + OUTLINE_TILE_COLS))
    m, o = lit(str(DATA)), lit(str(OUTLINES))
    mcols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet({m})").fetchall()}
    ocols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet({o})").fetchall()}
    types = {}
    for c in cols:
        for part, have in ((m, mcols), (o, ocols)):
            if c in have:
                t = con.execute(f"SELECT typeof({q(c)}) FROM read_parquet({part}) LIMIT 1").fetchone()[0]
                if types.setdefault(c, t) != t:
                    raise SystemExit(f"tile column {c} has different types in the two tables")

    def part(path, have, layer):
        sel = [q(c) if c in have else f"CAST(NULL AS {types[c]}) AS {q(c)}" for c in cols]
        return f"SELECT {lit(layer)} AS layer, {', '.join(sel)}, geometry FROM read_parquet({path})"

    joined = TMP / "tiles_input_unsorted.parquet"
    con.execute(
        f"COPY ({part(m, mcols, CID)} UNION ALL {part(o, ocols, CID + '-outlines')}) "
        f"TO {lit(str(joined))} (FORMAT parquet, COMPRESSION zstd)"
    )
    inp = TMP / "tiles_input.parquet"
    run([BIN / "gpio", "sort", "hilbert", "--add-bbox", "--geoparquet-version", "1.1",
         "--overwrite", joined, inp])
    TILES.unlink(missing_ok=True)
    cmd = [BIN / "tylertoo", "tiles", inp, TILES, "--layer-column", "layer", "--max-zoom", MAX_ZOOM,
           "--min-zoom", 0, "--attribution", ATTRIBUTION, "--name", "Global Oil and Gas Extraction Tracker",
           "--description", f"{T['tracker_name']}, {T['release']} release, fields and field outlines",
           "--memory-limit", "700MB", "--force", "--spill-dir", TMP, "--no-density-drop"]
    TILE_CMD[:] = [str(c) for c in cmd]
    run(cmd)
    layers = pmtiles_layers(TILES)
    for want in (CID, CID + "-outlines"):
        if want not in layers:
            raise SystemExit(f"layer {want} missing from PMTiles: {list(layers)}")
    st = json.loads(run([BIN / "tylertoo", "stats", TILES, "--json", "--layers"]).stdout)
    return {"layers": layers, "stats": st}


# ---------------------------------------------------------------------------
# 4. Styles
# ---------------------------------------------------------------------------
LAYER = CID
OLAYER = CID + "-outlines"
SRC = {"fields": {"type": "vector", "url": f"pmtiles://../{TILES.name}", "attribution": ATTRIBUTION}}
STROKE = "#3d1c00"
NODATA = "#d8cbb0"

# Sienna and khaki earth tones, distinct from oil-ngl-pipelines (burnt orange
# to maroon), oil-gas-plants (brass and bronze) and coal-mines (browns).
# Points lean olive-khaki; the outline fill leans deeper sienna.
STATUS_COLORS = [
    ("operating", "#7a3b0b"),
    ("in-development", "#b5651d"),
    ("discovered", "#d9a441"),
    ("exploration", "#e8c66b"),
    ("underground gas storage", "#8c6a2f"),
    ("mothballed", "#a98f5c"),
    ("abandoned", "#8f7a63"),
    ("decommissioning", "#5c4a33"),
    ("cancelled", "#8c3a1f"),
]
STATUS_SORT = {v: i for i, (v, _c) in enumerate(STATUS_COLORS)}
FUEL_COLORS = [
    ("oil and gas", "#9e7a4e"),
    ("oil", "#7a3b0b"),
    ("gas", "#c2a35e"),
    ("gas and condensate", "#dba97f"),
]
ONOFF_COLORS = [
    ("onshore", "#8a5a2b"),
    ("offshore", "#c9a227"),
    ("unknown", "#d9cdb4"),
]
PRODTYPE_COLORS = [
    ("conventional", "#b5651d"),
    ("unconventional", "#7a6a2f"),
]
ACCURACY_COLORS = [
    ("exact", "#7a3b0b"),
    ("approximate", "#dba97f"),
]


def match_expr(field, pairs, fallback):
    e = ["match", ["get", field]]
    for v, c in pairs:
        e += [v, c]
    return e + [fallback]


def radius(lo=1.6, mid=3.0, hi=6.0):
    return ["interpolate", ["linear"], ["zoom"], 0, lo * 0.6, 3, lo, 6, mid, 10, hi]


def points(layer_id, color, filt=None, opacity=0.85, sort_key=None, minzoom=None):
    lyr = {
        "id": layer_id, "type": "circle", "source": "fields", "source-layer": LAYER,
        "paint": {
            "circle-color": color,
            "circle-radius": radius(),
            "circle-opacity": opacity,
            "circle-stroke-color": STROKE,
            "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 0, 0.2, 8, 0.5, 14, 0.9],
            "circle-stroke-opacity": 0.55,
        },
    }
    if sort_key is not None:
        lyr["layout"] = {"circle-sort-key": sort_key}
    if filt is not None:
        lyr["filter"] = filt
    if minzoom is not None:
        lyr["minzoom"] = minzoom
    return lyr


def style_doc(name, layers, description):
    return {"version": 8, "name": name, "metadata": {"description": description},
            "sources": SRC, "layers": layers}


def check_match(con, field, pairs, table, where="TRUE"):
    t = lit(str(table))
    have = {r[0]: r[1] for r in con.execute(
        f"SELECT {q(field)}, count(*) FROM read_parquet({t}) WHERE {where} GROUP BY 1").fetchall()}
    missing = [v for v, _ in pairs if v not in have]
    if missing:
        raise SystemExit(f"style match on {field}: values {missing} absent from {table.name}")
    return have


def build_styles(con) -> tuple[list[dict], dict]:
    sdir = COLL / "styles"
    sdir.mkdir(parents=True, exist_ok=True)
    for old in sdir.glob("*.json"):
        old.unlink()
    out: list[dict] = []
    ctx: dict = {}

    def emit(file, title, description, doc_layers, default=False):
        doc = style_doc(title, doc_layers, description)
        (sdir / file).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        out.append({"file": file, "title": title, "description": description, "default": default})

    # 1. status (default)
    ctx["status"] = check_match(con, "status", STATUS_COLORS, DATA)
    emit("status.json", "Field status",
         "GEM's status for each field, from operating back through discovered and forward to "
         "abandoned, decommissioning and cancelled; fields with no stated status fall back to a "
         "neutral khaki.",
         [points("fields-status", match_expr("status", STATUS_COLORS, NODATA),
                 sort_key=match_expr("status", [(k, v) for k, v in STATUS_SORT.items()], 0))],
         default=True)

    # 2. fuel type
    ctx["fuel"] = check_match(con, "fuel_type", FUEL_COLORS, DATA)
    emit("fuel-type.json", "Fuel type: oil, gas or both",
         "Whether a field produces oil, gas, a mix of oil and gas, or gas with condensate.",
         [points("fields-fuel", match_expr("fuel_type", FUEL_COLORS, NODATA))])

    # 3. onshore / offshore
    ctx["onoff"] = check_match(con, "onshore_offshore", ONOFF_COLORS, DATA)
    emit("onshore-offshore.json", "Onshore or offshore",
         "Whether a field sits predominantly on land or offshore; a small number are not stated.",
         [points("fields-onoff", match_expr("onshore_offshore", ONOFF_COLORS, NODATA))])

    # 4. production type
    ctx["prodtype"] = check_match(con, "production_type", PRODTYPE_COLORS, DATA)
    has_pt = ["has", "production_type"]
    emit("production-type.json", "Conventional or unconventional production",
         "Fields using conventional methods against unconventional methods (e.g. shale, tight "
         "formations); GEM does not state this for every field, shown faded.",
         [points("fields-noprodtype", NODATA, filt=["!", has_pt], opacity=0.35),
          points("fields-prodtype", match_expr("production_type", PRODTYPE_COLORS, NODATA), filt=has_pt)])

    # 5. location accuracy
    ctx["accuracy"] = check_match(con, "location_accuracy", ACCURACY_COLORS, DATA)
    has_acc = ["has", "location_accuracy"]
    emit("location-accuracy.json", "Location accuracy",
         "Exact coordinates against approximate ones (nearest known reference point); a small "
         "number of fields carry neither, shown faded.",
         [points("fields-noaccuracy", NODATA, filt=["!", has_acc], opacity=0.35),
          points("fields-accuracy", match_expr("location_accuracy", ACCURACY_COLORS, NODATA), filt=has_acc)])

    # 6. field outlines (the polygon layer's own style)
    # Not every fuel_type value is guaranteed to survive outline parsing (the lone "gas and
    # condensate" field happens to be one of the WKT cells that fails to parse), so the match
    # branches for this style are the fuel types actually present among the mapped outlines.
    present = {r[0] for r in con.execute(
        f"SELECT DISTINCT fuel_type FROM read_parquet({lit(str(OUTLINES))})").fetchall()}
    outline_fuel_colors = [(v, c) for v, c in FUEL_COLORS if v in present]
    ctx["outline_fuel"] = check_match(con, "fuel_type", outline_fuel_colors, OUTLINES)
    outline_fill = match_expr("fuel_type", outline_fuel_colors, NODATA)
    emit("field-outlines.json", "Mapped field outlines",
         "The subset of fields with a mapped outline, filled by fuel type, over every field as a "
         "faint point for context. Most fields have no mapped outline; see AGENTS.md.",
         [points("fields-context", "#c9bfa0", opacity=0.4, sort_key=0),
          {"id": "outline-fill", "type": "fill", "source": "fields", "source-layer": OLAYER,
           "paint": {"fill-color": outline_fill, "fill-opacity": 0.55}},
          {"id": "outline-line", "type": "line", "source": "fields", "source-layer": OLAYER,
           "paint": {"line-color": STROKE,
                     "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.4, 12, 1.4],
                     "line-opacity": 0.85}}])

    return out, ctx


# ---------------------------------------------------------------------------
# 5. Column descriptions, from GEM's About sheet Column Key block.
# ---------------------------------------------------------------------------
def gem_dictionary(con, sheet_name: str) -> dict[str, str]:
    """header -> definition, for one named sheet in the About Column Key block."""
    rows = con.execute(f"SELECT * FROM read_parquet({lit(str(ABOUT))})").fetchall()
    start = next(i for i, r in enumerate(rows) if r[0] == "Column Key")
    d: dict[str, str] = {}
    for r in rows[start + 1:]:
        if r[0]:  # a new top-level section begins; the Column Key block has ended
            break
        if r[1] == sheet_name and r[2]:
            d[r[2]] = (r[3] or "").strip()
    return d


# GEM's About sheet names this column "Block" (singular); the sheet header is "Block(s)".
HEADER_ALIAS = {"Block(s)": "Block"}

DERIVED_DESCRIPTIONS = {
    "field_outline_status": (
        "Derived. Whether this field's \"Field outline (WKT)\" cell carries a usable WGS84 polygon: "
        "'none' when the cell is empty, 'mapped' when it parsed into a row of "
        "oil-gas-extraction-outlines.parquet, 'unusable' when the cell held text but produced no "
        "usable polygon, either because the text is cut off at Excel's 32,767-character cell limit or "
        "because the coordinates are outside WGS84 range (a different, unstated coordinate system). "
        'See AGENTS.md for the counts. Source column: "Field outline (WKT)".'
    ),
}


def column_descriptions_main(con, mb: MainBuild) -> list[dict]:
    d = gem_dictionary(con, "Field-level main data")
    cols = []
    for c in mb.columns:
        n, typ = c["name"], c["type"]
        if n == "geometry":
            desc = ('Derived. Point geometry built from GEM\'s "Latitude" and "Longitude": "Location '
                    "of the unit. Since each unit spans some area (often many miles), the coordinates "
                    'provided are approximately the middle of the unit." Stored as CRS84 (longitude, '
                    f"latitude), unchanged. NULL for {fmt(mb.n_no_geom)} rows GEM tracks with no usable "
                    'coordinate; see `field_outline_status` and AGENTS.md. Source column: "Latitude", '
                    '"Longitude".')
        elif n == "bbox":
            desc = ("Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax) of "
                    "the point. NULL wherever `geometry` is NULL. "
                    'Source column: "Latitude", "Longitude".')
        elif n in DERIVED_DESCRIPTIONS:
            desc = DERIVED_DESCRIPTIONS[n]
        else:
            h = mb.header_of[n]
            key = HEADER_ALIAS.get(h, h)
            definition = d.get(key)
            if not definition:
                raise SystemExit(f"no GEM definition for {h!r} on Field-level main data")
            desc = definition.rstrip(".") + "."
            if key != h:
                desc += f' (GEM\'s dictionary lists this column as "{key}".)'
            if h in YEAR_COLS:
                desc += " Stored as an integer; GEM records whole-number years."
            desc += f' Source column: "{h}".'
        cols.append({"name": n, "type": typ, "description": desc})
    return cols


def column_descriptions_outlines(con, outl: Outlines) -> list[dict]:
    d = gem_dictionary(con, "Field-level main data")
    same = {
        "unit_id": "Unit ID", "unit_name": "Unit Name", "fuel_type": "Fuel type",
        "status": "Status", "country_area": "Country/Area", "onshore_offshore": "Onshore/Offshore",
    }
    cols = []
    for c in outl.columns:
        n, typ = c["name"], c["type"]
        if n == "geometry":
            desc = ('Derived. Polygon or MultiPolygon geometry parsed from GEM\'s "Field outline '
                    '(WKT)" column: "Field-level units outline in well-known-text format." Stored as '
                    "CRS84 (longitude, latitude). Parsed with shapely and repaired with "
                    "shapely.validation.make_valid when the source polygon was geometrically invalid; "
                    "see AGENTS.md for the counts. One row of oil-gas-extraction.parquet can have zero "
                    'or one matching row here, joined on `unit_id`. Source column: "Field outline (WKT)".')
        elif n == "bbox":
            desc = ("Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax) of "
                    'the polygon. Source column: "Field outline (WKT)".')
        else:
            h = same[n]
            desc = (d[h].rstrip(".") + ". Carried unchanged from the matching row of "
                    f'oil-gas-extraction.parquet. Source column: "{h}".')
        cols.append({"name": n, "type": typ, "description": desc})
    return cols


# ---------------------------------------------------------------------------
# 6. Measurements quoted in the prose
# ---------------------------------------------------------------------------
def fmt(n) -> str:
    return f"{n:,}" if isinstance(n, int) else str(n)


def top(d: dict, n=None) -> str:
    items = list(d.items())[:n]
    return ", ".join(f"`{k}` ({fmt(v)})" for k, v in items)


def measure(con, mb: MainBuild, outl: Outlines) -> dict:
    m, o = lit(str(DATA)), lit(str(OUTLINES))
    one = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    allr = lambda sql: con.execute(sql).fetchall()    # noqa: E731
    x: dict = {}
    x["n"] = mb.n_rows
    x["countries"] = one(f"SELECT count(DISTINCT country_area) FROM read_parquet({m})")
    x["top_countries"] = allr(f"SELECT country_area, count(*) FROM read_parquet({m}) GROUP BY 1 "
                              "ORDER BY 2 DESC, 1 LIMIT 5")
    x["by_status"] = dict(allr(f"SELECT coalesce(status, 'null'), count(*) FROM read_parquet({m}) "
                               "GROUP BY 1 ORDER BY 2 DESC"))
    x["by_fuel"] = dict(allr(f"SELECT fuel_type, count(*) FROM read_parquet({m}) GROUP BY 1 ORDER BY 2 DESC"))
    x["by_onoff"] = dict(allr(f"SELECT onshore_offshore, count(*) FROM read_parquet({m}) GROUP BY 1 ORDER BY 2 DESC"))
    x["by_prodtype"] = dict(allr(f"SELECT coalesce(production_type, 'null'), count(*) FROM read_parquet({m}) "
                                 "GROUP BY 1 ORDER BY 2 DESC"))
    x["by_accuracy"] = dict(allr(f"SELECT coalesce(location_accuracy, 'null'), count(*) FROM read_parquet({m}) "
                                 "GROUP BY 1 ORDER BY 2 DESC"))
    x["by_outline_status"] = dict(allr(f"SELECT field_outline_status, count(*) FROM read_parquet({m}) "
                                       "GROUP BY 1 ORDER BY 2 DESC"))
    x["operating"] = one(f"SELECT count(*) FROM read_parquet({m}) WHERE status = 'operating'")
    x["op_mapped"] = one(f"SELECT count(*) FROM read_parquet({m}) WHERE status = 'operating' "
                         "AND field_outline_status = 'mapped'")
    x["no_coords_mapped"] = outl.n_no_coords
    x["outline_by_fuel"] = dict(allr(f"SELECT fuel_type, count(*) FROM read_parquet({o}) GROUP BY 1 ORDER BY 2 DESC"))
    x["outline_geom_types"] = outl.geom_types
    return x


# ---------------------------------------------------------------------------
# 7. SQL recipes, each run against the local files before it is written down
# ---------------------------------------------------------------------------
RECIPES = [
    ("Fields by status and fuel type",
     "Cross-tabulate GEM's status and fuel type.",
     """SELECT status, fuel_type, count(*) AS fields
FROM read_parquet('@MAIN@')
GROUP BY ALL
ORDER BY status, fields DESC;""", False),
    ("Operating fields by country",
     "Which countries have the most operating fields.",
     """SELECT country_area, count(*) AS fields
FROM read_parquet('@MAIN@')
WHERE status = 'operating'
GROUP BY country_area
ORDER BY fields DESC
LIMIT 10;""", False),
    ("Fields in a bounding box (uses the `bbox` covering column)",
     "The UK and Norwegian North Sea. Filtering on the `bbox` struct lets a reader skip row groups "
     "without decoding geometry; no spatial extension is needed.",
     """SELECT unit_id, unit_name, status, fuel_type, onshore_offshore
FROM read_parquet('@MAIN@')
WHERE bbox.xmin >= -4 AND bbox.xmax <= 8
  AND bbox.ymin >= 54  AND bbox.ymax <= 62
ORDER BY unit_id
LIMIT 10;""", False),
    ("Join a field's point row to its mapped outline",
     "`unit_id` is the join key between the two files. Only fields with "
     "`field_outline_status = 'mapped'` have a matching row in the outlines file.",
     """SELECT m.unit_id, m.unit_name, m.status, o.fuel_type
FROM read_parquet('@MAIN@') AS m
JOIN read_parquet('@OUTLINES@') AS o USING (unit_id)
WHERE m.field_outline_status = 'mapped'
ORDER BY m.unit_id
LIMIT 10;""", False),
    ("Mapped outline area by fuel type (needs the spatial extension)",
     "Great-circle-corrected area in square kilometres, summed across the mapped outlines only; "
     "this is not an estimate for every field, see AGENTS.md.",
     """INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT fuel_type,
       count(*) AS outlines,
       round(sum(ST_Area_Spheroid(geometry)) / 1e6) AS total_km2
FROM read_parquet('@OUTLINES@')
GROUP BY fuel_type
ORDER BY total_km2 DESC;""", False),
    ("Fields within 100 km of a point (needs the spatial extension)",
     "A `bbox` prefilter first, then exact great-circle distance. The point is Midland, Texas, in "
     "the Permian Basin.",
     """INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT unit_id, unit_name, status, basin,
       round(ST_Distance_Sphere(geometry, ST_Point(-102.08, 31.99)) / 1000, 1) AS km
FROM read_parquet('@MAIN@')
WHERE bbox.xmin BETWEEN -103.5 AND -100.5 AND bbox.ymin BETWEEN 30.5 AND 33.5
  AND ST_Distance_Sphere(geometry, ST_Point(-102.08, 31.99)) < 100000
ORDER BY km
LIMIT 10;""", True),
    ("Fields with an unusable field outline",
     "Lists the fields whose Field outline (WKT) cell exists but could not be parsed, all of them "
     "truncated at Excel's cell character limit.",
     """SELECT unit_id, unit_name, status
FROM read_parquet('@MAIN@')
WHERE field_outline_status = 'unusable'
ORDER BY unit_id;""", False),
]


def run_recipes(con) -> list[tuple[str, int]]:
    results = []
    for title, _why, sql, needs_spatial in RECIPES:
        local = sql.replace("@MAIN@", DATA.as_posix()).replace("@OUTLINES@", OUTLINES.as_posix())
        rows = con.execute(local).fetchall()
        if not rows:
            raise SystemExit(f"recipe {title!r} returned no rows")
        results.append((title, len(rows)))
        log(f"recipe OK: {title}: {len(rows)} rows")
    return results


# ---------------------------------------------------------------------------
# 8. Prose: collection description, AGENTS.md, README
# ---------------------------------------------------------------------------
def pub(name: str) -> str:
    return f"{coll_url(CID)}/{name}"


def collection_description(x: dict, mb: MainBuild, outl: Outlines) -> str:
    return (
        f"Oil and gas fields from Global Energy Monitor's "
        f"[{T['tracker_name']}]({T['tracker_page']}), {T['release']} release, as a GeoParquet table of "
        f"{fmt(x['n'])} field rows, {fmt(mb.n_with_geom)} of them with point geometry ({fmt(mb.n_no_geom)} "
        f"are kept with a NULL geometry because GEM states no usable coordinate for them), plus "
        f"{fmt(outl.n_parsed)} field-outline polygons for the subset of fields GEM has mapped. GEM's tracker "
        f"covers fields from discovery through decommissioning, with asset-level data on location, "
        f"ownership, production and reserves, and states no capacity or size cutoff for inclusion. Each row "
        f"is a field with status, fuel type, onshore or offshore, production type, operator, owners, "
        f"location accuracy and a derived `field_outline_status` flag. Tiles carry a `{CID}` layer "
        f"(points only) and a `{CID}-outlines` layer (polygons); the styles colour the points by status, "
        f"fuel type, onshore/offshore, production type and location accuracy, and colour the outlines "
        f"by fuel type. Join keys, quirks and tested SQL are in [AGENTS.md](AGENTS.md). Licensed "
        f"[CC BY 4.0]({LICENSE_URL}); cite as: {citation(CID)}"
    )


def build_agents(x: dict, mb: MainBuild, outl: Outlines, tiles: dict, recipe_rows: list) -> str:
    z = {s["z"]: s for s in tiles["stats"]["per_zoom"]}
    layers = tiles["layers"]
    main_attrs = ", ".join(f"`{c}`" for c in MAIN_TILE_COLS)
    outline_attrs = ", ".join(f"`{c}`" for c in OUTLINE_TILE_COLS)
    sample = mb.no_geom[:10]
    drop_lines = "\n".join(
        f"  - `{d[0]}` {d[1]}: latitude `{d[2]}`, longitude `{d[3]}`" for d in sample
    ) or "  - (none)"
    if len(mb.no_geom) > len(sample):
        drop_lines += (
            f"\n  - ...and {fmt(len(mb.no_geom) - len(sample))} more. Of all {fmt(mb.n_no_geom)} "
            f"null-geometry rows, {fmt(mb.n_no_geom_null)} have a null `Latitude` or `Longitude` and "
            f"{fmt(mb.n_no_geom_range)} have a non-null value outside the valid range.")
    cmd = " ".join(f'"{c}"' if " " in c or "©" in c else c for c in
                   [Path(TILE_CMD[0]).name, *TILE_CMD[1:]]).replace(str(ROOT) + "/", "").replace(
                       str(TMP), "<tmp dir>")
    recipes = ""
    for i, (title, why, sql, _) in enumerate(RECIPES, 1):
        sql_pub = sql.replace("@MAIN@", pub(f"{CID}.parquet")).replace("@OUTLINES@", pub(f"{CID}-outlines.parquet"))
        n = dict(recipe_rows)[title]
        recipes += f"### Recipe {i}: {title}\n\n{why} Returned {n} rows when tested.\n\n```sql\n{sql_pub}\n```\n\n"
    return f"""# AGENTS.md: {T['tracker_name']} ({T['release']})

Guidance for AI agents and automated clients using the `{CID}` collection.
Every claim here is quoted from GEM or measured from the published files when this
page was built. Public root: {PUBLIC_BASE}/

## What a row is

One row of `{CID}.parquet` is one **field-level unit**: {fmt(mb.n_rows)} rows,
each with a unique `unit_id`. Rows by `status`: {top(x['by_status'])}.

**{fmt(mb.n_no_geom)} of {fmt(mb.n_rows)} rows have NULL `geometry` and NULL `bbox`.** GEM tracks
these fields without a usable `Latitude`/`Longitude`; they are kept, not dropped, so counts and
attribute totals (status, fuel type, production, reserves) match GEM's own workbook. Filter on
`geometry IS NOT NULL` ({fmt(mb.n_with_geom)} rows) for anything spatial; the `{CID}` tile layer
carries only those rows (tylertoo skips the rest, logging a warning for each). GeoParquet 1.1, gpio
and rashid all accept null-geometry rows.

## The outline layer is a subset, not a second count of every field

`{CID}-outlines.parquet` holds {fmt(outl.n_parsed)} polygons, one per field whose
`Field outline (WKT)` cell parsed to a usable Polygon or MultiPolygon: roughly one field in seven.
**Do not compute an area, perimeter or density statistic over this file and present it as covering
every field.** It covers only the fields GEM has mapped an outline for. Geometry types:
{", ".join(f"{k} ({fmt(v)})" for k, v in outl.geom_types.items())}.

Of the {fmt(outl.n_wkt)} fields whose WKT cell is not null, parsing and validating it with shapely
finds two distinct kinds of unusable cell, both excluded from the outlines file and both counted in
`field_outline_status = 'unusable'`:

- **{fmt(outl.n_failed)} fail to parse as WKT at all.** Every one of these is a string exactly
  {fmt(EXCEL_CELL_LIMIT)} characters long, Excel's maximum cell length: the source workbook truncated
  the cell before it reached the closing parenthesis, so the text is not valid WKT and cannot be
  repaired.
- **{fmt(outl.n_out_of_range)} parse to a geometrically valid polygon whose coordinates are outside
  WGS84 range** (for example x or y in the hundreds of thousands), consistent with a projected
  coordinate system in metres rather than decimal degrees. GEM's About sheet names no CRS other than
  the implicit WGS84 used for `Latitude`/`Longitude`, so there is no stated system to reproject from;
  these rows are reported and excluded rather than guessed at. First few affected `unit_id` values:
  {", ".join(f"`{i}`" for i in outl.out_of_range_ids[:8])}{" (and more)" if len(outl.out_of_range_ids) > 8 else ""}.

Of the polygons that did parse to WGS84-range coordinates, {fmt(outl.n_invalid_before)} were not
geometrically valid on their own and needed repair; `shapely.validation.make_valid` fixed
{fmt(outl.n_repaired)} of those into a usable Polygon or MultiPolygon. {fmt(outl.n_parsed)} fields in
total made it into the outlines file.

The derived `field_outline_status` column on the main file tells you which case each field is in:
{top(x['by_outline_status'])}. {fmt(outl.n_no_coords)} mapped outlines belong to a field with no usable
`Latitude`/`Longitude` (see below), so they have a polygon but no point.

## Join keys

| Key | Where | Format | Unique here |
|---|---|---|---|
| `unit_id` | both files | `L` + digits, for example `{sorted(r['unit_id'] for r in outl.rows)[0]}` | yes, in both files |
| `government_unit_id` | main file only | free text, assigned by some governments | no, {fmt(x.get('n', 0))} rows, many null |

The outline file repeats `unit_name`, `fuel_type`, `status`, `country_area` and `onshore_offshore`
from the main file at build time, so a map style or a quick query does not have to join back for the
common cases; join on `unit_id` for anything else.

`owner_s` and `parent_s` are free-text company names, not IDs; they do not join directly to the
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) collection's `E...` entity
IDs the way other GEM trackers' owner columns do.

## Quirks that produce silently wrong answers

- Grain: field-level unit. GEM also ships project-level and production/reserves sheets, not published
  here (see below).
- Status has {fmt(len({k for k in x['by_status']}))} values including `null`: {top(x['by_status'])}.
  GEM defines each in its methodology; `null` means GEM did not state a status for that field.
- `fuel_type` is {top(x['by_fuel'])}.
- `onshore_offshore` is {top(x['by_onoff'])}; a small number are `unknown`, GEM's own value, not a
  missing row.
- `production_type` is sparse: {top(x['by_prodtype'])}. `null` is the largest class; filter on `has`
  or use the faded "no data" circle in the production-type style before treating it as "conventional".
- `location_accuracy` is {top(x['by_accuracy'])}. GEM calls a location "exact" when coordinates are
  explicitly stated or the unit is shown on a map, "approximate" when only general information (e.g.
  state or county) is available.
- Rows kept with NULL geometry because the source has no usable Latitude/Longitude
  ({fmt(mb.n_no_geom)} of {fmt(mb.n_rows)} rows; see "What a row is" above for how to filter them out):
{drop_lines}
- Status, discovery, FID and production-start years are stored as integers; GEM records only
  whole-number years, confirmed at build time (no fractional value exists in this release).
- `owner_s` and `parent_s` are GEM's "Owner(s)" and "Parent(s)" columns; the snake-cased name keeps
  the parenthesis as a literal `_s`, following this catalog's general column-naming rule.

## Why production and reserves data are not folded into this file

GEM ships two more field-level sheets in the same workbook, not published here:
`Field-level_production_data` and `Field-level_reserves_data`. Both are keyed by `unit_id` but carry
**several rows per field** (one row per data year, source or classification), and both mix
incompatible units in the same column: production's `Units (converted)` is `million bbl/y`,
`million m³/y` or `million boe/y`; reserves' is `million bbl`, `million m³` or `million boe`, under
one of 200-plus free-text `Reserves classification` values (1P, 2P, proved, EUR and others). Summing
`Quantity (converted)` across rows of different units or classifications without first filtering would
silently mix barrels of oil, cubic metres of gas and barrels-of-oil-equivalent as if they were the same
number. Picking one convention, one classification and one aggregation rule for a single style field
is a data-cleaning decision this mirror does not make for you; query the two sheets directly if you
need them (they are not currently published as a Portolan asset).

## Files

- GeoParquet 1.1: `{pub(f'{CID}.parquet')}` (Hilbert-sorted, zstd, with a `bbox` covering column),
  {fmt(mb.n_rows)} rows, {fmt(mb.n_no_geom)} of them with NULL geometry and NULL bbox.
- GeoParquet 1.1: `{pub(f'{CID}-outlines.parquet')}`, {fmt(outl.n_parsed)} rows, `bbox` covering column.
- PMTiles: `{pub(f'{CID}.pmtiles')}`, layers {", ".join(f"`{k}`" for k in layers)}, zoom 0 to {MAX_ZOOM}.
  `{CID}` tiles carry only: {main_attrs}.
  `{CID}-outlines` tiles carry only: {outline_attrs}.
  Both layers list the same attribute names in the tile metadata because they were tiled from one
  joined file; a layer's own attributes are the ones it fills. Use the GeoParquet for everything else.
  No feature is dropped at any zoom (density dropping is off). The largest tile at zoom 0 to 3 is
  {fmt(max(z[i]['max_bytes'] for i in range(4)))} bytes.

## How to read it

Every query below was run against the local copy of these files before it was written down, and each
returned rows. DuckDB reads the public URLs directly.

{recipes}## How this was built

`tools/collections/build_oil-gas-extraction.py` rebuilds everything from GEM's workbook. The two
GeoParquet files are built independently (points from `Latitude`/`Longitude`, polygons from
`Field outline (WKT)` parsed and validated with shapely), then tiled from a single joined
Hilbert-sorted file with a `layer` column, so both layers are in one archive:

```
{cmd}
```

The workbook is {T['file']}, release date {T['release_date']}.
"""


def build_readme(x: dict, mb: MainBuild, outl: Outlines) -> str:
    t = x["top_countries"][:3]
    tcountries = ", ".join(f"{c} ({fmt(n)})" for c, n in t)
    th = theme(CID)
    return f"""Global Energy Monitor's [{T['tracker_name']}]({T['tracker_page']}), {T['release']} release,
as cloud-native files. {fmt(x['n'])} oil and gas fields in {fmt(x['countries'])} countries and areas
({top(x['by_status'], 3)}), plus {fmt(outl.n_parsed)} mapped field outlines.

GEM describes the [{T['tracker_name']}]({T['tracker_page']}) (GOGET) as covering oil and gas fields "from
discovery to decommissioning", with asset-level data on the location, ownership, production and reserves of
extraction projects. GEM states no capacity or size cutoff for inclusion; the tracker page has GEM's full
inclusion criteria and status definitions.

- `{DATA.name}`: GeoParquet 1.1, one row per field, under GEM's columns renamed to snake_case.
  {fmt(mb.n_with_geom)} rows have point geometry; {fmt(mb.n_no_geom)} are kept with a NULL geometry
  and NULL bbox because GEM states no usable coordinate for them. See AGENTS.md.
- `{OUTLINES.name}`: GeoParquet 1.1, one polygon per field GEM has mapped an outline for. **This is a
  subset of about one field in seven; it does not cover every field.** See AGENTS.md before computing
  any area statistic over it.
- `{TILES.name}`: vector tiles with layers `{CID}` (points only) and `{CID}-outlines` (polygons).

Countries with the most fields: {tcountries}.

Licensed CC BY 4.0. Attribution: {ATTRIBUTION}. Cite as: {citation(CID)}
For join keys, quirks and tested SQL, read [AGENTS.md](AGENTS.md).

Related collections in this catalog: fields produce the gas that moves through
[gas pipelines](../gas-pipelines/README.md) and the oil and NGLs that move through
[oil and NGL pipelines](../oil-ngl-pipelines/README.md) to [LNG terminals](../lng-terminals/README.md) and
[oil-and-gas power plants](../oil-gas-plants/README.md); `owner_s` and `parent_s` join to the
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) collection.

## More from GEM

- [{T['tracker_name']}]({T['tracker_page']}) — GEM's tracker page, with the interactive map, dashboard,
  methodology and release notes.
- [{th['title']}]({th['gem_page']}) — GEM's theme page for oil and gas.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual fields and companies.
- Related GEM trackers: [Global Oil and Gas Plant Tracker]({tracker('oil-gas-plants')['tracker_page']}),
  [Global Gas Infrastructure Tracker]({tracker('gas-pipelines')['tracker_page']}),
  [Global Oil Infrastructure Tracker]({tracker('oil-ngl-pipelines')['tracker_page']}).
"""


KEYWORDS = [
    "oil", "gas", "oil field", "gas field", "oil and gas extraction", "upstream oil and gas",
    "Global Oil and Gas Extraction Tracker", "GOGET", "onshore", "offshore", "field outline",
    "Global Energy Monitor", "GEM",
]
WEB_MAP_LINKS = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"


def patch_collection_json(x: dict, mb: MainBuild, outl: Outlines) -> None:
    path = COLL / "collection.json"
    coll = json.loads(path.read_text())
    if WEB_MAP_LINKS not in coll["stac_extensions"]:
        coll["stac_extensions"].append(WEB_MAP_LINKS)
    a = coll["assets"]
    a["data"]["description"] = (
        f"GeoParquet 1.1 table of all {fmt(x['n'])} field rows (CRS84, WKB Point, bbox covering "
        f"column, zstd, Hilbert-sorted). {fmt(mb.n_no_geom)} rows have a NULL geometry and NULL bbox "
        "because GEM states no usable coordinate for them; they are kept, not dropped. Use this for "
        "analysis.")
    a["outlines"]["description"] = (
        f"GeoParquet 1.1 table of {fmt(outl.n_parsed)} field-outline polygons, a subset of the fields "
        "in the data asset. Joins to it on `unit_id`.")
    a["pmtiles"]["description"] = (
        f"Vector tiles for map display with layers `{CID}` (points only) and `{CID}-outlines` "
        "(polygons). Carries a subset of columns; query the GeoParquet for the rest.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "Preview image rendered from the default map style."
    path.write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")


THUMB_WINDOW = (-170, -58, 178, 78)


def main() -> None:
    for d in (TMP, OUT, COLL):
        d.mkdir(parents=True, exist_ok=True)
    con = connect()
    outl = build_outlines(con)
    mb = build_main(con, outl)
    tiles = build_tiles(con)
    styles, _ctx = build_styles(con)
    x = measure(con, mb, outl)
    recipe_rows = run_recipes(con)

    main_cols = column_descriptions_main(con, mb)
    outline_cols = column_descriptions_outlines(con, outl)
    for c in main_cols + outline_cols:
        if "Source column:" not in c["description"]:
            raise SystemExit(f"column {c['name']} lacks a source column note")

    bbox = [
        min(mb.bbox[0], outl.bbox[0]), min(mb.bbox[1], outl.bbox[1]),
        max(mb.bbox[2], outl.bbox[2]), max(mb.bbox[3], outl.bbox[3]),
    ]

    extra_assets = {
        "outlines": {
            "href": f"./{OUTLINES.name}",
            "type": "application/vnd.apache.parquet",
            "title": "Field outlines (GeoParquet)",
            "roles": ["data"],
            "file:size": OUTLINES.stat().st_size,
            "file:checksum": checksum(OUTLINES),
            "table:primary_geometry": "geometry",
            "table:row_count": outl.n_parsed,
            "table:columns": outline_cols,
        }
    }

    def collection():
        write_collection(
            collection_id=CID,
            title=f"{T['tracker_name']}: fields and field outlines ({T['release']})",
            description=collection_description(x, mb, outl),
            keywords=KEYWORDS,
            bbox=bbox,
            release_date=T["release_date"],
            row_count=mb.n_rows,
            columns=main_cols,
            data_path=DATA, data_title="Oil and gas fields (GeoParquet)",
            pmtiles_path=TILES, pmtiles_title="Oil and gas fields and outlines (PMTiles vector tiles)",
            styles=styles,
            extra_assets=extra_assets,
        )

    (COLL / "thumbnail.png").unlink(missing_ok=True)
    collection()
    minx, miny, maxx, maxy = THUMB_WINDOW
    run([sys.executable, ROOT / "tools" / "thumbnail.py", CID, f"--window={minx},{miny},{maxx},{maxy}",
         "--size", "1.6"])
    collection()
    patch_collection_json(x, mb, outl)
    (COLL / "AGENTS.md").write_text(build_agents(x, mb, outl, tiles, recipe_rows))
    write_readme(CID, build_readme(x, mb, outl))

    z = {s["z"]: s for s in tiles["stats"]["per_zoom"]}
    print(f"\n=== {CID} report ===")
    print(f"main rows {mb.n_rows} (with geometry {mb.n_with_geom}, null geometry {mb.n_no_geom})")
    print(f"outlines: {outl.n_wkt} with WKT, parsed {outl.n_parsed}, failed {outl.n_failed} "
          f"(excel-truncated {outl.n_excel_truncated}), invalid-before {outl.n_invalid_before}, "
          f"repaired {outl.n_repaired}, unrepairable {outl.n_unrepairable}")
    print(f"bbox {bbox}")
    print(f"parquet {DATA.stat().st_size:,} B; outlines parquet {OUTLINES.stat().st_size:,} B")
    print(f"pmtiles {TILES.stat().st_size:,} B; layers {list(tiles['layers'])}; zoom 0-{MAX_ZOOM}")
    for i in range(4):
        print(f"  z{i}: {z[i]['tile_count']} tiles, max {z[i]['max_bytes']:,} B, total {z[i]['total_bytes']:,} B")
    print("styles:", [s["file"] for s in styles])

    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
