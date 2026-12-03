#!/usr/bin/env python3
"""Build the `coal-mines` collection from the Global Coal Mine Tracker.

    python3 tools/collections/build_coal_mines.py

Regenerates, from staging/raw/ and sources/ with no manual steps:

    staging/publish/coal-mines/coal-mines.parquet            (mines, closed and non-closed)
    staging/publish/coal-mines/coal-mine-boundaries.parquet  (boundaries and methane sources)
    staging/publish/coal-mines/coal-mines.pmtiles            (two layers)
    catalog/coal-mines/{collection.json,README.md,AGENTS.md,thumbnail.png,styles/*.json}

Every number quoted in prose is computed here at build time. Nothing in the
published values is recoded: types are cast, headers are renamed to snake_case,
and rows without a usable coordinate are dropped and reported.
"""
from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from gemcommon import coll_path  # noqa: E402
from gemcommon import catalog_dir, coll_url, publish_dir  # noqa: E402
from gemcommon import (  # noqa: E402
    ownership_dir, LICENSE_URL, PUBLIC_BASE, RAW, SOURCES, checksum, browser_url, citation,
    pmtiles_layers, snake, tracker, write_collection, write_readme,
)

CID = "coal-mines"
BIN = Path(sys.executable).parent
T = tracker(CID)
OUT = publish_dir(CID)
TMP = ROOT / "staging" / "tmp" / CID
COLL = catalog_dir(CID)
DATA = OUT / "coal-mines.parquet"
BDATA = OUT / "coal-mine-boundaries.parquet"
TILES = OUT / "coal-mines.pmtiles"
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"
BOUNDARY_ZIP = SOURCES / T["extra_files"]["boundaries"]


def safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")


RAWDIR = RAW / safe(Path(T["file"]).stem)
NONCLOSED = RAWDIR / "Non-closed_mines.parquet"
CLOSED = RAWDIR / "Closed_mines.parquet"
README_SHEET = RAWDIR / "README.parquet"


def q(c: str) -> str:
    return '"' + c.replace('"', '""') + '"'


def lit(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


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


# ---------------------------------------------------------------------------
# 1. Main table
# ---------------------------------------------------------------------------
# Headers whose cells mix numbers and text in at least one sheet. They are cast
# with try_cast; text that is not numeric stays in a companion `<col>_text`.
CAST_NUMERIC = [
    "MSHA ID", "Year of Production", "Mine Size (Km2)", "Workforce Size",
    "Reported Year of Percentage Split", "Year of Total Reserves Recorded",
    "Opening Year", "Closing Year", "Reported Year of Mine Life",
    "Gas-level Rating Appraisal Year", "Year of Reported Coal Mine Methane Emissions",
]
FORCE_DOUBLE = {"Mine Size (Km2)"}
LAT, LON = "Latitude", "Longitude"


def norm_header(h: str) -> str:
    return re.sub(r"\s*\n\s*", " ", h)


def sheet_columns(con, path: Path) -> dict[str, tuple[str, str]]:
    """normalised header -> (original header, duckdb type)"""
    rows = con.execute(f"DESCRIBE SELECT * FROM read_parquet({lit(str(path))})").fetchall()
    return {norm_header(r[0]): (r[0], r[1]) for r in rows}


class MainBuild:
    """Holds what the later stages need to describe the table."""

    def __init__(self):
        self.columns: list[dict] = []     # published columns in order
        self.dropped: list[tuple] = []
        self.n_rows = 0
        self.n_by_sheet: dict[str, int] = {}
        self.bbox: list[float] = []
        self.header_of: dict[str, str] = {}      # snake name -> GEM header
        self.companion_of: dict[str, str] = {}   # companion snake -> parent snake
        self.nc_only: set[str] = set()
        self.c_only: set[str] = set()
        self.int_cols: set[str] = set()


def build_main(con) -> MainBuild:
    mb = MainBuild()
    nc = sheet_columns(con, NONCLOSED)
    cl = sheet_columns(con, CLOSED)
    headers = list(nc) + [h for h in cl if h not in nc]
    mb.nc_only = {h for h in nc if h not in cl}
    mb.c_only = {h for h in cl if h not in nc}

    def src(sheet: dict, h: str, path: Path):
        orig, typ = sheet[h]
        return q(orig), typ

    # Decide integer vs double for each cast column from the data itself.
    kind: dict[str, str] = {}
    for h in CAST_NUMERIC:
        probes = []
        for sh, path in ((nc, NONCLOSED), (cl, CLOSED)):
            if h in sh:
                probes.append(
                    f"SELECT try_cast({q(sh[h][0])} AS DOUBLE) AS v FROM read_parquet({lit(str(path))})"
                )
        non_int = con.execute(
            f"SELECT count(*) FROM ({' UNION ALL '.join(probes)}) WHERE v IS NOT NULL AND v <> round(v)"
        ).fetchone()[0]
        kind[h] = "DOUBLE" if (h in FORCE_DOUBLE or non_int) else "INTEGER"

    out_names = {}
    for h in headers:
        s = snake(h)
        if s in out_names.values() or s in ("sheet", "mine_status", "geometry", "bbox"):
            raise SystemExit(f"snake() collision on {h!r}")
        out_names[h] = s
    mb.header_of = {out_names[h]: h for h in headers}

    def select_for(sheet: dict, label: str, path: Path) -> str:
        parts = []
        for h in headers:
            name = out_names[h]
            if h in CAST_NUMERIC:
                if h in sheet:
                    col, typ = src(sheet, h, path)
                    parts.append(f"try_cast(try_cast({col} AS VARCHAR) AS DOUBLE)::{kind[h]} AS {q(name)}"
                                 if kind[h] == "INTEGER" else
                                 f"try_cast(try_cast({col} AS VARCHAR) AS DOUBLE) AS {q(name)}")
                    parts.append(
                        f"CASE WHEN {col} IS NOT NULL AND try_cast(try_cast({col} AS VARCHAR) AS DOUBLE) IS NULL "
                        f"THEN CAST({col} AS VARCHAR) END AS {q(name + '_text')}"
                    )
                else:
                    parts.append(f"CAST(NULL AS {kind[h]}) AS {q(name)}")
                    parts.append(f"CAST(NULL AS VARCHAR) AS {q(name + '_text')}")
            elif h in (LAT, LON):
                col, _ = src(sheet, h, path)
                parts.append(f"{col} AS {q('_raw_' + name)}")
                parts.append(f"try_cast(try_cast({col} AS VARCHAR) AS DOUBLE) AS {q('_' + name)}")
            elif h in sheet:
                parts.append(f"{src(sheet, h, path)[0]} AS {q(name)}")
            else:
                other = nc if h in nc else cl
                parts.append(f"CAST(NULL AS {other[h][1]}) AS {q(name)}")
        # type agreement for pass-through columns
        for h in headers:
            if h in nc and h in cl and h not in CAST_NUMERIC and h not in (LAT, LON) and nc[h][1] != cl[h][1]:
                raise SystemExit(f"type mismatch for pass-through column {h!r}: {nc[h][1]} vs {cl[h][1]}")
        parts.append(f"{lit(label)} AS _sheet")
        if label == "Closed mines":
            parts.append("'Closed' AS _status")
        else:
            parts.append(f"{q(sheet['Status'][0])} AS _status")
        return f"SELECT {', '.join(parts)} FROM read_parquet({lit(str(path))})"

    con.execute(
        "CREATE TEMP TABLE allrows AS "
        + select_for(nc, "Non-closed mines", NONCLOSED)
        + " UNION ALL BY NAME "
        + select_for(cl, "Closed mines", CLOSED)
    )
    total = con.execute("SELECT count(*) FROM allrows").fetchone()[0]
    idc = q(out_names["GEM Mine ID"])
    namec = q(out_names["Mine Name"])
    mb.dropped = con.execute(
        f"SELECT {idc}, {namec}, _sheet, CAST(_raw_latitude AS VARCHAR), CAST(_raw_longitude AS VARCHAR) "
        "FROM allrows WHERE _latitude IS NULL OR _longitude IS NULL OR abs(_latitude) > 90 OR abs(_longitude) > 180 "
        "ORDER BY 3, 1"
    ).fetchall()
    print(f"main: {total} source rows, {len(mb.dropped)} dropped for missing/invalid coordinates")
    for d in mb.dropped:
        print("  dropped:", d)

    # Published column order: GEM order, companions right after their column,
    # then the derived columns, then geometry.
    pub = []
    for h in headers:
        if h in (LAT, LON):
            continue
        pub.append(out_names[h])
        if h in CAST_NUMERIC:
            c = out_names[h] + "_text"
            n = con.execute(f"SELECT count({q(c)}) FROM allrows").fetchone()[0]
            if n:
                pub.append(c)
                mb.companion_of[c] = out_names[h]
    pub += ["sheet", "mine_status"]
    sel = []
    for c in pub:
        if c == "sheet":
            sel.append("_sheet AS sheet")
        elif c == "mine_status":
            sel.append("_status AS mine_status")
        else:
            sel.append(q(c))
    mb.int_cols = {out_names[h] for h in CAST_NUMERIC if kind[h] == "INTEGER"}
    raw_unsorted = TMP / "main_unsorted.parquet"
    con.execute(
        f"COPY (SELECT {', '.join(sel)}, ST_Point(_longitude, _latitude) AS geometry FROM allrows "
        "WHERE _latitude IS NOT NULL AND _longitude IS NOT NULL AND abs(_latitude) <= 90 AND abs(_longitude) <= 180) "
        f"TO {lit(str(raw_unsorted))} (FORMAT parquet, COMPRESSION zstd)"
    )
    OUT.mkdir(parents=True, exist_ok=True)
    run([BIN / "gpio", "sort", "hilbert", "--add-bbox", "--geoparquet-version", "1.1", "--overwrite",
         raw_unsorted, DATA])
    verify_geoparquet(DATA)
    mb.n_rows = con.execute(f"SELECT count(*) FROM read_parquet({lit(str(DATA))})").fetchone()[0]
    assert mb.n_rows == total - len(mb.dropped)
    mb.n_by_sheet = dict(con.execute(
        f"SELECT sheet, count(*) FROM read_parquet({lit(str(DATA))}) GROUP BY 1").fetchall())
    mb.bbox = list(con.execute(
        f"SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) FROM read_parquet({lit(str(DATA))})"
    ).fetchone())
    mb.columns = describe_parquet(con, DATA)
    return mb


def verify_geoparquet(path: Path) -> None:
    r = run([BIN / "gpio", "check", "all", path])
    print(r.stdout.strip()[-600:])
    r = run([BIN / "gpio", "check", "spec", path])
    print(r.stdout.strip()[-300:])
    r = run([BIN / "gpio", "inspect", path])
    for needle in ("GeoParquet Version: 1.1", "CRS84", "ZSTD"):
        if needle not in r.stdout:
            raise SystemExit(f"gpio inspect of {path.name} lacks {needle!r}:\n{r.stdout}")


def describe_parquet(con, path: Path) -> list[dict]:
    rows = con.execute(f"DESCRIBE SELECT * FROM read_parquet({lit(str(path))})").fetchall()
    kinds = {"VARCHAR": "string", "DOUBLE": "float64", "INTEGER": "int32", "BIGINT": "int64",
             "DATE": "date", "TIMESTAMP": "timestamp"}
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
# 2. Boundaries and methane sources (second source: the boundaries zip)
# ---------------------------------------------------------------------------
class BoundBuild:
    def __init__(self):
        self.columns: list[dict] = []
        self.n_rows = 0
        self.header_of: dict[str, str] = {}
        self.n_mines = 0
        self.by_category: dict[str, int] = {}
        self.by_geom: dict[str, int] = {}
        self.by_precision: dict[str, int] = {}
        self.license_line = ""
        self.n_xlsx = 0
        self.n_xlsx_licensed = 0
        self.version = ""
        self.ids: set[str] = set()
        self.in_main_flag: set[str] = set()
        self.unflagged: list[str] = []
        self.flag_missing: list[str] = []
        self.closed_ids: list[str] = []
        self.date_cast = True
        self.researched_cast = True
        self.bbox: list[float] = []


LICENSE_RE = re.compile(r"Distributed under a Creative Commons Attribution 4\.0 International License")


def build_boundaries(con, mb: MainBuild) -> BoundBuild:
    import openpyxl
    import pandas as pd
    from shapely.geometry import shape

    bb = BoundBuild()
    if not BOUNDARY_ZIP.exists():
        raise SystemExit(f"missing {BOUNDARY_ZIP}")
    z = zipfile.ZipFile(BOUNDARY_ZIP)
    names = z.namelist()
    combined = [n for n in names if n.endswith(".geojson") and not re.search(r", M\d+\.geojson$", n)]
    per_mine = [n for n in names if re.search(r", M\d+\.geojson$", n)]
    xlsx = [n for n in names if re.search(r", M\d+\.xlsx$", n)]
    assert len(combined) == 1, combined
    doc = json.loads(z.read(combined[0]))
    crs = doc.get("crs", {}).get("properties", {}).get("name", "")
    if "CRS84" not in crs:
        raise SystemExit(f"unexpected boundaries CRS {crs!r}")

    # The combined file must carry the same features as the per-mine files.
    per_ids = set()
    for n in per_mine:
        per_ids |= {f["properties"]["id"] for f in json.loads(z.read(n))["features"]}
    comb_ids = {f["properties"]["id"] for f in doc["features"]}
    if per_ids != comb_ids or len(comb_ids) != len(doc["features"]):
        raise SystemExit("combined GeoJSON and per-mine GeoJSON files disagree")

    # License: stated on the About sheet of every per-mine workbook.
    for n in xlsx:
        wb = openpyxl.load_workbook(io.BytesIO(z.read(n)), read_only=True)
        found = None
        for row in wb["About"].iter_rows(values_only=True):
            for c in row:
                if isinstance(c, str) and LICENSE_RE.search(c):
                    found = c.strip()
        wb.close()
        bb.n_xlsx += 1
        if found:
            bb.n_xlsx_licensed += 1
            bb.license_line = found
    if bb.n_xlsx_licensed != bb.n_xlsx:
        raise SystemExit(
            f"only {bb.n_xlsx_licensed} of {bb.n_xlsx} boundary workbooks state CC BY 4.0; "
            "do not publish the boundaries until the licence is clarified")
    print(f"boundaries: licence line on {bb.n_xlsx_licensed}/{bb.n_xlsx} workbooks: {bb.license_line}")

    props = [f["properties"] for f in doc["features"]]
    keys = list(props[0])
    for p in props:
        if list(p) != keys:
            raise SystemExit("boundary features have differing property keys")
    rows = []
    for f, p in zip(doc["features"], props):
        row = {k: (None if v == "" else v) for k, v in p.items()}
        row["_wkb"] = shape(f["geometry"]).wkb
        rows.append(row)
    df = pd.DataFrame(rows)
    names_out = {k: snake(k) for k in keys}
    if len(set(names_out.values())) != len(keys):
        raise SystemExit("snake() collision in boundary columns")
    bb.header_of = {v: k for k, v in names_out.items()}
    con.register("bnd_df", df)
    sel = []
    for k in keys:
        n = q(names_out[k])
        if k == "data source date":
            ok = con.execute(
                f"SELECT count(*) FROM bnd_df WHERE {q(k)} IS NOT NULL AND try_cast({q(k)} AS DATE) IS NULL"
            ).fetchone()[0]
            bb.date_cast = ok == 0
            sel.append(f"try_cast({q(k)} AS DATE) AS {n}" if bb.date_cast else f"{q(k)} AS {n}")
        elif k == "Last researched":
            ok = con.execute(
                f"SELECT count(*) FROM bnd_df WHERE {q(k)} IS NOT NULL AND try_strptime({q(k)}, '%b %d, %Y') IS NULL"
            ).fetchone()[0]
            bb.researched_cast = ok == 0
            sel.append(f"CAST(try_strptime({q(k)}, '%b %d, %Y') AS DATE) AS {n}" if bb.researched_cast
                       else f"{q(k)} AS {n}")
        else:
            sel.append(f"{q(k)} AS {n}")
    unsorted = TMP / "boundaries_unsorted.parquet"
    con.execute(
        f"COPY (SELECT {', '.join(sel)}, ST_GeomFromWKB(_wkb) AS geometry FROM bnd_df) "
        f"TO {lit(str(unsorted))} (FORMAT parquet, COMPRESSION zstd)"
    )
    run([BIN / "gpio", "sort", "hilbert", "--add-bbox", "--geoparquet-version", "1.1", "--overwrite",
         unsorted, BDATA])
    verify_geoparquet(BDATA)

    b = lit(str(BDATA))
    bb.n_rows = con.execute(f"SELECT count(*) FROM read_parquet({b})").fetchone()[0]
    assert bb.n_rows == len(props)
    bb.ids = {r[0] for r in con.execute(f"SELECT DISTINCT gem_mine_id FROM read_parquet({b})").fetchall()}
    bb.n_mines = len(bb.ids)
    bb.by_category = dict(con.execute(
        f"SELECT mine_feature_category, count(*) FROM read_parquet({b}) GROUP BY 1 ORDER BY 2 DESC").fetchall())
    bb.by_precision = dict(con.execute(
        f"SELECT coordinates_precision, count(*) FROM read_parquet({b}) GROUP BY 1 ORDER BY 2 DESC").fetchall())
    bb.by_geom = dict(con.execute(
        f"SELECT ST_GeometryType(geometry)::VARCHAR, count(*) FROM read_parquet({b}) GROUP BY 1 ORDER BY 2 DESC"
    ).fetchall())
    bb.version = con.execute(f"SELECT any_value(build_version) FROM read_parquet({b})").fetchone()[0]
    bb.bbox = list(con.execute(
        f"SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) FROM read_parquet({b})").fetchone())
    bb.columns = describe_parquet(con, BDATA)

    # Cross-check against the main sheet's flag column.
    m = lit(str(DATA))
    flag = "has_mine_boundary_and_methane_emissions_sources_data"
    bb.in_main_flag = {r[0] for r in con.execute(
        f"SELECT DISTINCT gem_mine_id FROM read_parquet({m}) WHERE {flag} = 'Y'").fetchall()}
    all_main = {r[0] for r in con.execute(f"SELECT DISTINCT gem_mine_id FROM read_parquet({m})").fetchall()}
    bb.unflagged = sorted(bb.ids - bb.in_main_flag)
    bb.flag_missing = sorted(bb.in_main_flag - bb.ids)
    bb.closed_ids = sorted(r[0] for r in con.execute(
        f"SELECT DISTINCT gem_mine_id FROM read_parquet({m}) WHERE sheet = 'Closed mines'").fetchall()
        if r[0] in bb.ids)
    bb.not_in_main = sorted(bb.ids - all_main)
    print(f"boundaries: {bb.n_rows} features, {bb.n_mines} mines; {len(bb.unflagged)} mines not flagged Y in main; "
          f"{len(bb.flag_missing)} flagged mines absent from zip; {len(bb.closed_ids)} in closed sheet")
    return bb


# ---------------------------------------------------------------------------
# 3. PMTiles: one archive, two layers (tylertoo --layer-column on a joined file)
# ---------------------------------------------------------------------------
MINE_TILE_COLS = [
    "gem_mine_id", "mine_name", "country_area", "mine_status", "sheet", "owners", "parent_company",
    "capacity_mtpa", "production_mtpa", "mine_type", "mining_method", "coal_type", "coal_grade",
    "opening_year", "closing_year", "location_accuracy",
    "gem_coal_mine_methane_emissions_estimate_mcm_yr", "gem_wiki_page_eng",
]
BOUND_TILE_COLS = [
    "id", "gem_mine_id", "mine_name", "mine_feature_category", "mine_feature_subcategory",
    "coordinates_precision", "description", "coal_grade",
]
MAX_ZOOM = 12
TILE_CMD: list = []


def build_tiles(con) -> dict:
    cols = list(dict.fromkeys(MINE_TILE_COLS + BOUND_TILE_COLS))
    m, b = lit(str(DATA)), lit(str(BDATA))
    mcols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet({m})").fetchall()}
    bcols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet({b})").fetchall()}
    types = {}
    for c in cols:
        for part, have in ((m, mcols), (b, bcols)):
            if c in have:
                t = con.execute(f"SELECT typeof({q(c)}) FROM read_parquet({part}) LIMIT 1").fetchone()[0]
                if types.setdefault(c, t) != t:
                    raise SystemExit(f"tile column {c} has different types in the two tables")

    def part(path, have, layer):
        sel = [f"{q(c)}" if c in have else f"CAST(NULL AS {types[c]}) AS {q(c)}" for c in cols]
        return (f"SELECT {lit(layer)} AS layer, {', '.join(sel)}, geometry FROM read_parquet({path})")

    joined = TMP / "tiles_input_unsorted.parquet"
    con.execute(
        f"COPY ({part(m, mcols, 'coal-mines')} UNION ALL {part(b, bcols, 'coal-mine-boundaries')}) "
        f"TO {lit(str(joined))} (FORMAT parquet, COMPRESSION zstd)"
    )
    inp = TMP / "tiles_input.parquet"
    run([BIN / "gpio", "sort", "hilbert", "--add-bbox", "--geoparquet-version", "1.1", "--overwrite", joined, inp])
    TILES.unlink(missing_ok=True)
    cmd = [BIN / "tylertoo", "tiles", inp, TILES, "--layer-column", "layer", "--max-zoom", MAX_ZOOM,
           "--min-zoom", 0, "--attribution", ATTRIBUTION, "--name", "Global Coal Mine Tracker",
           "--description", f"{T['tracker_name']}, {T['release']} release, with mine boundaries and methane sources",
           "--memory-limit", "700MB", "--sort-key", "capacity_mtpa", "--force", "--spill-dir", TMP,
           "--no-density-drop"]
    TILE_CMD[:] = [str(c) for c in cmd]
    run(cmd)
    layers = pmtiles_layers(TILES)
    for want in ("coal-mines", "coal-mine-boundaries"):
        if want not in layers:
            raise SystemExit(f"layer {want} missing from PMTiles: {list(layers)}")
    st = json.loads(run([BIN / "tylertoo", "stats", TILES, "--json", "--layers"]).stdout)
    return {"layers": layers, "stats": st}


# ---------------------------------------------------------------------------
# 4. Styles
# ---------------------------------------------------------------------------
SRC = {"mines": {"type": "vector", "url": f"pmtiles://../{TILES.name}", "attribution": ATTRIBUTION}}
STROKE = "#2a1c10"
NODATA = "#c9c2b6"
# Status colours: earth, umber and ochre. Active = saturated, stalled = muted, closed = neutral.
STATUS_COLORS = [
    ("Operating", "#6b3a1e"),   # umber
    ("Proposed", "#f0b323"),    # ochre
    ("Mothballed", "#b5895a"),  # tan
    ("Shelved", "#d9c9a8"),     # sand
    ("Cancelled", "#b3412e"),   # rust
    ("Closed", "#7d7d7d"),      # neutral grey
]
STATUS_SORT = {"Closed": 0, "Cancelled": 1, "Shelved": 2, "Mothballed": 3, "Operating": 4, "Proposed": 5}
TYPE_COLORS = [("Underground", "#5b3425"), ("Surface", "#e0a93b"), ("Underground & Surface", "#b4552d")]
COALTYPE_COLORS = [("Anthracite", "#2b1d14"), ("Bituminous", "#6b4226"),
                   ("Subbituminous", "#a9744f"), ("Lignite", "#dcc08e")]
CAP_EDGES = [1, 3, 10, 20]
CAP_COLORS = ["#ffffd4", "#fed98e", "#fe9929", "#d95f0e", "#993404"]            # ColorBrewer YlOrBr
CH4_EDGES = [1, 10, 25, 60, 120]
CH4_COLORS = ["#fee5d9", "#fcbba1", "#fc9272", "#fb6a4a", "#de2d26", "#a50f15"]  # ColorBrewer Reds
ERA_EDGES = [1950, 1980, 2000, 2015]
ERA_COLORS = ["#440154", "#3b528b", "#21918c", "#5ec962", "#fde725"]            # viridis
CAT_COLORS = [("degasification system", "#1b6b8f"), ("ventilation system", "#c2185b"),
              ("other", "#9a8c6a")]
PREC_COLORS = [("reported", "#2d6a4f"), ("extracted", "#e9a23b"), ("estimated", "#b3412e")]
LAYER = "coal-mines"
BLAYER = "coal-mine-boundaries"


def IS_NUM(f):
    return ["==", ["typeof", ["get", f]], "number"]


def NOT_NUM(f):
    return ["!=", ["typeof", ["get", f]], "number"]


def match_expr(field, pairs, fallback):
    e = ["match", ["get", field]]
    for v, c in pairs:
        e += [v, c]
    return e + [fallback]


def step_expr(field, edges, colors):
    e = ["step", ["get", field], colors[0]]
    for edge, c in zip(edges, colors[1:]):
        e += [edge, c]
    return e


def radius(lo=2.0, mid=3.2, hi=6.5):
    return ["interpolate", ["linear"], ["zoom"], 0, lo * 0.6, 3, lo, 6, mid, 10, hi, 14, hi * 1.5]


def points(layer_id, color, filt=None, radius_expr=None, sort_key=None, opacity=0.85, source_layer=LAYER,
           minzoom=None):
    lyr = {
        "id": layer_id, "type": "circle", "source": "mines", "source-layer": source_layer,
        "paint": {
            "circle-color": color,
            "circle-radius": radius_expr or radius(),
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


def check_match(con, field, pairs, table=None, where="TRUE"):
    t = lit(str(table or DATA))
    have = {r[0]: r[1] for r in con.execute(
        f"SELECT {q(field)}, count(*) FROM read_parquet({t}) WHERE {where} GROUP BY 1").fetchall()}
    missing = [v for v, _ in pairs if v not in have]
    if missing:
        raise SystemExit(f"style match on {field}: values {missing} absent from the data")
    return have


def check_step(con, field, edges, table=None, where="TRUE"):
    t = lit(str(table or DATA))
    bounds = [None, *edges, None]
    counts = []
    for lo, hi in zip(bounds, bounds[1:]):
        cond = [where]
        if lo is not None:
            cond.append(f"{q(field)} >= {lo}")
        if hi is not None:
            cond.append(f"{q(field)} < {hi}")
        counts.append(con.execute(
            f"SELECT count(*) FROM read_parquet({t}) WHERE {' AND '.join(cond)}").fetchone()[0])
    if not all(counts):
        raise SystemExit(f"style step on {field}: empty band in {counts} (edges {edges})")
    return counts


def build_styles(con) -> list[dict]:
    sdir = COLL / "styles"
    sdir.mkdir(parents=True, exist_ok=True)
    for old in sdir.glob("*.json"):
        old.unlink()
    out = []
    ctx = {}

    def emit(file, title, description, doc_layers, default=False):
        doc = style_doc(title, doc_layers, description)
        (sdir / file).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        out.append({"file": file, "title": title, "description": description, "default": default})

    # 1. status (default)
    ctx["status"] = check_match(con, "mine_status", STATUS_COLORS)
    emit("status.json", "Mine status: operating, proposed, stalled, closed",
         "Which mines are producing, which are only proposed, and which have stalled or closed.",
         [points("mines-status", match_expr("mine_status", STATUS_COLORS, NODATA),
                 sort_key=match_expr("mine_status", [(k, v) for k, v in STATUS_SORT.items()], 0))],
         default=True)

    # 2. capacity
    ctx["capacity"] = check_step(con, "capacity_mtpa", CAP_EDGES)
    cap_r = ["interpolate", ["linear"], ["zoom"],
             0, 1.2,
             3, ["interpolate", ["linear"], ["get", "capacity_mtpa"], 0, 1.5, 20, 4.0],
             10, ["interpolate", ["linear"], ["get", "capacity_mtpa"], 0, 4, 20, 13]]
    emit("capacity.json", "Annual coal capacity (million tonnes a year)",
         "How large each mine or mine project is, by its stated annual production capacity in Mtpa.",
         [points("mines-nocapacity", NODATA, filt=NOT_NUM("capacity_mtpa"), opacity=0.35,
                 radius_expr=radius(1.4, 2.2, 4.5)),
          points("mines-capacity", step_expr("capacity_mtpa", CAP_EDGES, CAP_COLORS),
                 filt=IS_NUM("capacity_mtpa"), radius_expr=cap_r, sort_key=["get", "capacity_mtpa"])])

    # 3. mine type
    ctx["type"] = check_match(con, "mine_type", TYPE_COLORS)
    emit("mine-type.json", "Underground, surface or both",
         "How coal is reached at each mine: underground, surface, or a combination of the two.",
         [points("mines-type", match_expr("mine_type", TYPE_COLORS, NODATA))])

    # 4. coal type
    ctx["coaltype"] = check_match(con, "coal_type", COALTYPE_COLORS)
    emit("coal-type.json", "Coal rank: anthracite to lignite",
         "The rank of coal each mine produces, from lignite (lightest) to anthracite (darkest).",
         [points("mines-coal-type", match_expr("coal_type", COALTYPE_COLORS, NODATA))])

    # 5. methane
    ch4 = "gem_coal_mine_methane_emissions_estimate_mcm_yr"
    ctx["methane"] = check_step(con, ch4, CH4_EDGES)
    ch4_r = ["interpolate", ["linear"], ["zoom"],
             0, 1.2,
             3, ["interpolate", ["linear"], ["get", ch4], 0, 1.5, 150, 4.5],
             10, ["interpolate", ["linear"], ["get", ch4], 0, 4, 150, 14]]
    emit("methane.json", "Estimated methane emissions (million cubic metres a year)",
         "Which mines are the largest estimated sources of coal mine methane, by GEM's modelled annual estimate (closed mines carry no estimate and are hidden).",
         [points("mines-nomethane", NODATA,
                 filt=["all", NOT_NUM(ch4), ["!=", ["get", "sheet"], "Closed mines"]], opacity=0.35,
                 radius_expr=radius(1.4, 2.2, 4.5)),
          points("mines-methane", step_expr(ch4, CH4_EDGES, CH4_COLORS), filt=IS_NUM(ch4),
                 radius_expr=ch4_r, sort_key=["get", ch4])])

    # 6. opening era
    ctx["era"] = check_step(con, "opening_year", ERA_EDGES)
    emit("opening-era.json", "When mines opened",
         "How old each mine is, by the year it opened, with planned openings in the newest band.",
         [points("mines-noyear", NODATA, filt=NOT_NUM("opening_year"), opacity=0.3,
                 radius_expr=radius(1.3, 2.0, 4.0)),
          points("mines-era", step_expr("opening_year", ERA_EDGES, ERA_COLORS), filt=IS_NUM("opening_year"),
                 sort_key=["get", "opening_year"])])

    # 7. boundaries and methane sources (data checks run against the boundaries table)
    ctx["category"] = check_match(con, "mine_feature_category", CAT_COLORS, table=BDATA,
                                  where="mine_feature_category <> 'mine boundary'")
    src_color = match_expr("mine_feature_category", CAT_COLORS, NODATA)
    # The wrapper is the form the data browser accepts for a zoom-dependent legend; both stops are
    # the same match so the colours do not change with zoom.
    wrapped = ["step", ["zoom"], src_color, 13, src_color]
    emit("boundaries-sources.json", "Mine boundaries and methane sources",
         "Where GEM mapped mine boundaries and likely methane sources (drainage, ventilation and other) for a subset of mines.",
         [points("mines-context", "#9a8c6a", opacity=0.45, radius_expr=radius(1.2, 1.8, 3.0)),
          {"id": "boundary-fill", "type": "fill", "source": "mines", "source-layer": BLAYER,
           "filter": ["==", ["get", "mine_feature_category"], "mine boundary"],
           "paint": {"fill-color": "#c9a46a", "fill-opacity": 0.3}},
          {"id": "boundary-line", "type": "line", "source": "mines", "source-layer": BLAYER,
           "filter": ["==", ["get", "mine_feature_category"], "mine boundary"],
           "paint": {"line-color": "#6b3a1e", "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.4, 12, 1.6],
                     "line-opacity": 0.85}},
          points("sources", wrapped, source_layer=BLAYER,
                 filt=["!=", ["get", "mine_feature_category"], "mine boundary"],
                 radius_expr=radius(2.2, 3.4, 6.5), opacity=0.9, minzoom=5)])
    return out, ctx


# ---------------------------------------------------------------------------
# 5. Column descriptions (GEM README dictionary)
# ---------------------------------------------------------------------------
# Headers GEM's README names differently from the sheet header.
README_ALIAS = {
    "Owners GEM Entity ID": "Owner/Parent GEM Entity ID",
    "Primary Consumer, Destination Name": "Primary Consumer, DestinationName",
}
# Value lists the README defines as sub-entries under a column.
README_VALUES = {
    "Status": ["Operating", "Proposed", "Mothballed", "Cancelled", "Shelved", "Closed"],
    "Status Detail": ["Announced", "Pre-Permit", "Permitted", "Construction", "Test Operation",
                      "Care and Maintenance"],
    "Project Type": ["New", "Expansion", "Extension", "Resource Consolidation and Restructuring"],
    "Mine Type": ["Surface", "Underground", "Underground & Surface"],
    "Mining Method": ["Open Pit", "Strip", "Mountaintop Removal", "Board and Pillar", "Longwall", "Mixed"],
}
NOT_DEFINED = {
    "Location": "GEM's README does not define this column; it holds the place name GEM gives for the mine.",
    "Prefecture, District": "GEM's README does not define this column; it holds the prefecture or district name GEM gives for the mine.",
    "State, Province": "GEM's README does not define this column; it holds the state or province name GEM gives for the mine.",
    "Location (Non-ENG)": "GEM's README does not define this column; it holds the location name in the local language.",
    "Subregion": "GEM's README does not define this column; it holds a subregion name such as `Eastern Asia` or `Australia and New Zealand`.",
    "Region": "GEM's README does not define this column; it holds a region name such as `Asia` or `Oceania`.",
    "Methane Gas Content (m^3/tonne)": (
        "GEM's README does not define this column. The unit is in the header. GEM's methodology describes the "
        "MC2M methane estimate as production multiplied by gas content multiplied by an emission factor "
        "(Kholod et al. 2020), but does not say which sheet column feeds which term."),
    "Methane Emissions Factor": (
        "GEM's README does not define this column. GEM's methodology describes the MC2M methane estimate as "
        "production multiplied by gas content multiplied by an emission factor (Kholod et al. 2020), but does "
        "not say which sheet column feeds which term."),
    "ISO Code": (
        "GEM's README does not define this column. Values in this file are numbers such as 156 for China and "
        "356 for India, which match ISO 3166-1 numeric country codes; GEM does not say so."),
}


def ws(x: str) -> str:
    return re.sub(r"\s+", " ", x).strip()


def readme_dictionary(con) -> dict[str, tuple[str, str | None]]:
    """header -> (definition, notes) from the Non-closed and Closed dictionaries only."""
    rows = con.execute(f"SELECT * FROM read_parquet({lit(str(README_SHEET))})").fetchall()
    d: dict[str, tuple[str, str | None]] = {}
    sec = None
    for r in rows:
        if r[0] and str(r[0]).startswith("Dictionary ("):
            sec = r[0]
            continue
        if sec in ("Dictionary (Non-closed mines)", "Dictionary (Closed mines)") and r[0] and r[1]:
            d.setdefault(r[0], (ws(r[1]), ws(r[2]) if r[2] else None))
    for h, vals in README_VALUES.items():
        for v in vals:
            if v not in d:
                raise SystemExit(f"README dictionary has no entry {v!r} under {h!r}")
    return d


def column_descriptions_main(con, mb: MainBuild) -> list[dict]:
    d = readme_dictionary(con)
    cols = []
    for c in mb.columns:
        n, typ = c["name"], c["type"]
        if n == "geometry":
            desc = ("Derived. Point geometry built from GEM's \"Latitude\" (y) and \"Longitude\" (x), which GEM "
                    "describes as decimal degrees \"assumed to use the WGS84 coordinate system\"; stored as "
                    "CRS84 (longitude, latitude) without rounding or adjustment. Many locations are approximate, "
                    "see `location_accuracy`. Source column: \"Latitude\", \"Longitude\".")
        elif n == "bbox":
            desc = ("Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax) of the point, "
                    "added so that readers can filter by bounding box without reading geometry. "
                    "Source column: \"Latitude\", \"Longitude\".")
        elif n == "sheet":
            desc = ("Derived. Which GEM sheet the row came from: \"Non-closed mines\" or \"Closed mines\". "
                    "The two sheets are stacked in this file. Not a GEM column. Source column: none.")
        elif n == "mine_status":
            desc = ("Derived. GEM's \"Status\" for rows from the Non-closed mines sheet, and the value "
                    "\"Closed\" for every row from the Closed mines sheet (that sheet has no Status column). "
                    "Use this column to colour or filter by status across both sheets. Not a GEM column. "
                    "Source column: \"Status\" (Non-closed mines sheet).")
        elif n in mb.companion_of:
            parent = mb.companion_of[n]
            h = mb.header_of[parent]
            desc = (f"The text GEM entered in \"{h}\" where it is not a number, kept unchanged; null when the "
                    f"cell is numeric or empty. Companion to `{parent}`. Source column: \"{h}\".")
        else:
            h = mb.header_of[n]
            key = README_ALIAS.get(h, h)
            if h in NOT_DEFINED:
                desc = NOT_DEFINED[h]
            elif key in d:
                desc = d[key][0]
                if d[key][1]:
                    desc += " GEM's note: " + d[key][1]
                if h in README_VALUES:
                    desc += " GEM's README defines these values: " + " ".join(
                        f"{v}: {d[v][0]}" for v in README_VALUES[h])
                if key != h:
                    desc += f" (GEM's README lists this column as \"{key}\".)"
            else:
                raise SystemExit(f"no GEM definition for {h!r}; add it to NOT_DEFINED if GEM does not define it")
            if not desc.endswith((".", ")", '"')):
                desc += "."
            if n in mb.int_cols:
                desc += " Stored as an integer; cells that are not a number are in the `_text` companion, if present."
            elif typ == "float64" and n in {out for out in mb.header_of if mb.header_of[out] in CAST_NUMERIC}:
                desc += " Stored as a number; cells that are not a number are in the `_text` companion, if present."
            if h in mb.nc_only:
                desc += " This column exists only in the Non-closed mines sheet; it is null for closed mines."
            if h in mb.c_only:
                desc += " This column exists only in the Closed mines sheet; it is null for other mines."
            desc += f' Source column: "{h}".'
        cols.append({"name": n, "type": typ, "description": desc})
    return cols


def column_descriptions_boundaries(con, mb: MainBuild, bb: BoundBuild) -> list[dict]:
    d = readme_dictionary(con)
    b = lit(str(BDATA))
    cats = [r[0] for r in con.execute(
        f"SELECT DISTINCT mine_feature_category FROM read_parquet({b}) ORDER BY 1").fetchall()]
    precs = [r[0] for r in con.execute(
        f"SELECT DISTINCT coordinates_precision FROM read_parquet({b}) WHERE coordinates_precision IS NOT NULL "
        "ORDER BY 1").fetchall()]
    eg = con.execute(f"SELECT id, gem_mine_id FROM read_parquet({b}) ORDER BY id LIMIT 1").fetchone()
    same = {  # boundary column -> main-sheet header whose README definition applies
        "owners": "Owners", "owners_non_eng": "Owners (Non-ENG)", "parent_company": "Parent Company",
        "gem_wiki_page_eng": "GEM Wiki Page (ENG)", "gem_wiki_page_non_eng": "GEM Wiki Page (Non-ENG)",
        "coal_grade": "Coal Grade", "mine_name": "Mine Name", "country_area": "Country / Area",
        "gem_mine_id": "GEM Mine ID",
    }
    nodef = "GEM's README does not define the boundaries columns; this describes what the column holds in the data. "
    text = {
        "id": nodef + f"Identifier of the feature, built from the mine ID and a suffix (for example `{eg[0]}` for mine `{eg[1]}`). Unique per row.",
        "mine_feature_category": nodef + "Kind of feature: " + ", ".join(f"`{c}`" for c in cats) + ".",
        "mine_feature_subcategory": nodef + "More specific kind of feature, as GEM labels it (for example shaft, vent, gas well, drainage station, surface, underground).",
        "data_source_date": nodef + ("Date of the source data, as free text exactly as GEM supplies it: formats vary and some values are not dates. Not parsed."
                                     if not bb.date_cast else "Date of the source data."),
        "notes": nodef + "Free-text researcher notes on how the feature was located and what it is, including source links.",
        "description": nodef + "Short free-text label for the feature.",
        "coordinates_precision": nodef + "How the coordinates were obtained: " + ", ".join(f"`{c}`" for c in precs) + ".",
        "last_researched": nodef + ("Date GEM last researched the feature, parsed from text of the form `Mon DD, YYYY`."
                                    if bb.researched_cast else "Date GEM last researched the feature, as text."),
        "build_version": nodef + "Version and build time of GEM's boundaries and methane sources dataset that this feature came from.",
    }
    cols = []
    for c in bb.columns:
        n, typ = c["name"], c["type"]
        if n == "geometry":
            desc = ("Derived. Feature geometry (polygons for mine boundaries, points for methane sources, and "
                    "occasionally lines) read from GEM's boundaries GeoJSON, whose CRS is CRS84, unchanged. "
                    "Source column: \"geometry\".")
        elif n == "bbox":
            desc = ("Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax) of the "
                    "feature geometry. Source column: \"geometry\".")
        else:
            h = bb.header_of[n]
            if n in same and n not in text:
                desc = ("As GEM's README defines it for the mine sheets: " + d[same[n]][0]
                        + " Carried unchanged on each boundary feature.")
            else:
                desc = text[n]
            desc += f' Source column: "{h}".'
        cols.append({"name": n, "type": typ, "description": desc})
    return cols


# ---------------------------------------------------------------------------
# 6. Measurements quoted in the prose
# ---------------------------------------------------------------------------
OWN_DIR = ownership_dir()


def fmt(n) -> str:
    return f"{n:,}" if isinstance(n, int) else str(n)


def measure(con, mb: MainBuild, bb: BoundBuild) -> dict:
    m = lit(str(DATA))
    P = f"read_parquet({m})"
    one = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    allr = lambda sql: con.execute(sql).fetchall()    # noqa: E731
    x: dict = {}
    x["n"] = mb.n_rows
    x["nc"] = mb.n_by_sheet.get("Non-closed mines", 0)
    x["cl"] = mb.n_by_sheet.get("Closed mines", 0)
    x["mines"] = one(f"SELECT count(DISTINCT gem_mine_id) FROM {P}")
    x["mines_nc"] = one(f"SELECT count(DISTINCT gem_mine_id) FROM {P} WHERE sheet = 'Non-closed mines'")
    x["multi_nc"] = one(f"SELECT count(*) FROM (SELECT gem_mine_id FROM {P} WHERE sheet = 'Non-closed mines' "
                        "GROUP BY 1 HAVING count(*) > 1)")
    x["both_sheets"] = one(
        f"SELECT count(*) FROM (SELECT gem_mine_id FROM {P} GROUP BY 1 HAVING count(DISTINCT sheet) > 1)")
    x["op_prop"] = one(
        f"SELECT count(*) FROM (SELECT gem_mine_id FROM {P} WHERE sheet = 'Non-closed mines' GROUP BY 1 "
        "HAVING count(*) FILTER (WHERE status = 'Operating') > 0 AND count(*) FILTER (WHERE status = 'Proposed') > 0)")
    x["by_status"] = dict(allr(f"SELECT mine_status, count(*) FROM {P} GROUP BY 1 ORDER BY 2 DESC"))
    x["by_type"] = dict(allr(f"SELECT coalesce(mine_type, 'null'), count(*) FROM {P} GROUP BY 1 ORDER BY 2 DESC"))
    x["by_method"] = dict(allr(f"SELECT coalesce(mining_method, 'null'), count(*) FROM {P} GROUP BY 1 ORDER BY 2 DESC"))
    x["by_acc"] = dict(allr(f"SELECT coalesce(location_accuracy, 'null'), count(*) FROM {P} GROUP BY 1 ORDER BY 2 DESC"))
    x["by_coaltype"] = dict(allr(f"SELECT coalesce(coal_type, 'null'), count(*) FROM {P} GROUP BY 1 ORDER BY 2 DESC"))
    x["by_grade"] = dict(allr(f"SELECT coalesce(coal_grade, 'null'), count(*) FROM {P} GROUP BY 1 ORDER BY 2 DESC"))
    x["by_gas"] = dict(allr(f"SELECT coalesce(gas_level_rating, 'null'), count(*) FROM {P} GROUP BY 1 ORDER BY 2 DESC"))
    x["countries"] = one(f"SELECT count(DISTINCT country_area) FROM {P}")
    x["top_countries"] = allr(f"SELECT country_area, count(*) FROM {P} GROUP BY 1 ORDER BY 2 DESC LIMIT 5")
    x["cap_nulls"] = one(f"SELECT count(*) FROM {P} WHERE capacity_mtpa IS NULL AND sheet = 'Non-closed mines'")
    x["cap_closed"] = one(f"SELECT count(capacity_mtpa) FROM {P} WHERE sheet = 'Closed mines'")
    x["cap_max"] = one(f"SELECT max(capacity_mtpa) FROM {P}")
    x["ch4_n"] = one(f"SELECT count(gem_coal_mine_methane_emissions_estimate_mcm_yr) FROM {P}")
    x["ch4_max"] = one(f"SELECT max(gem_coal_mine_methane_emissions_estimate_mcm_yr) FROM {P}")
    x["year_min"], x["year_max"] = allr(f"SELECT min(opening_year), max(opening_year) FROM {P}")[0]
    x["close_max"] = one(f"SELECT max(closing_year) FROM {P}")
    x["close_gt2100"] = allr(f"SELECT gem_mine_id, mine_name, closing_year FROM {P} WHERE closing_year > 2100")
    x["text_cols"] = {c: one(f"SELECT count({q(c)}) FROM {P}") for c in mb.companion_of}
    x["text_examples"] = {c: [r[0] for r in allr(
        f"SELECT {q(c)} FROM {P} WHERE {q(c)} IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 3")]
        for c in mb.companion_of}
    x["flip_us"] = allr(f"SELECT gem_mine_id, mine_name FROM {P} WHERE country_area = 'United States' "
                        "AND ST_X(geometry) > 0 ORDER BY 1")
    x["flip_au"] = allr(f"SELECT gem_mine_id, mine_name FROM {P} WHERE country_area = 'Australia' "
                        "AND ST_Y(geometry) > 0 ORDER BY 1")
    x["multi_entity"] = one(
        f"SELECT count(*) FROM {P} WHERE owners_gem_entity_id LIKE '%;%'")
    x["entity_filled"] = one(f"SELECT count(owners_gem_entity_id) FROM {P}")
    x["iso_null"] = one(f"SELECT count(*) FROM {P} WHERE iso_code IS NULL")
    x["shared_pts"] = one(
        f"SELECT count(*) FROM (SELECT ST_X(geometry) a, ST_Y(geometry) b FROM {P} GROUP BY 1, 2 HAVING count(*) > 1)")
    x["flag_y"] = one(f"SELECT count(*) FROM {P} WHERE has_mine_boundary_and_methane_emissions_sources_data = 'Y'")
    x["plume_y"] = one(f"SELECT count(*) FROM {P} WHERE has_associated_plume_data = 'Y'")
    x["cmm_y"] = one(f"SELECT count(*) FROM {P} WHERE has_associated_cmm_mitigation_data = 'Y'")
    x["addr_text"] = one(
        f"SELECT count(*) FROM {P} WHERE primary_consumer_destination ILIKE '%street%' "
        "OR primary_consumer_destination ILIKE '%road%' OR primary_consumer_destination ILIKE '%suite%'")
    x["acc_odd"] = allr(f"SELECT accuracy_rating, count(*) FROM {P} WHERE accuracy_rating NOT IN ('Exact', 'Estimated') "
                        "GROUP BY 1 ORDER BY 2 DESC")
    # joins to other GEM workbooks, measured when the raw sheets are present
    x["own"] = None
    own = OWN_DIR / "Coal_Mine_Ownership.parquet"
    ent = OWN_DIR / "All_Entities.parquet"
    if own.exists() and ent.exists():
        o = lit(str(own))
        e = lit(str(ent))
        x["own"] = {
            "rows": one(f"SELECT count(*) FROM read_parquet({o})"),
            "mines": one(f'SELECT count(DISTINCT "GEM Mine ID") FROM read_parquet({o})'),
            "matched": one(f'SELECT count(DISTINCT gem_mine_id) FROM {P} WHERE gem_mine_id IN '
                           f'(SELECT "GEM Mine ID" FROM read_parquet({o}))'),
            "ids": one(f"SELECT count(DISTINCT i) FROM (SELECT unnest(regexp_extract_all(owners_gem_entity_id, "
                       f"'E[0-9]+')) i FROM {P})"),
            "ids_found": one(f"SELECT count(DISTINCT i) FROM (SELECT unnest(regexp_extract_all(owners_gem_entity_id, "
                             f"'E[0-9]+')) i FROM {P}) WHERE i IN (SELECT \"Entity ID\" FROM read_parquet({e}))"),
        }
    x["hist"] = None
    hist = RAWDIR / "Historic_Production_2018-2025.parquet"
    if hist.exists():
        h = lit(str(hist))
        x["hist"] = {
            "mines": one(f'SELECT count(DISTINCT "GEM Mine ID") FROM read_parquet({h})'),
            "matched": one(f'SELECT count(DISTINCT gem_mine_id) FROM {P} WHERE gem_mine_id IN '
                           f'(SELECT "GEM Mine ID" FROM read_parquet({h}))'),
        }
    return x


# ---------------------------------------------------------------------------
# 7. SQL recipes (each is run against the local files when the guide is built)
# ---------------------------------------------------------------------------
RECIPES = [
    ("Rows, mines and capacity by status",
     "Status counts across both sheets. `mine_status` is the derived status column (closed rows read `Closed`). "
     "A mine can have several rows, so the mine count is a distinct count.",
     """SELECT mine_status,
       count(*)                       AS row_count,
       count(DISTINCT gem_mine_id)    AS mines,
       round(sum(capacity_mtpa), 1)   AS capacity_mtpa
FROM read_parquet('@MAIN@')
GROUP BY mine_status
ORDER BY row_count DESC;""", False),
    ("Operating capacity by country",
     "Operating rows only, so closed and proposed rows are not added in. `capacity_mtpa` is null for some rows, "
     "which `sum` skips.",
     """SELECT country_area,
       count(DISTINCT gem_mine_id)    AS mines,
       count(capacity_mtpa)           AS rows_with_capacity,
       round(sum(capacity_mtpa), 1)   AS capacity_mtpa
FROM read_parquet('@MAIN@')
WHERE mine_status = 'Operating'
GROUP BY country_area
ORDER BY capacity_mtpa DESC NULLS LAST
LIMIT 10;""", False),
    ("Mines in a bounding box (uses the `bbox` covering column)",
     "The Powder River Basin area of Wyoming and Montana. Filtering on the `bbox` struct lets a reader skip row "
     "groups without decoding geometry; no spatial extension is needed.",
     """SELECT gem_mine_id, mine_name, mine_status, mine_type, capacity_mtpa
FROM read_parquet('@MAIN@')
WHERE bbox.xmin >= -108 AND bbox.xmax <= -104
  AND bbox.ymin >= 43    AND bbox.ymax <= 46
ORDER BY capacity_mtpa DESC NULLS LAST
LIMIT 10;""", False),
    ("Largest estimated methane sources among operating mines",
     "GEM's modelled estimate and its 20-year CO2-equivalent, side by side with GEM's reported figure, which is "
     "null for most mines.",
     """SELECT gem_mine_id, mine_name, country_area,
       gem_coal_mine_methane_emissions_estimate_mcm_yr AS estimate_mcm_yr,
       cmm_emissions_co2e_20_years,
       reported_coal_mine_methane_emissions_thousand_tonnes_ch4 AS reported_kt_ch4
FROM read_parquet('@MAIN@')
WHERE mine_status = 'Operating'
ORDER BY estimate_mcm_yr DESC NULLS LAST
LIMIT 10;""", False),
    ("Mines within 50 km of a point (needs the spatial extension)",
     "A `bbox` prefilter first, then exact great-circle distance. The point is Newcastle, New South Wales.",
     """INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT gem_mine_id, mine_name, mine_status,
       round(ST_Distance_Sphere(geometry, ST_Point(151.78, -32.93)) / 1000, 1) AS km
FROM read_parquet('@MAIN@')
WHERE bbox.xmin BETWEEN 151.2 AND 152.4 AND bbox.ymin BETWEEN -33.5 AND -32.3
  AND ST_Distance_Sphere(geometry, ST_Point(151.78, -32.93)) < 50000
ORDER BY km
LIMIT 10;""", True),
    ("Join the mines to their boundary and methane-source features",
     "Both files carry `gem_mine_id`. Features per category for mines on the Non-closed sheet; the second file has "
     "no mine status, so this is how to bring status onto a boundary.",
     """SELECT b.mine_feature_category,
       count(*)                      AS features,
       count(DISTINCT b.gem_mine_id) AS mines
FROM read_parquet('@BOUND@') AS b
JOIN (SELECT DISTINCT gem_mine_id
      FROM read_parquet('@MAIN@')
      WHERE sheet = 'Non-closed mines') AS m USING (gem_mine_id)
GROUP BY b.mine_feature_category
ORDER BY features DESC;""", False),
    ("Ownership-weighted capacity by owner entity",
     "`owners_gem_entity_id` holds `Exxxxxxxxxxxxx [share%]` items separated by `; `. Split it, then weight "
     "capacity by the share. Resolve the entity IDs to names in the Global Energy Ownership Tracker's "
     "`All_Entities` sheet.",
     """WITH parts AS (
  SELECT gem_mine_id, capacity_mtpa,
         unnest(string_split(owners_gem_entity_id, '; ')) AS part
  FROM read_parquet('@MAIN@')
  WHERE mine_status = 'Operating' AND owners_gem_entity_id IS NOT NULL
)
SELECT regexp_extract(part, '(E[0-9]+)', 1) AS owner_entity_id,
       count(*) AS rows,
       round(sum(capacity_mtpa * try_cast(regexp_extract(part, '\\[([0-9.]+)%\\]', 1) AS DOUBLE) / 100), 1)
         AS attributable_mtpa
FROM parts
GROUP BY owner_entity_id
ORDER BY attributable_mtpa DESC NULLS LAST
LIMIT 10;""", False),
]


def run_recipes(con) -> list[tuple[str, int]]:
    """Run each recipe against the local files; fail if one errors or returns no rows."""
    results = []
    for title, _why, sql, needs_spatial in RECIPES:
        local = sql.replace("@MAIN@", DATA.as_posix()).replace("@BOUND@", BDATA.as_posix())
        rows = con.execute(local).fetchall()
        if not rows:
            raise SystemExit(f"recipe {title!r} returned no rows")
        results.append((title, len(rows)))
        print(f"recipe OK: {title}: {len(rows)} rows")
    return results


# ---------------------------------------------------------------------------
# 8. Prose: collection description, AGENTS.md, README
# ---------------------------------------------------------------------------
def pub(name: str) -> str:
    return f"{coll_url(CID)}/{name}"


def top(d: dict, n=None) -> str:
    items = list(d.items())[:n]
    return ", ".join(f"`{k}` ({fmt(v)})" for k, v in items)


def collection_description(x: dict, bb: BoundBuild) -> str:
    return (
        f"Coal mines and proposed coal mine projects from Global Energy Monitor's "
        f"[{T['tracker_name']}]({T['tracker_page']}), {T['release']} release, as a GeoParquet table of "
        f"{fmt(x['n'])} point rows ({fmt(x['nc'])} on GEM's Non-closed mines sheet and {fmt(x['cl'])} on its "
        f"Closed mines sheet) plus {fmt(bb.n_rows)} mine boundary and methane source features for "
        f"{fmt(bb.n_mines)} mines. GEM's tracker catalogues coal mines worldwide across operating, "
        f"inactive and proposed statuses at every production capacity, plus mines abandoned or "
        f"permanently closed since 2015; it states no minimum capacity cutoff for mines, unlike GEM's "
        f"Global Coal Plant Tracker, which only tracks units of 30 megawatts or more. Each row is a "
        f"mine or a mine project phase, with status, capacity and "
        f"production, mine type, coal type and grade, owners, location accuracy and GEM's methane estimates. "
        f"Tiles carry a `coal-mines` layer and a `coal-mine-boundaries` layer; the styles in the "
        f"[data browser]({browser_url(coll_path(CID) + '/collection.json')}) colour the points by status, capacity, mine type, coal rank, "
        f"estimated methane emissions and opening year. Join keys, quirks and tested SQL are in "
        f"[AGENTS.md](AGENTS.md). Licensed [CC BY 4.0]({LICENSE_URL}); cite as: {citation(CID)}"
    )


def build_agents(x: dict, mb: MainBuild, bb: BoundBuild, tiles: dict, recipe_rows: list) -> str:
    st = x["by_status"]
    own = x["own"]
    z = {s["z"]: s for s in tiles["stats"]["per_zoom"]}
    layers = tiles["layers"]
    mine_attrs = ", ".join(f"`{c}`" for c in MINE_TILE_COLS)
    bound_attrs = ", ".join(f"`{c}`" for c in BOUND_TILE_COLS)
    text_cols = "\n".join(
        f"  - `{c}` ({fmt(n)} rows), for example " + ", ".join(f"`{v}`" for v in x["text_examples"][c])
        for c, n in x["text_cols"].items())
    own_txt = ""
    if own:
        own_txt = (
            f"- Global Energy Ownership Tracker ({tracker('energy-ownership')['release']} release, a separate GEM "
            f"workbook): its `Coal_Mine_Ownership` sheet ({fmt(own['rows'])} rows, {fmt(own['mines'])} distinct "
            f"mines) has a `GEM Mine ID` column that joins to `gem_mine_id`; {fmt(own['matched'])} of the "
            f"{fmt(x['mines'])} distinct mine IDs here are found there. The entity IDs inside "
            f"`owners_gem_entity_id` resolve through its `All_Entities` sheet (`Entity ID`): "
            f"{fmt(own['ids_found'])} of {fmt(own['ids'])} distinct IDs used in this file are found there. "
            f"That workbook is not published in this catalog yet, so recipe 7 stops at the entity ID.\n")
    hist_txt = ""
    if x["hist"]:
        hist_txt = (
            f"- The same workbook's `Historic_Production_2018-2025` sheet (not published here) is keyed by "
            f"`GEM Mine ID` and covers {fmt(x['hist']['mines'])} mines, {fmt(x['hist']['matched'])} of which "
            f"match `gem_mine_id` in this file.\n")
    recipes = ""
    for i, (title, why, sql, _) in enumerate(RECIPES, 1):
        sql_pub = sql.replace("@MAIN@", pub("coal-mines.parquet")).replace("@BOUND@", pub("coal-mine-boundaries.parquet"))
        n = dict(recipe_rows)[title]
        recipes += f"### Recipe {i}: {title}\n\n{why} Returned {n} rows when tested.\n\n```sql\n{sql_pub}\n```\n\n"
    nc_only_txt = ", ".join(f"`{c}`" for c in mb.header_of if mb.header_of[c] in mb.nc_only)
    c_only_txt = ", ".join(f"`{c}`" for c in mb.header_of if mb.header_of[c] in mb.c_only)
    drop_lines = "\n".join(
        f"  - `{d[0]}` {d[1]} ({d[2]}): latitude `{d[3]}`, longitude `{d[4]}`" for d in mb.dropped)
    flips = (", ".join(f"{n} (`{i}`)" for i, n in x["flip_us"]) or "none")
    flips_au = (", ".join(f"{n} (`{i}`)" for i, n in x["flip_au"]) or "none")
    close_odd = ", ".join(f"{n} (`{i}`) closing {y}" for i, n, y in x["close_gt2100"]) or "none"
    cmd = " ".join(f'"{c}"' if " " in c or "©" in c else c for c in
                   [Path(TILE_CMD[0]).name, *TILE_CMD[1:]]).replace(str(ROOT) + "/", "").replace(
                       str(TMP), "<tmp dir>")
    return f"""# AGENTS.md: {T['tracker_name']} ({T['release']})

Guidance for AI agents and automated clients using the `{CID}` collection.
Every claim here is quoted from GEM or measured from the published files when this
page was built. Public root: {PUBLIC_BASE}/

## What a row is

One row is one **mine or mine project phase** from GEM's workbook, not necessarily one mine:
{fmt(x['n'])} rows, {fmt(x['mines'])} distinct `gem_mine_id`. {fmt(x['nc'])} rows come from the
"Non-closed mines" sheet ({fmt(x['mines_nc'])} distinct mines) and {fmt(x['cl'])} from the "Closed mines" sheet; the
derived column `sheet` says which. {fmt(x['multi_nc'])} mines have more than one row on the Non-closed sheet
(for example an operating row and a proposed expansion row of the same mine, {fmt(x['op_prop'])} mines have both), and
{fmt(x['both_sheets'])} mine IDs appear on both sheets. Count mines with `count(DISTINCT gem_mine_id)`.

Rows by `mine_status` (GEM's `status`, with `Closed` for every row of the Closed sheet):
{top(st)}.

Geometry is a point per row in WGS84 (OGC:CRS84, longitude then latitude) built from GEM's
"Latitude" and "Longitude" without change; those two columns are not repeated. {fmt(x['shared_pts'])} coordinates
are shared by more than one row, so points can overlap. GEM's `location_accuracy`: {top(x['by_acc'])}.
GEM defines "Approximate" as based on "nearest city or inferred from contextual information in the data source".

The second file, `coal-mine-boundaries.parquet`, holds {fmt(bb.n_rows)} features for {fmt(bb.n_mines)} mines:
{top(bb.by_category)}. Geometry types: {", ".join(f"{k} ({fmt(v)})" for k, v in bb.by_geom.items())}.

## Files

- GeoParquet 1.1: `{pub('coal-mines.parquet')}` (Hilbert-sorted, zstd, with a `bbox` covering column), {fmt(mb.n_rows)} rows.
- GeoParquet 1.1: `{pub('coal-mine-boundaries.parquet')}`, {fmt(bb.n_rows)} rows, `bbox` covering column.
- PMTiles: `{pub('coal-mines.pmtiles')}`, layers {", ".join(f"`{k}`" for k in layers)}, zoom 0 to {MAX_ZOOM}.
  `coal-mines` tiles carry only: {mine_attrs}.
  `coal-mine-boundaries` tiles carry only: {bound_attrs}.
  Both layers list the same attribute names in the tile metadata because they were tiled from one joined
  file; a layer's own attributes are the ones it fills. Use the Parquet for everything else. No feature is
  dropped at any zoom (density dropping is off), and every row is present at zoom {MAX_ZOOM}. The largest tile at zoom 0 to 3 is
  {fmt(max(z[i]['max_bytes'] for i in range(4)))} bytes.

## Join keys

| Key | Where | Format | Unique here |
|---|---|---|---|
| `gem_mine_id` | both files | `M` + digits, for example `{bb.ids and sorted(bb.ids)[0]}` | no, a mine can have several rows in the mines file |
| `id` | boundaries file | mine ID plus a feature suffix, for example `M6708.P1` | yes |
| `msha_id` | mines file | US Mine Safety and Health Administration ID, integer | no |
| `owners_gem_entity_id` | mines file | `E` + digits with a `[share%]` suffix, `; `-separated | no |

{own_txt}{hist_txt}- GEM's Global Methane Emitters Tracker (`Coal_Mines_-_Non-closed` sheet) also carries `GEM Mine ID`.
  `has_associated_plume_data` is `Y` on {fmt(x['plume_y'])} rows here, `has_associated_cmm_mitigation_data` on
  {fmt(x['cmm_y'])}, and `has_mine_boundary_and_methane_emissions_sources_data` on {fmt(x['flag_y'])}.
  The `has_associated_plume_data` flag is GEM's own (CC BY 4.0), but the plume observations it points to
  are not: GEM's methane tracker states its "Plumes" tab is CC BY-NC-SA 4.0 and also subject to Carbon
  Mapper's terms of use. This catalog does not mirror that tab.
- This catalog's [`coal-terminals`](../coal-terminals/README.md) and
  [`methane-emitters`](../methane-emitters/README.md) collections are separate GEM trackers with their own
  ID schemes; they do not share `gem_mine_id` directly, except where noted above for the Methane Emitters
  Tracker's coal-mine sheet. Coal-fired power plants are not a separate collection in this catalog: GEM's
  Global Coal Plant Tracker is mirrored as the coal rows of
  [`power-plants`](../../energy-transition/power-plants/README.md). Project financing for coal mines and
  plants is in [`coal-finance`](../../finance-and-corporates/coal-finance/README.md); mine and plant owners
  are in [`energy-ownership`](../../finance-and-corporates/energy-ownership/README.md); coal used for
  steelmaking is in [`iron-steel-plants`](../../heavy-industry/iron-steel-plants/README.md).

## Licensing: read before redistributing

All of GEM's data is CC BY 4.0 ([license]({LICENSE_URL}), [GEM's license page](https://globalenergymonitor.org/creative-commons-license)).
GEM's own README sheet says:

> Copyright © Global Energy Monitor. Global Coal Mine Tracker, {T['release']} release. Distributed under a Creative Commons Attribution 4.0 International License.

The boundaries file comes from GEM's separate boundaries download. The About sheet of each of its
{fmt(bb.n_xlsx)} per-mine workbooks carries this line, and {fmt(bb.n_xlsx_licensed)} of {fmt(bb.n_xlsx)} were
checked when this page was built:

> {bb.license_line}

Attribute as "{ATTRIBUTION}". GEM's wiki pages, which the `gem_wiki_page_eng` columns link to, carry a
footer that says CC BY-NC-SA "unless otherwise noted"; that footer concerns the wiki text, not these tables, but
check it before reusing wiki text.

## Quirks that produce silently wrong answers

- Grain: mine or phase, see above. `capacity_mtpa` is per row, so summing it over all rows counts a mine's
  operating and proposed rows together. Filter on `mine_status` first (recipe 2).
- `mine_status` is derived. The Closed mines sheet has no Status column; GEM's `status` is null for those rows
  and `mine_status` reads `Closed`. Columns present only on the Non-closed sheet, so null on every closed row:
  {nc_only_txt}. Columns present only on the Closed sheet: {c_only_txt}. Columns on both sheets can still
  be sparse on one of them (for example `capacity_mtpa` is filled on {fmt(x['cap_closed'])} closed rows).
- Numbers stored as text: these columns are numbers here, and any cell that was not a number is kept in a `_text`
  companion column. Non-numeric text counts:
{text_cols}
- `opening_year` runs {x['year_min']} to {x['year_max']} (including planned years for proposed mines); closing years above 2100: {close_odd}.
- `mine_type` is {top(x['by_type'])}. GEM's README defines only `Surface`, `Underground` and
  `Underground & Surface`; `Not found` and `Not Found` are GEM's two spellings, kept as published.
- `mining_method` is {top(x['by_method'])}. The README spells one value "Board and Pillar"; the data holds `Bord and Pillar`.
- `coal_type` is {top(x['by_coaltype'])}; `coal_grade` is {top(x['by_grade'])}.
- `gas_level_rating` is in Chinese and exists only for China: {top(x['by_gas'])}. GEM's README names the
  levels "Low-gas, High-gas, and Outburst".
- Methane: `gem_coal_mine_methane_emissions_estimate_mcm_yr` is filled on {fmt(x['ch4_n'])} rows (maximum
  {fmt(x['ch4_max'])} MCM per year). GEM says it "is based on the Model for Calculating Coal Mine Methane (MC2M)" and that for
  Chinese mines it uses a 72.8% capacity utilisation rate; the CO2e columns use GWP 82.5 (20 years) and 29.8 (100 years).
  `methane_gas_content_m3_tonne` and `methane_emissions_factor` are not defined in GEM's README.
- `iso_code` is a number (for example 156 for China, which matches the ISO 3166-1 numeric code); it is null on
  {fmt(x['iso_null'])} rows.
- Coordinates were not corrected. Non-closed rows that sit where the sign looks flipped: United States with positive longitude: {flips}; Australia with positive latitude: {flips_au}.
- Rows dropped from the published file because the source has no usable coordinate ({len(mb.dropped)} of {fmt(x['n'] + len(mb.dropped))} source rows):
{drop_lines}
- `owners_gem_entity_id` has more than one entity on {fmt(x['multi_entity'])} of {fmt(x['entity_filled'])} filled rows.
- `accuracy_rating` should read Exact or Estimated; other values: {", ".join(f"`{v}` ({n})" for v, n in x['acc_odd']) or "none"}.
- Boundaries: `coordinates_precision` is {top(bb.by_precision)}. {fmt(len(bb.unflagged))} mines in the boundaries file are
  not flagged `Y` in `has_mine_boundary_and_methane_emissions_sources_data` ({", ".join(bb.unflagged) or "none"});
  {fmt(len(bb.flag_missing))} flagged mines have no boundary features ({", ".join(bb.flag_missing) or "none"}).
  `data_source_date` is free text exactly as GEM supplies it, not a date.

## How to read it

Every query below was run against the local copy of these files before it was written down, and each
returned rows. DuckDB reads the public URLs directly.

{recipes}## How this was built

`tools/collections/build_coal_mines.py` rebuilds everything from GEM's workbook and boundaries zip. The tiles
come from a single joined Hilbert-sorted file with a `layer` column, so both layers are in one archive:

```
{cmd}
```

The workbook is {T['file']}, release date {T['release_date']}. The boundaries file is version
`{bb.version}`.
"""


def build_readme(x: dict, mb: MainBuild, bb: BoundBuild) -> str:
    return f"""Global Energy Monitor's [{T['tracker_name']}]({T['tracker_page']}), {T['release']} release,
as cloud-native files. {fmt(x['n'])} mine and project-phase rows in {fmt(x['countries'])} countries and areas
({top(x['by_status'], 3)}), and {fmt(bb.n_rows)} boundary and methane-source features for {fmt(bb.n_mines)} mines.

GEM's [{T['tracker_name']}]({T['tracker_page']}) catalogues coal mines worldwide, with an emphasis on
operating, inactive and proposed mines across every production capacity level; mines abandoned or
permanently closed since 2015 are tracked on a separate sheet, mirrored here as the `sheet` and
`mine_status` columns. GEM states no minimum capacity cutoff for mines, unlike its Global Coal Plant
Tracker, which only tracks units of 30 megawatts or more. GEM updates the tracker map and underlying
data once a year, in the second quarter of the calendar year.

- `{DATA.name}`: GeoParquet 1.1 with GEM's columns under snake_case names.
- `{BDATA.name}`: boundaries, methane sources and other mine features, joined to the mines by `gem_mine_id`.
- `{TILES.name}`: vector tiles with layers `coal-mines` and `coal-mine-boundaries`.

This catalog also mirrors the [coal terminals](../coal-terminals/README.md) that move this coal and the
[methane emitters](../methane-emitters/README.md) tracker's separate coal-mine methane estimates. GEM's
Global Coal Plant Tracker, where this coal is burned, is not a separate collection here: those units are
already the coal rows of [power plants](../../energy-transition/power-plants/README.md), from GEM's
Integrated Power release.

Licensed CC BY 4.0. Attribution: {ATTRIBUTION}. Cite as: {citation(CID)}
For join keys, quirks and tested SQL, read [AGENTS.md](AGENTS.md).

## More from GEM

- [{T['tracker_name']}]({T['tracker_page']}) — the tracker this collection mirrors.
- [Coal theme](https://globalenergymonitor.org/coal) — GEM's overview of coal mining, power, terminals and methane.
- GEM's interactive tracker map and dashboard, linked from the tracker page above (no separate stable URL).
- Summary tables: [Coal Production by Country/Area](https://docs.google.com/spreadsheets/d/16LpUIA4PpV-2a7qOHpOy9-BBSxgJ9KVOrin2ggp6B1U/edit?usp=sharing), [Coal Mine Methane Gas (CH4) Emissions by Country/Area](https://docs.google.com/spreadsheets/d/1h9k084ryShyHgDm-4jxdWOHFB0AXagKWvrm0FuYf1qA/edit?usp=sharing).
- [GEM.Wiki](https://www.gem.wiki)
- Related GEM trackers: [Global Coal Plant Tracker](https://globalenergymonitor.org/projects/global-coal-plant-tracker), mirrored in this catalog as the coal rows of [power plants](../../energy-transition/power-plants/README.md); [Global Methane Emitters Tracker](https://globalenergymonitor.org/projects/global-methane-emitters-tracker), mirrored here as [methane emitters](../methane-emitters/README.md); [Global Coal Terminals Tracker](https://globalenergymonitor.org/projects/global-coal-terminals-tracker), mirrored here as [coal terminals](../coal-terminals/README.md).
"""


KEYWORDS = [
    "coal", "coal mine", "coal mines", "Global Coal Mine Tracker", "coal mine methane", "CMM",
    "methane emissions", "metallurgical coal", "thermal coal", "coal capacity", "mine boundaries",
    "Global Energy Monitor", "GEM",
]


WEB_MAP_LINKS = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"


def patch_collection_json(x: dict, bb: BoundBuild) -> None:
    """What write_collection cannot express: asset descriptions, and the web-map-links extension that the
    rel:'pmtiles' link needs (rashid PTL-VIZ-003)."""
    path = COLL / "collection.json"
    coll = json.loads(path.read_text())
    if WEB_MAP_LINKS not in coll["stac_extensions"]:
        coll["stac_extensions"].append(WEB_MAP_LINKS)
    a = coll["assets"]
    a["data"]["description"] = (
        f"GeoParquet 1.1 table of all {fmt(x['n'])} mine rows, closed and non-closed (CRS84, WKB Point, bbox "
        "covering column, zstd, Hilbert-sorted). Use this for analysis.")
    a["boundaries"]["description"] = (
        f"GeoParquet 1.1 table of {fmt(bb.n_rows)} mine boundary polygons and methane source features for "
        f"{fmt(bb.n_mines)} mines. Joins to the mines table on `gem_mine_id`.")
    a["pmtiles"]["description"] = (
        "Vector tiles for map display with layers `coal-mines` (points) and `coal-mine-boundaries` "
        "(polygons and source points). Carries a subset of columns; query the GeoParquet for the rest.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "Preview image rendered from the default map style."
    path.write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")


THUMB_WINDOW = (-130, -48, 155, 68)


def main() -> None:
    for d in (TMP, OUT, COLL):
        d.mkdir(parents=True, exist_ok=True)
    con = connect()
    mb = build_main(con)
    bb = build_boundaries(con, mb)
    tiles = build_tiles(con)
    styles, _ctx = build_styles(con)
    x = measure(con, mb, bb)
    recipe_rows = run_recipes(con)

    main_cols = column_descriptions_main(con, mb)
    bound_cols = column_descriptions_boundaries(con, mb, bb)
    for c in main_cols + bound_cols:
        if "Source column:" not in c["description"]:
            raise SystemExit(f"column {c['name']} lacks a source column note")

    extra_assets = {
        "boundaries": {
            "href": f"./{BDATA.name}",
            "type": "application/vnd.apache.parquet",
            "title": "Coal mine boundaries and methane sources (GeoParquet)",
            "roles": ["data"],
            "file:size": BDATA.stat().st_size,
            "file:checksum": checksum(BDATA),
            "table:primary_geometry": "geometry",
            "table:row_count": bb.n_rows,
            "table:columns": bound_cols,
        }
    }

    def collection():
        write_collection(
            collection_id=CID,
            title=f"{T['tracker_name']}: coal mines and mine boundaries ({T['release']})",
            description=collection_description(x, bb),
            keywords=KEYWORDS,
            bbox=mb.bbox,
            release_date=T["release_date"],
            row_count=mb.n_rows,
            columns=main_cols,
            data_path=DATA, data_title="Coal mines (GeoParquet)",
            pmtiles_path=TILES, pmtiles_title="Coal mines and boundaries (PMTiles vector tiles)",
            styles=styles,
            extra_assets=extra_assets,
            extra_links=[
                {"rel": "related", "href": "https://globalenergymonitor.org/coal",
                 "type": "text/html", "title": "Coal theme, Global Energy Monitor"},
                {"rel": "related", "href": "https://www.gem.wiki",
                 "type": "text/html", "title": "GEM.Wiki"},
            ],
        )

    # thumbnail.py reads the collection and its default style, so write the collection once without
    # the thumbnail, render the thumbnail from the default style, then write the final collection.
    (COLL / "thumbnail.png").unlink(missing_ok=True)
    collection()
    minx, miny, maxx, maxy = THUMB_WINDOW
    run([sys.executable, ROOT / "tools" / "thumbnail.py", CID, f"--window={minx},{miny},{maxx},{maxy}",
         "--size", "1.6"])
    collection()
    patch_collection_json(x, bb)
    (COLL / "AGENTS.md").write_text(build_agents(x, mb, bb, tiles, recipe_rows))
    write_readme(CID, build_readme(x, mb, bb))

    # Report
    z = {s["z"]: s for s in tiles["stats"]["per_zoom"]}
    print("\n=== coal-mines report ===")
    print(f"rows {mb.n_rows} ({mb.n_by_sheet}); dropped {len(mb.dropped)}: {[d[0] for d in mb.dropped]}")
    print(f"bbox {mb.bbox}")
    print(f"parquet {DATA.stat().st_size:,} B; boundaries {BDATA.stat().st_size:,} B ({bb.n_rows} features)")
    print(f"pmtiles {TILES.stat().st_size:,} B; layers {list(tiles['layers'])}; zoom 0-{MAX_ZOOM}")
    for i in range(4):
        print(f"  z{i}: {z[i]['tile_count']} tiles, max {z[i]['max_bytes']:,} B, total {z[i]['total_bytes']:,} B")
    print("styles:", [s["file"] for s in styles])


if __name__ == "__main__":
    main()
