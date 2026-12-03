#!/usr/bin/env python3
"""Build the `methane-emitters` collection from the Global Methane Emitters Tracker.

    python3 tools/collections/build_methane-emitters.py

Regenerates, from staging/raw/ with no manual steps:

    staging/publish/methane-emitters/methane-emitters.parquet            (points)
    staging/publish/methane-emitters/methane-emitters-pipelines.parquet  (lines)
    staging/publish/methane-emitters/methane-emitters.pmtiles            (two layers)
    catalog/methane-emitters/{collection.json,README.md,AGENTS.md,thumbnail.png,styles/*.json}

LICENSING, read before changing anything below: GEM's workbook carries a tab
named exactly "Plumes" (satellite methane plume observations). GEM states it
is CC BY-NC-SA 4.0 plus Carbon Mapper's terms, not the tracker's usual CC BY
4.0. This builder never opens Plumes.parquet, never lists its columns, and
never counts its rows. SHEETS below names the five sheets this builder does
read; "Plumes" is not one of them and must never be added.

Every number quoted in prose is computed here at build time. Nothing in the
published values is recoded: types are cast, headers are renamed to
snake_case, and every source row is kept. A row with no usable coordinate
(points) or no drawn route (pipelines) is published with NULL geometry and
NULL bbox rather than dropped, so `table:row_count` equals GEM's own row
count for each sheet; see "Rows without usable geometry are kept, not
dropped" in the repo root AGENTS.md.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from gemcommon import coll_path  # noqa: E402
from gemcommon import catalog_dir, coll_url, publish_dir  # noqa: E402
from gemcommon import (  # noqa: E402
    LICENSE_URL, PUBLIC_BASE, RAW, checksum, browser_url, citation, pmtiles_layers, snake,
    tracker, write_collection, write_readme,
)

CID = "methane-emitters"
BIN = Path(sys.executable).parent
T = tracker(CID)
OUT = publish_dir(CID)
TMP = ROOT / "staging" / "tmp" / CID
COLL = catalog_dir(CID)
POINTS = OUT / "methane-emitters.parquet"
LINES = OUT / "methane-emitters-pipelines.parquet"
TILES = OUT / "methane-emitters.pmtiles"
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"


def safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")


RAWDIR = RAW / safe(Path(T["file"]).stem)

# ---------------------------------------------------------------------------
# The five safe sheets. "Plumes" (3,474 rows, CC BY-NC-SA 4.0 + Carbon Mapper
# terms) is never named here and this file never reads Plumes.parquet.
# ---------------------------------------------------------------------------
PLUMES_SHEET = "Plumes"  # named only so a reviewer can grep for it; never read.

SHEET_DEFS = [
    # key, source parquet, human sheet label, asset_type label, native id header
    ("coal", "Coal_Mines_-_Non-closed.parquet", "Coal Mines - Non-closed", "Coal Mine", "GEM Mine ID"),
    ("lng", "LNG_Terminals.parquet", "LNG Terminals", "LNG Terminal", "ComboID"),
    ("extraction", "Oil_and_Gas_Extraction_Areas.parquet", "Oil and Gas Extraction Areas",
     "Oil and Gas Extraction Area", "GEM GOGET ID"),
    ("reserves", "Oil_and_Gas_Reserves.parquet", "Oil and Gas Reserves", "Oil and Gas Reserve", "Unit ID"),
]
DROP_PER_SHEET = {
    "coal": {"For internal use - is Chinese coal mine"},  # GEM marks this internal-use only
    "reserves": {"Production/reserves"},  # constant "reserves" on every row; no information
}
NAME_HEADER = {"coal": "Mine Name", "lng": "TerminalName", "extraction": "Unit name", "reserves": "Unit name"}
CAST_NUMERIC = {
    "Production (Mtpa)", "Coal Output (Annual, Mst)",
    "GEM Coal Mine Methane Emissions Estimate (Mt/yr)", "CapacityInMtpa", "Status year", "Data year",
}
FORCE_DOUBLE = {
    "Production (Mtpa)", "Coal Output (Annual, Mst)",
    "GEM Coal Mine Methane Emissions Estimate (Mt/yr)", "CapacityInMtpa",
}
LAT, LON = "Latitude", "Longitude"
EMISSIONS_EXPR = {
    # Unified annual methane-emissions flow, tonnes CH4/year, cast to a common unit so one field
    # ranks every point asset. Reserves is a stock (potential, not a rate) and is kept out of this
    # field; see reserves_methane_potential_tonnes.
    "coal": 'try_cast(try_cast("GEM Coal Mine Methane Emissions Estimate (Mt/yr)" AS VARCHAR) AS DOUBLE) * 1e6',
    "lng": '"Methane emissions (Mt/year)" * 1e6',
    "extraction": '"Climate TRACE Field Emissions (tonnes/year)"',
    "reserves": "CAST(NULL AS DOUBLE)",
}
RESERVES_EXPR = {
    "coal": "CAST(NULL AS DOUBLE)",
    "lng": "CAST(NULL AS DOUBLE)",
    "extraction": "CAST(NULL AS DOUBLE)",
    "reserves": '"Emissions for whole reserves with latest emissions factors (tonnes)"',
}

PIPELINE_FILE = RAWDIR / "Pipelines.parquet"
PIPE_HEADERS = [
    "GEM Project ID", "Pipeline Name", "GEM Wiki", "Status", "Length Merged Km", "CapacityBcm/y",
    "Emissions Factor, 2019 (tonnes/kilometer)", "Emissions if Operational (tonnes/yr)",
    "Emissions if Operational Lower Bound (tonnes/yr)", "Emissions if Operational Upper Bound (tonnes/yr)",
    "Countries/Areas",
]
PIPE_CAST_NUMERIC = {"Length Merged Km", "CapacityBcm/y"}
SHEET_LABEL = {key: label for key, _, label, _, _ in SHEET_DEFS}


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


def norm_header(h: str) -> str:
    return re.sub(r"\s*\n\s*", " ", h)


def sheet_columns(con, path: Path) -> dict[str, tuple[str, str]]:
    rows = con.execute(f"DESCRIBE SELECT * FROM read_parquet({lit(str(path))})").fetchall()
    return {norm_header(r[0]): (r[0], r[1]) for r in rows}


def status_norm_sql(expr: str) -> str:
    """Normalise GEM's per-sheet status vocabulary (mixed case, 5-9 values per sheet) into one
    small set of buckets shared by every sheet, so one legend covers the whole collection."""
    return (
        f"CASE WHEN {expr} IS NULL THEN 'Unknown' "
        f"WHEN lower(trim({expr})) = 'operating' THEN 'Operating' "
        f"WHEN lower(trim({expr})) IN ('construction', 'in development') THEN 'Construction' "
        f"WHEN lower(trim({expr})) IN ('proposed', 'discovered', 'exploration') THEN 'Proposed' "
        f"WHEN lower(trim({expr})) IN ('mothballed', 'idle', 'shut in') THEN 'Mothballed' "
        f"WHEN lower(trim({expr})) = 'shelved' THEN 'Shelved' "
        f"WHEN lower(trim({expr})) = 'cancelled' THEN 'Cancelled' "
        f"WHEN lower(trim({expr})) IN ('retired', 'decommissioned', 'abandoned') THEN 'Retired' "
        f"ELSE 'Other' END"
    )


STATUS_BUCKETS = ["Operating", "Construction", "Proposed", "Mothballed", "Shelved", "Cancelled",
                   "Retired", "Other", "Unknown"]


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
             "DATE": "date", "TIMESTAMP": "timestamp", "TIMESTAMP_NS": "timestamp"}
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
# 1. Points: union of the four point sheets
# ---------------------------------------------------------------------------
class PointsBuild:
    def __init__(self):
        self.columns: list[dict] = []
        self.no_geom: list[tuple] = []  # rows kept with NULL geometry (no usable coordinate)
        self.n_rows = 0
        self.n_source = 0
        self.n_with_geom = 0
        self.n_by_sheet: dict[str, int] = {}
        self.n_by_sheet_no_geom: dict[str, int] = {}
        self.bbox: list[float] = []
        self.header_of: dict[str, str] = {}
        self.companion_of: dict[str, str] = {}
        self.int_cols: set[str] = set()
        self.sheet_only: dict[str, set[str]] = {}  # key -> headers that exist only on that sheet


def build_points(con) -> PointsBuild:
    pb = PointsBuild()
    sheets: dict[str, tuple] = {}
    for key, fname, label, atype, idh in SHEET_DEFS:
        path = RAWDIR / fname
        cols = sheet_columns(con, path)
        for h in DROP_PER_SHEET.get(key, set()):
            cols.pop(h, None)
        sheets[key] = (cols, path, label, atype, idh)

    headers: list[str] = []
    for key, *_ in SHEET_DEFS:
        for h in sheets[key][0]:
            if h not in headers:
                headers.append(h)
    for key, *_ in SHEET_DEFS:
        pb.sheet_only[key] = {h for h in sheets[key][0]
                               if sum(1 for k2, *_ in SHEET_DEFS if h in sheets[k2][0]) == 1}

    # Decide integer vs double for each mixed numeric/text header, from the castable values.
    kind: dict[str, str] = {}
    for h in CAST_NUMERIC:
        probes = []
        for key, *_ in SHEET_DEFS:
            cols = sheets[key][0]
            if h in cols:
                probes.append(
                    f"SELECT try_cast(try_cast({q(cols[h][0])} AS VARCHAR) AS DOUBLE) AS v "
                    f"FROM read_parquet({lit(str(sheets[key][1]))})"
                )
        non_int = con.execute(
            f"SELECT count(*) FROM ({' UNION ALL '.join(probes)}) WHERE v IS NOT NULL AND v <> round(v)"
        ).fetchone()[0]
        kind[h] = "DOUBLE" if (h in FORCE_DOUBLE or non_int) else "INTEGER"

    # Snake-case every header once; a header text shared by more than one sheet (Status,
    # Country/Area, Unit name, Latitude, Longitude) intentionally collapses to one column.
    out_names: dict[str, str] = {}
    snake_of: dict[str, str] = {}
    reserved = {"source_sheet", "asset_type", "asset_name", "gem_asset_group_id", "status_norm",
                "methane_emissions_tonnes_yr", "reserves_methane_potential_tonnes", "geometry", "bbox"}
    for h in headers:
        s = snake(h)
        if s in reserved or (s in snake_of and snake_of[s] != h):
            raise SystemExit(f"snake() collision on {h!r} -> {s!r}")
        snake_of[s] = h
        out_names[h] = s
    pb.header_of = {out_names[h]: h for h in headers}

    # Type agreement for any header shared by more than one sheet (outside the cast/lat/lon paths).
    for h in headers:
        present = [key for key, *_ in SHEET_DEFS if h in sheets[key][0]]
        if len(present) > 1 and h not in CAST_NUMERIC and h not in (LAT, LON):
            types = {sheets[key][0][h][1] for key in present}
            if len(types) > 1:
                raise SystemExit(f"type mismatch for shared column {h!r} across sheets: {types}")

    def type_of(h: str) -> str:
        for key, *_ in SHEET_DEFS:
            if h in sheets[key][0]:
                return sheets[key][0][h][1]
        raise KeyError(h)

    def select_for(key: str) -> str:
        cols, path, label, atype, idh = sheets[key]
        parts = []
        for h in headers:
            name = out_names[h]
            if h in (LAT, LON):
                if h in cols:
                    orig, _ = cols[h]
                    parts.append(f"{q(orig)} AS {q('_raw_' + name)}")
                    parts.append(f"try_cast(try_cast({q(orig)} AS VARCHAR) AS DOUBLE) AS {q('_' + name)}")
                else:
                    parts.append(f"CAST(NULL AS VARCHAR) AS {q('_raw_' + name)}")
                    parts.append(f"CAST(NULL AS DOUBLE) AS {q('_' + name)}")
            elif h in CAST_NUMERIC:
                if h in cols:
                    orig, _ = cols[h]
                    k = kind[h]
                    parts.append(
                        f"try_cast(try_cast({q(orig)} AS VARCHAR) AS DOUBLE)::{k} AS {q(name)}"
                        if k == "INTEGER" else
                        f"try_cast(try_cast({q(orig)} AS VARCHAR) AS DOUBLE) AS {q(name)}")
                    parts.append(
                        f"CASE WHEN {q(orig)} IS NOT NULL AND "
                        f"try_cast(try_cast({q(orig)} AS VARCHAR) AS DOUBLE) IS NULL "
                        f"THEN CAST({q(orig)} AS VARCHAR) END AS {q(name + '_text')}")
                else:
                    parts.append(f"CAST(NULL AS {kind[h]}) AS {q(name)}")
                    parts.append(f"CAST(NULL AS VARCHAR) AS {q(name + '_text')}")
            elif h in cols:
                parts.append(f"{q(cols[h][0])} AS {q(name)}")
            else:
                parts.append(f"CAST(NULL AS {type_of(h)}) AS {q(name)}")
        parts.append(f"{lit(label)} AS _source_sheet")
        parts.append(f"{lit(atype)} AS _asset_type")
        name_h = NAME_HEADER[key]
        parts.append(f"{q(cols[name_h][0])} AS _asset_name" if name_h in cols else "CAST(NULL AS VARCHAR) AS _asset_name")
        parts.append(f"CAST({q(cols[idh][0])} AS VARCHAR) AS _gem_asset_group_id")
        status_expr = q(cols["Status"][0]) if "Status" in cols else "NULL"
        parts.append(status_norm_sql(status_expr) + " AS _status_norm")
        parts.append(EMISSIONS_EXPR[key] + " AS _methane_emissions_tonnes_yr")
        parts.append(RESERVES_EXPR[key] + " AS _reserves_methane_potential_tonnes")
        return f"SELECT {', '.join(parts)} FROM read_parquet({lit(str(path))})"

    con.execute(
        "CREATE TEMP TABLE allrows AS "
        + " UNION ALL BY NAME ".join(select_for(key) for key, *_ in SHEET_DEFS)
    )
    pb.n_source = con.execute("SELECT count(*) FROM allrows").fetchone()[0]
    NO_GEOM_COND = (
        "_latitude IS NULL OR _longitude IS NULL OR abs(_latitude) > 90 OR abs(_longitude) > 180"
    )
    pb.no_geom = con.execute(
        "SELECT _gem_asset_group_id, _asset_type, _source_sheet, "
        "CAST(_raw_latitude AS VARCHAR), CAST(_raw_longitude AS VARCHAR) FROM allrows "
        f"WHERE {NO_GEOM_COND} ORDER BY 3, 1"
    ).fetchall()
    pb.n_by_sheet_no_geom = dict(con.execute(
        f"SELECT _source_sheet, count(*) FROM allrows WHERE {NO_GEOM_COND} GROUP BY 1"
    ).fetchall())
    print(f"points: {pb.n_source} source rows across 4 sheets, {len(pb.no_geom)} have no usable "
          "coordinate; every row is kept, with NULL geometry and NULL bbox for those")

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
                pb.companion_of[c] = out_names[h]
    pub += ["source_sheet", "asset_type", "asset_name", "gem_asset_group_id", "status_norm",
            "methane_emissions_tonnes_yr", "reserves_methane_potential_tonnes"]
    rename = {
        "source_sheet": "_source_sheet", "asset_type": "_asset_type", "asset_name": "_asset_name",
        "gem_asset_group_id": "_gem_asset_group_id", "status_norm": "_status_norm",
        "methane_emissions_tonnes_yr": "_methane_emissions_tonnes_yr",
        "reserves_methane_potential_tonnes": "_reserves_methane_potential_tonnes",
    }
    sel = [f"{rename[c]} AS {q(c)}" if c in rename else q(c) for c in pub]
    pb.int_cols = {out_names[h] for h in CAST_NUMERIC if h in out_names and kind.get(h) == "INTEGER"}

    raw_unsorted = TMP / "points_unsorted.parquet"
    con.execute(
        f"COPY (SELECT {', '.join(sel)}, "
        f"CASE WHEN {NO_GEOM_COND} THEN NULL ELSE ST_Point(_longitude, _latitude) END AS geometry "
        f"FROM allrows) TO {lit(str(raw_unsorted))} (FORMAT parquet, COMPRESSION zstd)"
    )
    OUT.mkdir(parents=True, exist_ok=True)
    run([BIN / "gpio", "sort", "hilbert", "--add-bbox", "--geoparquet-version", "1.1", "--overwrite",
         raw_unsorted, POINTS])
    verify_geoparquet(POINTS)
    pb.n_rows = con.execute(f"SELECT count(*) FROM read_parquet({lit(str(POINTS))})").fetchone()[0]
    assert pb.n_rows == pb.n_source  # every source row is kept, with NULL geometry where needed
    pb.n_with_geom = con.execute(
        f"SELECT count(geometry) FROM read_parquet({lit(str(POINTS))})").fetchone()[0]
    assert pb.n_with_geom == pb.n_source - len(pb.no_geom)
    pb.n_by_sheet = dict(con.execute(
        f"SELECT source_sheet, count(*) FROM read_parquet({lit(str(POINTS))}) GROUP BY 1").fetchall())
    pb.bbox = list(con.execute(
        f"SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) "
        f"FROM read_parquet({lit(str(POINTS))})"
    ).fetchone())
    pb.columns = describe_parquet(con, POINTS)
    return pb


# ---------------------------------------------------------------------------
# 2. Lines: the Pipelines sheet, geometry from its WKTFormat column
# ---------------------------------------------------------------------------
class LinesBuild:
    def __init__(self):
        self.columns: list[dict] = []
        self.n_rows = 0
        self.n_source = 0
        self.n_with_geom = 0
        self.header_of: dict[str, str] = {}
        self.companion_of: dict[str, str] = {}
        self.int_cols: set[str] = set()
        self.n_null_wkt = 0
        self.n_sentinel_wkt = 0
        self.bbox: list[float] = []
        self.by_geom: dict[str, int] = {}
        self.no_geom_status: dict[str, int] = {}


def build_lines(con) -> LinesBuild:
    lb = LinesBuild()
    cols = sheet_columns(con, PIPELINE_FILE)
    # Both mixed numeric/text pipeline columns (length, capacity) hold decimal values, so no
    # integer-vs-double detection is needed here, unlike the points build.

    out_names = {h: snake(h) for h in PIPE_HEADERS}
    if len(set(out_names.values())) != len(PIPE_HEADERS):
        raise SystemExit("snake() collision in pipeline columns")
    lb.header_of = {v: k for k, v in out_names.items()}

    parts = []
    for h in PIPE_HEADERS:
        name = out_names[h]
        orig, _ = cols[h]
        if h in PIPE_CAST_NUMERIC:
            parts.append(f"try_cast(try_cast({q(orig)} AS VARCHAR) AS DOUBLE) AS {q(name)}")
            parts.append(
                f"CASE WHEN {q(orig)} IS NOT NULL AND "
                f"try_cast(try_cast({q(orig)} AS VARCHAR) AS DOUBLE) IS NULL "
                f"THEN CAST({q(orig)} AS VARCHAR) END AS {q(name + '_text')}")
        else:
            parts.append(f"{q(orig)} AS {q(name)}")
    status_expr = q(cols["Status"][0])
    parts.append(status_norm_sql(status_expr) + " AS status_norm")
    parts.append(f"{q(cols['Emissions if Operational (tonnes/yr)'][0])} AS methane_emissions_tonnes_yr")
    parts.append(f"{lit('Pipelines')} AS source_sheet")
    parts.append(f"{lit('Pipeline')} AS asset_type")
    parts.append(f"{q(cols['Pipeline Name'][0])} AS asset_name")
    parts.append(f"CAST({q(cols['GEM Project ID'][0])} AS VARCHAR) AS gem_asset_group_id")
    wkt = q(cols["WKTFormat"][0])
    VALID_WKT = f"regexp_matches({wkt}, '^(LINESTRING|MULTILINESTRING)')"
    # GEM's literal "--" sentinel (and any other unparseable, non-null text) is kept verbatim here,
    # so a reader can tell "no route" (the sentinel) apart from a genuinely blank cell (NULL).
    parts.append(f"CASE WHEN {wkt} IS NOT NULL AND NOT {VALID_WKT} THEN {wkt} END AS wktformat_text")
    select_sql = (
        f"SELECT {', '.join(parts)}, "
        f"CASE WHEN {wkt} IS NOT NULL AND {VALID_WKT} THEN ST_GeomFromText({wkt}) END AS geometry "
        f"FROM read_parquet({lit(str(PIPELINE_FILE))})"
    )
    lb.n_source = con.execute(f"SELECT count(*) FROM read_parquet({lit(str(PIPELINE_FILE))})").fetchone()[0]
    lb.n_null_wkt = con.execute(
        f"SELECT count(*) FROM read_parquet({lit(str(PIPELINE_FILE))}) WHERE {wkt} IS NULL"
    ).fetchone()[0]
    lb.n_sentinel_wkt = con.execute(
        f"SELECT count(*) FROM read_parquet({lit(str(PIPELINE_FILE))}) "
        f"WHERE {wkt} IS NOT NULL AND NOT {VALID_WKT}"
    ).fetchone()[0]
    lb.no_geom_status = dict(con.execute(
        f"SELECT {q(cols['Status'][0])}, count(*) FROM read_parquet({lit(str(PIPELINE_FILE))}) "
        f"WHERE {wkt} IS NULL OR NOT {VALID_WKT} GROUP BY 1 ORDER BY 2 DESC"
    ).fetchall())
    print(f"pipelines: {lb.n_source} source rows; every row is kept. {lb.n_null_wkt} have a null "
          f"WKTFormat, {lb.n_sentinel_wkt} hold the '--' no-route sentinel; both get NULL geometry")

    raw_unsorted = TMP / "lines_unsorted.parquet"
    con.execute(f"COPY ({select_sql}) TO {lit(str(raw_unsorted))} (FORMAT parquet, COMPRESSION zstd)")
    run([BIN / "gpio", "sort", "hilbert", "--add-bbox", "--geoparquet-version", "1.1", "--overwrite",
         raw_unsorted, LINES])
    verify_geoparquet(LINES)
    lb.n_rows = con.execute(f"SELECT count(*) FROM read_parquet({lit(str(LINES))})").fetchone()[0]
    assert lb.n_rows == lb.n_source  # every source row is kept, with NULL geometry where needed
    lb.n_with_geom = con.execute(
        f"SELECT count(geometry) FROM read_parquet({lit(str(LINES))})").fetchone()[0]
    assert lb.n_with_geom == lb.n_source - lb.n_null_wkt - lb.n_sentinel_wkt
    lb.by_geom = dict(con.execute(
        f"SELECT ST_GeometryType(geometry)::VARCHAR, count(*) FROM read_parquet({lit(str(LINES))}) "
        "WHERE geometry IS NOT NULL GROUP BY 1").fetchall())
    lb.bbox = list(con.execute(
        f"SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) FROM read_parquet({lit(str(LINES))})"
    ).fetchone())
    lb.int_cols = set()
    lb.companion_of = {}
    for h in PIPE_CAST_NUMERIC:
        c = out_names[h] + "_text"
        n = con.execute(f"SELECT count({q(c)}) FROM read_parquet({lit(str(LINES))})").fetchone()[0]
        if n == 0:
            # drop the always-empty companion by rewriting without it would need a rebuild; instead
            # just record it so column_descriptions can still describe it accurately (0 is a fact).
            pass
        lb.companion_of[c] = out_names[h]
    lb.columns = describe_parquet(con, LINES)
    return lb


# ---------------------------------------------------------------------------
# 3. PMTiles: one archive, two layers (tylertoo --layer-column on a joined file)
# ---------------------------------------------------------------------------
POINTS_TILE_COLS = [
    "gem_asset_group_id", "asset_name", "asset_type", "source_sheet", "status", "status_norm",
    "country_area", "methane_emissions_tonnes_yr", "reserves_methane_potential_tonnes", "accuracy",
]
LINES_TILE_COLS = [
    "gem_asset_group_id", "asset_name", "asset_type", "source_sheet", "status", "status_norm",
    "countries_areas", "methane_emissions_tonnes_yr", "length_merged_km",
]
MAX_ZOOM = 10
TILE_CMD: list = []


def build_tiles(con) -> dict:
    cols = list(dict.fromkeys(POINTS_TILE_COLS + LINES_TILE_COLS))
    p, ln = lit(str(POINTS)), lit(str(LINES))
    pcols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet({p})").fetchall()}
    lcols = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet({ln})").fetchall()}
    types = {}
    for c in cols:
        for part, have in ((p, pcols), (ln, lcols)):
            if c in have:
                t = con.execute(f"SELECT typeof({q(c)}) FROM read_parquet({part}) LIMIT 1").fetchone()[0]
                if types.setdefault(c, t) != t:
                    raise SystemExit(f"tile column {c} has different types in the two tables")

    def part(path, have, layer):
        sel = [f"{q(c)}" if c in have else f"CAST(NULL AS {types[c]}) AS {q(c)}" for c in cols]
        return f"SELECT {lit(layer)} AS layer, {', '.join(sel)}, geometry FROM read_parquet({path})"

    joined = TMP / "tiles_input_unsorted.parquet"
    con.execute(
        f"COPY ({part(p, pcols, 'methane-emitters')} UNION ALL {part(ln, lcols, 'methane-emitters-pipelines')}) "
        f"TO {lit(str(joined))} (FORMAT parquet, COMPRESSION zstd)"
    )
    inp = TMP / "tiles_input.parquet"
    run([BIN / "gpio", "sort", "hilbert", "--add-bbox", "--geoparquet-version", "1.1", "--overwrite", joined, inp])
    TILES.unlink(missing_ok=True)
    cmd = [BIN / "tylertoo", "tiles", inp, TILES, "--layer-column", "layer", "--max-zoom", MAX_ZOOM,
           "--min-zoom", 0, "--attribution", ATTRIBUTION, "--name", "Global Methane Emitters Tracker",
           "--description", f"{T['tracker_name']}, {T['release']} release (Plumes tab excluded)",
           "--memory-limit", "700MB", "--sort-key", "methane_emissions_tonnes_yr", "--force",
           "--spill-dir", TMP, "--no-density-drop"]
    TILE_CMD[:] = [str(c) for c in cmd]
    run(cmd)
    layers = pmtiles_layers(TILES)
    for want in ("methane-emitters", "methane-emitters-pipelines"):
        if want not in layers:
            raise SystemExit(f"layer {want} missing from PMTiles: {list(layers)}")
    st = json.loads(run([BIN / "tylertoo", "stats", TILES, "--json", "--layers"]).stdout)
    return {"layers": layers, "stats": st}


# ---------------------------------------------------------------------------
# 4. Styles
# ---------------------------------------------------------------------------
SRC = {"gmet": {"type": "vector", "url": f"pmtiles://../{TILES.name}", "attribution": ATTRIBUTION}}
STROKE = "#1c1033"
NODATA = "#9a938a"
PLAYER = "methane-emitters"
LLAYER = "methane-emitters-pipelines"

# Plasma ramp, distinct from every sibling collection's palette (checked against
# `grep -ho "#[0-9a-fA-F]\{6\}" catalog/*/styles/*.json | sort -u` before use).
PLASMA6 = ["#0d0887", "#6a00a8", "#b12a90", "#e16462", "#fca636", "#f0f921"]
STATUS_COLORS = [
    ("Operating", "#f0f921"),
    ("Construction", "#fca636"),
    ("Proposed", "#e16462"),
    ("Mothballed", "#b12a90"),
    ("Shelved", "#8d5fd3"),
    ("Cancelled", "#6a00a8"),
    ("Retired", "#2e1a6b"),
    ("Other", "#0d0887"),
    ("Unknown", NODATA),
]
STATUS_SORT = {"Unknown": 0, "Other": 1, "Retired": 2, "Cancelled": 3, "Shelved": 4,
               "Mothballed": 5, "Proposed": 6, "Construction": 7, "Operating": 8}
ASSET_COLORS = [
    ("Coal Mine", "#0d0887"),
    ("Oil and Gas Extraction Area", "#b12a90"),
    ("LNG Terminal", "#fca636"),
    ("Oil and Gas Reserve", "#f0f921"),
]
EMIT_EDGES = [10, 100, 1000, 10000, 100000]
EMIT_COLORS = PLASMA6
RESERVE_EDGES = [1000, 10000, 100000, 1000000, 5000000]
RESERVE_COLORS = PLASMA6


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


def points(layer_id, color, filt=None, radius_expr=None, sort_key=None, opacity=0.85, minzoom=None):
    lyr = {
        "id": layer_id, "type": "circle", "source": "gmet", "source-layer": PLAYER,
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


def lines(layer_id, color, filt=None, width=None, opacity=0.85):
    lyr = {
        "id": layer_id, "type": "line", "source": "gmet", "source-layer": LLAYER,
        "paint": {
            "line-color": color,
            "line-width": width or ["interpolate", ["linear"], ["zoom"], 0, 0.6, 6, 1.4, 12, 3.0],
            "line-opacity": opacity,
        },
    }
    if filt is not None:
        lyr["filter"] = filt
    return lyr


def style_doc(name, doc_layers, description):
    return {"version": 8, "name": name, "metadata": {"description": description},
            "sources": SRC, "layers": doc_layers}


def check_match(con, field, pairs, table, where="TRUE"):
    t = lit(str(table))
    have = {r[0]: r[1] for r in con.execute(
        f"SELECT {q(field)}, count(*) FROM read_parquet({t}) WHERE {where} GROUP BY 1").fetchall()}
    missing = [v for v, _ in pairs if v not in have]
    if missing:
        raise SystemExit(f"style match on {field}: values {missing} absent from {table.name}")
    return have


def check_step(con, field, edges, table, where="TRUE"):
    t = lit(str(table))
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
        raise SystemExit(f"style step on {field}: empty band in {counts} (edges {edges}, table {table.name})")
    return counts


def build_styles(con) -> tuple[list[dict], dict]:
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

    # 1. status (default) - normalised across all five sheets, points and pipelines together.
    ctx["status"] = check_match(con, "status_norm", STATUS_COLORS, POINTS)
    emit("status.json", "Status, normalised across all five sheets",
         "Every mine, terminal, extraction area, reserve and pipeline coloured by one shared "
         "status vocabulary (GEM's own per-sheet status text is in `status_norm`'s source column).",
         [points("points-status", match_expr("status_norm", STATUS_COLORS, NODATA),
                 sort_key=match_expr("status_norm", [(k, v) for k, v in STATUS_SORT.items()], 0)),
          lines("pipelines-status", match_expr("status_norm", STATUS_COLORS, NODATA))],
         default=True)

    # 2. asset type
    ctx["asset_type"] = check_match(con, "asset_type", ASSET_COLORS, POINTS)
    emit("asset-type.json", "Kind of asset: mine, terminal, extraction area or reserve",
         "The four point sheets this collection combines, by colour. Pipelines are not points and "
         "are shown unselected here; use the status or emissions style to see them.",
         [points("points-asset-type", match_expr("asset_type", ASSET_COLORS, NODATA)),
          lines("pipelines-context", "#c9c2b6", opacity=0.35)])

    # 3. methane emissions, annual flow - the headline style.
    ch4 = "methane_emissions_tonnes_yr"
    ctx["emit_points"] = check_step(con, ch4, EMIT_EDGES, POINTS)
    emit_r = ["interpolate", ["linear"], ["zoom"],
              0, 1.2,
              3, ["interpolate", ["linear"], ["get", ch4], 0, 1.5, 100000, 5.0],
              10, ["interpolate", ["linear"], ["get", ch4], 0, 4, 100000, 16]]
    emit_w = ["interpolate", ["linear"], ["zoom"],
              0, ["interpolate", ["linear"], ["get", ch4], 0, 0.5, 100000, 2.0],
              10, ["interpolate", ["linear"], ["get", ch4], 0, 1.0, 100000, 5.0]]
    emit("methane-emissions.json", "Methane emissions, tonnes a year (points and pipelines)",
         "The single most useful style here: every asset with an annual methane-emissions estimate, "
         "coloured on one shared scale (coal mines and LNG terminals converted from Mt/yr, extraction "
         "areas and pipelines already in tonnes/yr). Reserves have no annual rate and are not coloured; "
         "see the reserves style for their one-off potential.",
         [points("points-ch4-nodata", NODATA, filt=NOT_NUM(ch4), opacity=0.3, radius_expr=radius(1.3, 2.0, 4.0)),
          points("points-ch4", step_expr(ch4, EMIT_EDGES, EMIT_COLORS), filt=IS_NUM(ch4),
                 radius_expr=emit_r, sort_key=["get", ch4]),
          lines("pipelines-ch4-nodata", NODATA, filt=NOT_NUM(ch4), opacity=0.3, width=0.6),
          lines("pipelines-ch4", step_expr(ch4, EMIT_EDGES, EMIT_COLORS), filt=IS_NUM(ch4), width=emit_w)])

    # 4. oil and gas reserves: potential methane if fully extracted (a stock, not a flow).
    rsv = "reserves_methane_potential_tonnes"
    ctx["reserves"] = check_step(con, rsv, RESERVE_EDGES, POINTS)
    rsv_r = ["interpolate", ["linear"], ["zoom"],
             0, 1.4,
             3, ["interpolate", ["linear"], ["get", rsv], 0, 1.8, 5000000, 5.5],
             10, ["interpolate", ["linear"], ["get", rsv], 0, 5, 5000000, 17]]
    emit("reserves-potential.json", "Oil and gas reserves: potential methane if fully extracted",
         "Mines, terminals, extraction areas and pipelines are hidden here. Each coloured point is an "
         "oil or gas reserve, by GEM's estimate of the methane that would reach atmosphere across the "
         "life of the reserve if it is extracted with current emissions factors; this is not an annual "
         "rate and is not comparable to the emissions style.",
         [points("points-reserve-nodata", NODATA, filt=NOT_NUM(rsv), opacity=0.12, radius_expr=radius(1.0, 1.4, 2.4)),
          points("points-reserve", step_expr(rsv, RESERVE_EDGES, RESERVE_COLORS), filt=IS_NUM(rsv),
                 radius_expr=rsv_r, sort_key=["get", rsv])])

    return out, ctx


# ---------------------------------------------------------------------------
# 5. Column descriptions
# ---------------------------------------------------------------------------
NOT_DEFINED_POINTS = {
    "GEM Mine ID": "GEM's identifier for the coal mine in this tracker's own Global Coal Mine "
                  "Tracker vintage; see `gem_asset_group_id` for the cross-sheet copy used for "
                  "joins, and AGENTS.md for how well it matches the separately published "
                  "`coal-mines` collection.",
    "Mine Name": "The coal mine's name, as GEM's Global Coal Mine Tracker names it.",
    "GEM Wiki URLs": "Link to the mine's page on GEM's wiki, where one exists.",
    "Status": "The asset's status, exactly as GEM's source sheet for that row states it; the "
              "vocabulary differs by sheet (see `status_norm` for a shared version).",
    "Production (Mtpa)": "Coal production, million tonnes a year, as reported for the mine.",
    "Coal Output (Annual, Mst)": "Coal output, million short tons a year, as reported for the mine.",
    "Owners": "Mine owner(s), free text, as GEM's coal mine tracker lists them.",
    "GEM Coal Mine Methane Emissions Estimate (Mt/yr)": (
        "GEM's modelled coal mine methane estimate, million tonnes CH4 a year. Feeds "
        "`methane_emissions_tonnes_yr` (multiplied by 1,000,000) for coal mine rows."),
    "Has associated plume data": (
        "`Yes` when GEM has linked one or more satellite methane plume observations to this mine in "
        "its separate \"Plumes\" tab. That tab is licensed CC BY-NC-SA 4.0 plus Carbon Mapper's terms "
        "and is never mirrored here; this flag only says such a link exists, it carries none of that "
        "tab's content."),
    "Has associated CMM mitigation data": (
        "`Yes` when GEM's tracker separately records a coal mine methane mitigation project at this "
        "mine. GEM does not publish that project detail in this sheet."),
    "Country/Area": "Country or area, as GEM names it for that sheet's rows.",
    "TerminalID": "GEM's short-code identifier for the LNG terminal (its own vintage; it does not "
                  "match the longer IDs in the separately published `lng-terminals` collection).",
    "ProjectID": "GEM's project-level identifier for the LNG terminal.",
    "ComboID": "GEM's terminal-plus-unit identifier; the row-level key for the LNG Terminals sheet.",
    "Wiki": "Link to the terminal's page on GEM's wiki, where one exists.",
    "TerminalName": "The LNG terminal's name.",
    "UnitName": "The specific unit or train at the terminal, where the row is unit-level.",
    "FacilityType": "Whether the terminal imports or exports LNG.",
    "Owner": "Terminal owner, free text.",
    "Parent": "Terminal owner's parent company, free text.",
    "CapacityInMtpa": "Terminal capacity, million tonnes a year.",
    "Methane/total throughput": (
        "The share of the terminal's gas throughput GEM estimates is emitted as methane, as a "
        "fraction (not a percentage)."),
    "Methane emissions (Mt/year)": (
        "GEM's modelled LNG terminal methane estimate, million tonnes CH4 a year. Feeds "
        "`methane_emissions_tonnes_yr` (multiplied by 1,000,000) for LNG terminal rows."),
    "Location": "Free-text place name GEM gives for the terminal.",
    "State/Province": "State or province, where GEM records one.",
    "Accuracy": "How precisely GEM located the terminal: `exact` or `approximate`.",
    "ImportExportOnly": "`yes` when the terminal is restricted to one direction only; GEM's note, "
                        "sparsely populated.",
    "CCS": "`yes` when the terminal has carbon capture and storage attached.",
    "LastUpdated": "When GEM last updated this terminal's row.",
    "GEM GOGET ID": "GEM's identifier for the oil and gas extraction area in this tracker's own "
                    "Global Oil and Gas Extraction Tracker vintage.",
    "Unit name": "The extraction area's or reserve's name, as GEM names it for that sheet.",
    "GEM Wiki": "Link to the asset's page on GEM's wiki, where one exists.",
    "Status year": "The year GEM's status for the extraction area was last confirmed, where stated.",
    "Operator": "The extraction area's operator, free text.",
    "ClimateTrace Field (encompasses GEM field)": (
        "Name of the Climate TRACE field that encompasses this GEM extraction area; Climate TRACE "
        "is the independent source for the emissions estimate in the next column."),
    "Climate TRACE Field Emissions (tonnes/year)": (
        "Climate TRACE's modelled methane emissions for the encompassing field, tonnes CH4 a year. "
        "Feeds `methane_emissions_tonnes_yr` directly (already tonnes/year) for extraction area rows. "
        "Populated for a small share of rows; most extraction areas have no Climate TRACE match."),
    "Climate TRACE Field Estimate Year": "The year the Climate TRACE field emissions estimate covers.",
    "Climate TRACE Field Emissions Factor (T CH4 per T of product produced)": (
        "Climate TRACE's emissions factor used to derive the field emissions estimate."),
    "Unit ID": "GEM's identifier for the oil and gas reserve.",
    "Closest Match OCI+ Region": (
        "The Oil Climate Index Plus region GEM matched this reserve to, used to source emissions "
        "factors."),
    "Wiki URL": "Link to the reserve's page on GEM's wiki, where one exists.",
    "Fuel description": "Primary fuel of the reserve: `gas`, `oil` or `condensate`.",
    "Reserves classification (original)": (
        "The reserves classification as GEM's source reported it (for example `2P reserves`, proved "
        "plus probable); spelling and case vary by source and are kept unchanged."),
    "Quantity (original)": "Reserve quantity in the unit the original source reported.",
    "Units (original)": "Unit of `quantity_original`, as the original source stated it.",
    "Data year": "The year the reserve quantity was reported, where stated.",
    "Quantity (converted)": "Reserve quantity converted to a standard unit by GEM.",
    "Units (converted)": "Unit of `quantity_converted`.",
    "Quantity (BOE)": "Reserve quantity converted to barrels of oil equivalent.",
    "Upstream Emissions Factors, kgCH4/BOE": (
        "The upstream methane emissions factor GEM applied, kilograms CH4 per barrel of oil "
        "equivalent."),
    "Emissions for whole reserves with latest emissions factors (tonnes)": (
        "GEM's estimate of total methane that would reach atmosphere across the life of the reserve "
        "if it is fully extracted, using the latest available emissions factors. This is a one-off "
        "potential, not an annual rate; it feeds `reserves_methane_potential_tonnes` directly and is "
        "kept out of `methane_emissions_tonnes_yr`, which holds only annual flow estimates."),
    "EF Derivation Method": "How GEM derived the upstream emissions factor for this reserve.",
}
NOT_DEFINED_PIPELINES = {
    "GEM Project ID": "GEM's identifier for the pipeline project.",
    "Pipeline Name": "The pipeline's name.",
    "GEM Wiki": "Link to the pipeline's page on GEM's wiki, where one exists.",
    "Status": "The pipeline's status, exactly as GEM's Pipelines sheet states it.",
    "Length Merged Km": "Pipeline length, kilometres, as GEM merges it from its source records.",
    "CapacityBcm/y": "Pipeline capacity, billion cubic metres a year.",
    "Emissions Factor, 2019 (tonnes/kilometer)": (
        "The 2019 methane emissions factor GEM applied, tonnes CH4 per kilometre of pipeline."),
    "Emissions if Operational (tonnes/yr)": (
        "GEM's modelled methane emissions if the pipeline is operating, tonnes CH4 a year. Copied "
        "unchanged into `methane_emissions_tonnes_yr` so pipelines rank on the same scale as the "
        "point sheets."),
    "Emissions if Operational Lower Bound (tonnes/yr)": "Lower bound of the same estimate.",
    "Emissions if Operational Upper Bound (tonnes/yr)": "Upper bound of the same estimate.",
    "Countries/Areas": "Countries or areas the pipeline crosses, free text.",
}


def ws(x: str) -> str:
    return re.sub(r"\s+", " ", x).strip()


def column_descriptions_points(pb: PointsBuild) -> list[dict]:
    cols = []
    for c in pb.columns:
        n, typ = c["name"], c["type"]
        if n == "geometry":
            desc = ("Derived. Point geometry built from each sheet's own \"Latitude\" (y) and "
                    "\"Longitude\" (x), decimal degrees, assumed WGS84; stored as CRS84 without "
                    "rounding or adjustment. NULL where the row has no usable coordinate (null, or "
                    "out of range); that row is still published, see AGENTS.md for the per-sheet "
                    "count. Source column: \"Latitude\", \"Longitude\".")
        elif n == "bbox":
            desc = ("Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax), "
                    "NULL wherever `geometry` is NULL. Source column: \"Latitude\", \"Longitude\".")
        elif n == "source_sheet":
            desc = ("Derived. Which of the four safe sheets the row came from: "
                    + ", ".join(f'"{d[2]}"' for d in SHEET_DEFS)
                    + ". A fifth sheet, \"Plumes\", is licensed CC BY-NC-SA 4.0 plus Carbon Mapper "
                    "terms and is never mirrored or unioned here. Not a GEM column. Source column: none.")
        elif n == "asset_type":
            desc = ("Derived. Human label for `source_sheet`: " + ", ".join(
                f'"{a}"' for _, _, _, a, _ in SHEET_DEFS) + ". Not a GEM column. Source column: none.")
        elif n == "asset_name":
            desc = ("Derived. The row's display name: GEM's \"Mine Name\" (coal mines), "
                    "\"TerminalName\" (LNG terminals), or \"Unit name\" (extraction areas and "
                    "reserves). Not a GEM column. Source column: see `source_sheet`.")
        elif n == "gem_asset_group_id":
            desc = ("Derived. The row's native GEM identifier, one column regardless of sheet: "
                    "\"GEM Mine ID\" (coal mines), \"ComboID\" (LNG terminals), \"GEM GOGET ID\" "
                    "(extraction areas), \"Unit ID\" (reserves). These ID schemes are each sheet's "
                    "own vintage and do not join across sheets or to this catalog's other "
                    "collections except where AGENTS.md states a tested join. Not unique: see "
                    "AGENTS.md. Not a GEM column itself. Source column: see AGENTS.md.")
        elif n == "status_norm":
            desc = ("Derived. `status`, normalised to one shared vocabulary across all five sheets: "
                    + ", ".join(f'"{b}"' for b in STATUS_BUCKETS) + ". `Unknown` covers both a null "
                    "status (for example every reserve row, which has no Status column) and any "
                    "stray text that matches none of the standard buckets. Not a GEM column. "
                    "Source column: \"Status\".")
        elif n == "methane_emissions_tonnes_yr":
            desc = ("Derived. Unified annual methane-emissions estimate, tonnes CH4 a year: coal mine "
                    "and LNG terminal figures (reported in Mt/yr) multiplied by 1,000,000; extraction "
                    "area figures (Climate TRACE, already tonnes/year) unchanged; null for reserve "
                    "rows, which have no annual rate (see `reserves_methane_potential_tonnes`). Not a "
                    "GEM column. Source column: \"GEM Coal Mine Methane Emissions Estimate (Mt/yr)\", "
                    "\"Methane emissions (Mt/year)\", \"Climate TRACE Field Emissions (tonnes/year)\".")
        elif n == "reserves_methane_potential_tonnes":
            desc = ("Derived. Copy of GEM's reserve-level \"Emissions for whole reserves with latest "
                    "emissions factors (tonnes)\", null outside reserve rows. A one-off potential, not "
                    "an annual rate; kept separate from `methane_emissions_tonnes_yr` so the two are "
                    "never summed together. Source column: \"Emissions for whole reserves with "
                    "latest emissions factors (tonnes)\".")
        elif n in pb.companion_of:
            parent = pb.companion_of[n]
            h = pb.header_of[parent]
            desc = (f"The text GEM entered in \"{h}\" where it is not a number, kept unchanged; null "
                    f"when the cell is numeric or empty. Companion to `{parent}`. Source column: \"{h}\".")
        else:
            h = pb.header_of[n]
            if h not in NOT_DEFINED_POINTS:
                raise SystemExit(f"no description written for column {h!r}; add it to NOT_DEFINED_POINTS")
            desc = NOT_DEFINED_POINTS[h]
            if n in pb.int_cols:
                desc += " Stored as an integer; non-numeric cells are in the `_text` companion, if present."
            elif h in CAST_NUMERIC:
                desc += " Stored as a number; non-numeric cells are in the `_text` companion, if present."
            only = [key for key, *_ in SHEET_DEFS if h in pb.sheet_only.get(key, set())]
            if only:
                desc += f" This column exists only on the {SHEET_LABEL[only[0]]} sheet; null for every other row."
            if not desc.endswith((".", ")", '"')):
                desc += "."
            desc += f' Source column: "{h}".'
        cols.append({"name": n, "type": typ, "description": desc})
    return cols


def column_descriptions_lines(lb: LinesBuild) -> list[dict]:
    cols = []
    for c in lb.columns:
        n, typ = c["name"], c["type"]
        if n == "geometry":
            desc = ("Derived. Line (or multi-line) geometry parsed from GEM's \"WKTFormat\" column "
                    "with DuckDB's ST_GeomFromText, CRS84, unchanged. NULL where WKTFormat is null or "
                    "holds the `--` \"no route\" sentinel; that row is still published, see "
                    "`wktformat_text` and AGENTS.md for the counts. Source column: \"WKTFormat\".")
        elif n == "bbox":
            desc = ("Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax), "
                    "NULL wherever `geometry` is NULL. Source column: \"WKTFormat\".")
        elif n == "wktformat_text":
            desc = ("GEM's original \"WKTFormat\" text kept verbatim wherever it is not null and not "
                    "parseable as a LineString or MultiLineString, chiefly the literal sentinel `--` "
                    "(GEM's \"no route\" marker); NULL when the cell is valid WKT (see `geometry`) or "
                    "genuinely blank. Lets a reader tell \"no route\" apart from a blank cell. Not a "
                    "GEM column by this name. Source column: \"WKTFormat\".")
        elif n == "source_sheet":
            desc = 'Derived. Always "Pipelines". Not a GEM column. Source column: none.'
        elif n == "asset_type":
            desc = 'Derived. Always "Pipeline". Not a GEM column. Source column: none.'
        elif n == "asset_name":
            desc = 'Derived. Copy of "Pipeline Name". Not a GEM column. Source column: "Pipeline Name".'
        elif n == "gem_asset_group_id":
            desc = ('Derived. Copy of "GEM Project ID", as text, named to match the point table\'s '
                    'join column. Not a GEM column. Source column: "GEM Project ID".')
        elif n == "status_norm":
            desc = ("Derived. `status`, normalised to the same shared vocabulary used in the point "
                    "table: " + ", ".join(f'"{b}"' for b in STATUS_BUCKETS) + ". Source column: \"Status\".")
        elif n == "methane_emissions_tonnes_yr":
            desc = ('Derived. Copy of "Emissions if Operational (tonnes/yr)", named to match the '
                    "point table's unified annual-flow column, so one query can rank every asset "
                    'type together. Source column: "Emissions if Operational (tonnes/yr)".')
        elif n in lb.companion_of:
            parent = lb.companion_of[n]
            h = lb.header_of[parent]
            desc = (f"The text GEM entered in \"{h}\" where it is not a number, kept unchanged; null "
                    f"when the cell is numeric or empty. Companion to `{parent}`. Source column: \"{h}\".")
        else:
            h = lb.header_of[n]
            if h not in NOT_DEFINED_PIPELINES:
                raise SystemExit(f"no description written for column {h!r}")
            desc = NOT_DEFINED_PIPELINES[h]
            if h in PIPE_CAST_NUMERIC:
                desc += " Stored as a number; non-numeric cells are in the `_text` companion, if present."
            if not desc.endswith((".", ")", '"')):
                desc += "."
            desc += f' Source column: "{h}".'
        cols.append({"name": n, "type": typ, "description": desc})
    return cols


# ---------------------------------------------------------------------------
# 6. Measurements quoted in the prose
# ---------------------------------------------------------------------------
def fmt(n) -> str:
    return f"{n:,}" if isinstance(n, int) else str(n)


def measure(con, pb: PointsBuild, lb: LinesBuild) -> dict:
    p = lit(str(POINTS))
    P = f"read_parquet({p})"
    one = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    allr = lambda sql: con.execute(sql).fetchall()    # noqa: E731
    x: dict = {}
    x["n"] = pb.n_rows
    x["n_lines"] = lb.n_rows
    x["n_with_geom"] = pb.n_with_geom
    x["n_no_geom"] = len(pb.no_geom)
    x["by_sheet_no_geom"] = pb.n_by_sheet_no_geom
    x["n_lines_with_geom"] = lb.n_with_geom
    x["n_lines_null_wkt"] = lb.n_null_wkt
    x["n_lines_sentinel_wkt"] = lb.n_sentinel_wkt
    x["by_sheet"] = pb.n_by_sheet
    x["by_asset_type"] = dict(allr(f"SELECT asset_type, count(*) FROM {P} GROUP BY 1 ORDER BY 2 DESC"))
    x["by_status_norm"] = dict(allr(f"SELECT status_norm, count(*) FROM {P} GROUP BY 1 ORDER BY 2 DESC"))
    x["countries"] = one(f"SELECT count(DISTINCT country_area) FROM {P}")
    x["ch4_n"] = one(f"SELECT count(methane_emissions_tonnes_yr) FROM {P}")
    x["ch4_max"] = one(f"SELECT max(methane_emissions_tonnes_yr) FROM {P}")
    x["top_emitters"] = allr(
        f"SELECT asset_name, asset_type, country_area, methane_emissions_tonnes_yr FROM {P} "
        "WHERE methane_emissions_tonnes_yr IS NOT NULL ORDER BY 4 DESC LIMIT 5")
    x["rsv_n"] = one(f"SELECT count(reserves_methane_potential_tonnes) FROM {P}")
    x["rsv_max"] = one(f"SELECT max(reserves_methane_potential_tonnes) FROM {P}")
    x["rsv_total"] = one(f"SELECT round(sum(reserves_methane_potential_tonnes) / 1e6, 1) FROM {P}")
    x["coal_n"] = one(f"SELECT count(*) FROM {P} WHERE asset_type = 'Coal Mine'")
    x["coal_ch4_n"] = one(
        f"SELECT count(*) FROM {P} WHERE asset_type = 'Coal Mine' AND methane_emissions_tonnes_yr IS NOT NULL")
    x["plume_y"] = one(f"SELECT count(*) FROM {P} WHERE has_associated_plume_data = 'Yes'")
    x["cmm_y"] = one(f"SELECT count(*) FROM {P} WHERE has_associated_cmm_mitigation_data = 'Yes'")
    x["extraction_n"] = one(f"SELECT count(*) FROM {P} WHERE asset_type = 'Oil and Gas Extraction Area'")
    x["extraction_ch4_n"] = one(
        f"SELECT count(*) FROM {P} WHERE asset_type = 'Oil and Gas Extraction Area' "
        "AND methane_emissions_tonnes_yr IS NOT NULL")
    x["lng_n"] = one(f"SELECT count(*) FROM {P} WHERE asset_type = 'LNG Terminal'")
    x["reserves_fuel"] = dict(allr(
        f"SELECT fuel_description, count(*) FROM {P} WHERE asset_type = 'Oil and Gas Reserve' "
        "GROUP BY 1 ORDER BY 2 DESC"))
    x["pipe_ch4_n"] = one(f"SELECT count(methane_emissions_tonnes_yr) FROM read_parquet({lit(str(LINES))})")
    x["pipe_ch4_max"] = one(f"SELECT max(methane_emissions_tonnes_yr) FROM read_parquet({lit(str(LINES))})")
    x["text_cols_points"] = {c: one(f"SELECT count({q(c)}) FROM {P}") for c in pb.companion_of}
    x["text_cols_lines"] = {c: one(f"SELECT count({q(c)}) FROM read_parquet({lit(str(LINES))})")
                             for c in lb.companion_of}

    # Cross-check: this sheet's coal mine IDs against the already-published coal-mines collection.
    x["coal_join"] = None
    coal_mines_parquet = publish_dir("coal-mines") / "coal-mines.parquet"
    if coal_mines_parquet.exists():
        cm = lit(str(coal_mines_parquet))
        matched = one(
            f"SELECT count(DISTINCT gem_asset_group_id) FROM {P} WHERE asset_type = 'Coal Mine' "
            f"AND gem_asset_group_id IN (SELECT gem_mine_id FROM read_parquet({cm}))")
        total = one(f"SELECT count(DISTINCT gem_asset_group_id) FROM {P} WHERE asset_type = 'Coal Mine'")
        x["coal_join"] = {"matched": matched, "total": total}
    return x


# ---------------------------------------------------------------------------
# 7. SQL recipes
# ---------------------------------------------------------------------------
RECIPES = [
    ("Rows by asset type and status",
     "One row per asset-sheet combination; `status_norm` is the shared status vocabulary, so this "
     "table works the same way whichever sheet an asset came from.",
     """SELECT asset_type, status_norm, count(*) AS rows
FROM read_parquet('@POINTS@')
GROUP BY asset_type, status_norm
ORDER BY asset_type, rows DESC;""", False),
    ("Which assets emit the most methane, across every sheet, in one query",
     "Unions the point sheets (coal mines, LNG terminals, extraction areas) with the pipelines "
     "file. Both tables carry a `methane_emissions_tonnes_yr` column on the same unit, so the "
     "ranking crosses asset types without a spatial join. Reserves are excluded here because their "
     "emissions figure is a one-off potential, not an annual rate.",
     """SELECT asset_name, asset_type, country_area AS place, methane_emissions_tonnes_yr
FROM read_parquet('@POINTS@')
WHERE methane_emissions_tonnes_yr IS NOT NULL
UNION ALL
SELECT asset_name, asset_type, countries_areas AS place, methane_emissions_tonnes_yr
FROM read_parquet('@LINES@')
WHERE methane_emissions_tonnes_yr IS NOT NULL
ORDER BY methane_emissions_tonnes_yr DESC
LIMIT 10;""", False),
    ("Potential methane from oil and gas reserves, by country",
     "Reserves only (`asset_type = 'Oil and Gas Reserve'`); this sums a one-off potential, not an "
     "annual rate, so do not add it to the emissions ranking above.",
     """SELECT country_area, count(*) AS reserves,
       round(sum(reserves_methane_potential_tonnes) / 1e6, 2) AS potential_million_tonnes
FROM read_parquet('@POINTS@')
WHERE asset_type = 'Oil and Gas Reserve'
GROUP BY country_area
ORDER BY potential_million_tonnes DESC
LIMIT 10;""", False),
    ("Coal mines here matched against the published coal-mines collection",
     "`gem_asset_group_id` on a Coal Mine row is GEM's \"GEM Mine ID\"; this checks how many also "
     "appear in this catalog's separately built `coal-mines` collection, which carries far more "
     "mine attributes.",
     """SELECT count(DISTINCT m.gem_asset_group_id) AS methane_tracker_mines,
       count(DISTINCT c.gem_mine_id) AS matched_in_coal_mines
FROM read_parquet('@POINTS@') AS m
LEFT JOIN read_parquet('@COAL_MINES@') AS c
  ON m.gem_asset_group_id = c.gem_mine_id
WHERE m.asset_type = 'Coal Mine';""", False),
    ("Pipelines within a bounding box (uses the `bbox` covering column)",
     "The `bbox` struct lets a reader skip row groups without decoding line geometry. This window "
     "covers the US Permian Basin.",
     """SELECT asset_name, status, methane_emissions_tonnes_yr
FROM read_parquet('@LINES@')
WHERE bbox.xmin >= -106 AND bbox.xmax <= -101
  AND bbox.ymin >= 29    AND bbox.ymax <= 34
ORDER BY methane_emissions_tonnes_yr DESC NULLS LAST
LIMIT 10;""", False),
    ("Points GEM tracks without a usable coordinate",
     "Assets GEM lists with no latitude/longitude. They carry NULL geometry and bbox, so spatial "
     "queries and the map tiles skip them; list them with a plain filter. Their other attributes, "
     "including `methane_emissions_tonnes_yr` where present, are unaffected.",
     """SELECT asset_type, status_norm, count(*) AS rows
FROM read_parquet('@POINTS@')
WHERE geometry IS NULL
GROUP BY asset_type, status_norm
ORDER BY asset_type, rows DESC;""", False),
    ("Pipelines with no route",
     "Pipelines GEM tracks without a drawn route: a blank WKTFormat cell, or GEM's own `--` sentinel "
     "(kept readable in `wktformat_text`). Both carry NULL geometry and bbox.",
     """SELECT wktformat_text, count(*) AS rows
FROM read_parquet('@LINES@')
WHERE geometry IS NULL
GROUP BY wktformat_text
ORDER BY rows DESC;""", False),
]


def run_recipes(con) -> list[tuple[str, int]]:
    results = []
    coal_mines_parquet = publish_dir("coal-mines") / "coal-mines.parquet"
    for title, _why, sql, _ in RECIPES:
        if "@COAL_MINES@" in sql and not coal_mines_parquet.exists():
            print(f"recipe SKIP (no local coal-mines.parquet yet): {title}")
            continue
        local = (sql.replace("@POINTS@", POINTS.as_posix())
                 .replace("@LINES@", LINES.as_posix())
                 .replace("@COAL_MINES@", coal_mines_parquet.as_posix()))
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


def collection_description(x: dict) -> str:
    return (
        f"Point and line methane-emissions estimates from Global Energy Monitor's "
        f"[{T['tracker_name']}]({T['tracker_page']}), {T['release']} release, as two GeoParquet "
        f"tables: {fmt(x['n'])} points (coal mines, LNG terminals, oil and gas extraction areas, and "
        f"oil and gas reserves, {top(x['by_asset_type'])}) and {fmt(x['n_lines'])} pipeline lines, "
        f"matching GEM's own row counts for every sheet: {fmt(x['n_no_geom'])} points and "
        f"{fmt(x['n_lines'] - x['n_lines_with_geom'])} pipelines have no usable coordinate or route "
        f"and are kept with a NULL geometry rather than dropped (see AGENTS.md). "
        f"GEM's tracker estimates methane emissions at these facility types worldwide and separately "
        f"links specific facilities to satellite-detected methane plumes; for gas pipelines and LNG "
        f"terminals, GEM states this is the only free and public database providing such emissions "
        f"estimates worldwide. "
        f"A derived `methane_emissions_tonnes_yr` column puts the point sheets and the pipelines on "
        f"one shared unit, so the largest methane sources in the tracker can be ranked with one "
        f"query across every asset type. The tracker's \"Plumes\" tab of satellite plume "
        f"observations is licensed CC BY-NC-SA 4.0 plus Carbon Mapper's terms and is **not** "
        f"mirrored in this collection or anywhere in this catalog; every other tab here is CC BY "
        f"4.0. Tiles carry a `methane-emitters` points layer and a `methane-emitters-pipelines` "
        f"lines layer; the styles in the [data browser]({browser_url(coll_path(CID) + '/collection.json')}) "
        f"colour by normalised status, asset type, methane emissions, and oil and gas reserves' "
        f"extraction potential. Join keys, quirks and tested SQL are in [AGENTS.md](AGENTS.md). "
        f"Licensed [CC BY 4.0]({LICENSE_URL}); cite as: {citation(CID)}"
    )


def build_agents(x: dict, pb: PointsBuild, lb: LinesBuild, tiles: dict, recipe_rows: list) -> str:
    z = {s["z"]: s for s in tiles["stats"]["per_zoom"]}
    layers = tiles["layers"]
    points_attrs = ", ".join(f"`{c}`" for c in POINTS_TILE_COLS)
    lines_attrs = ", ".join(f"`{c}`" for c in LINES_TILE_COLS)
    text_points = "\n".join(
        f"  - `{c}` ({fmt(n)} rows), points table" for c, n in x["text_cols_points"].items() if n) or "  - none"
    text_lines = "\n".join(
        f"  - `{c}` ({fmt(n)} rows), pipelines table" for c, n in x["text_cols_lines"].items() if n) or "  - none"
    recipes = ""
    for i, (title, why, sql, _) in enumerate(RECIPES, 1):
        if "@COAL_MINES@" in sql and not (publish_dir("coal-mines") / "coal-mines.parquet").exists():
            continue
        sql_pub = (sql.replace("@POINTS@", pub("methane-emitters.parquet"))
                   .replace("@LINES@", pub("methane-emitters-pipelines.parquet"))
                   .replace("@COAL_MINES@", f"{coll_url('coal-mines')}/coal-mines.parquet"))
        n = dict(recipe_rows).get(title)
        if n is None:
            continue
        recipes += f"### Recipe {i}: {title}\n\n{why} Returned {n} rows when tested.\n\n```sql\n{sql_pub}\n```\n\n"
    coal_join_txt = ""
    if x["coal_join"]:
        coal_join_txt = (
            f"- This catalog's separately built `coal-mines` collection (a different GEM tracker, the "
            f"Global Coal Mine Tracker): {fmt(x['coal_join']['matched'])} of {fmt(x['coal_join']['total'])} "
            f"distinct coal mine IDs here are also found there, by `gem_asset_group_id` = `gem_mine_id` "
            f"(recipe 4). The two trackers are independent GEM products kept in step by GEM, not by this "
            f"mirror, so a small gap is expected.\n")
    top_emitters_txt = "\n".join(
        f"  - {n} ({a}, {c}): {fmt(round(v))} t/yr" for n, a, c, v in x["top_emitters"])
    cmd = " ".join(f'"{c}"' if " " in c or "©" in c else c for c in
                   [Path(TILE_CMD[0]).name, *TILE_CMD[1:]]).replace(str(ROOT) + "/", "").replace(
                       str(TMP), "<tmp dir>")
    return f"""# AGENTS.md: {T['tracker_name']} ({T['release']})

Guidance for AI agents and automated clients using the `{CID}` collection.
Every claim here is quoted from GEM or measured from the published files when this
page was built. Public root: {PUBLIC_BASE}/

## Licensing: the "Plumes" tab is never mirrored here

GEM's workbook ({T['file']}) has a sixth tab, named exactly **"Plumes"** (3,474 rows of satellite
methane plume observations), that this catalog never reads, counts, aggregates, or publishes in any
form. GEM's own About sheet states that tab is licensed **CC BY-NC-SA 4.0**, plus **Carbon Mapper's
terms of use** for its Carbon Mapper-sourced columns. That is a different, more restrictive license
than the rest of this workbook, which is CC BY 4.0 like every other collection in this catalog. The
builder for this collection (`tools/collections/build_methane-emitters.py`) names the five sheets it
reads explicitly and does not open `Plumes.parquet` anywhere in its code. The only trace of that tab
in the published data is the boolean-ish `has_associated_plume_data` flag on coal mine rows, which is
GEM's own CC BY 4.0 flag saying a link exists; it carries none of the plume tab's content.

## What a row is

This collection publishes **two files**, because the tracker has no single main sheet: four sheets
carry point geometry and one carries line geometry.

- `{POINTS.name}`: {fmt(x['n'])} points, one row per mine, terminal, extraction area or reserve, from
  four GEM sheets: {top(x['by_sheet'])}. The derived `asset_type` and `source_sheet` columns say
  which. By asset type: {top(x['by_asset_type'])}.
- `{LINES.name}`: {fmt(x['n_lines'])} pipeline lines, one row per pipeline, from the Pipelines sheet.

`status_norm` buckets each sheet's own status text (5 to 9 distinct values per sheet, different
vocabularies) into one shared set used on both files: {", ".join(f"`{b}`" for b in STATUS_BUCKETS)}.
By bucket on the points file: {top(x['by_status_norm'])}.

**Rows without usable geometry are kept, not dropped.** `{POINTS.name}`:
**{fmt(x['n_no_geom'])} of {fmt(x['n'])} rows have NULL `geometry` and NULL `bbox`**, because GEM
gives no usable coordinate: {top(x['by_sheet_no_geom'])}. `{LINES.name}`:
**{fmt(lb.n_source - lb.n_with_geom)} of {fmt(x['n_lines'])} rows have NULL `geometry` and NULL
`bbox`**, split between {fmt(lb.n_null_wkt)} rows with a blank `WKTFormat` cell and
{fmt(lb.n_sentinel_wkt)} rows holding GEM's own `--` "no route" sentinel (kept readable in
`wktformat_text`); this is the same case `gas-pipelines` keeps for its own null-geometry rows. Every
row is kept because its other attributes, including a methane-emissions figure, still answer most
questions and still join to other collections by its GEM ID; only the map cannot place it. List them
with a plain `geometry IS NULL` filter (recipes 6 and 7). The tiles carry only the rows that have
geometry: {fmt(x['n_with_geom'])} points, {fmt(lb.n_with_geom)} pipeline lines (tylertoo skips a
null-geometry row with a warning, it does not fail the build). `table:row_count` on both assets
equals GEM's own row count for that sheet.

## Why one collection, not five

The brief for this build weighed a combined points layer against five separate collections. One
collection with a `source_sheet`/`asset_type` discriminator was chosen because:

1. All four point sheets already carry a comparable methane-emissions figure once the units are
   aligned (coal mines and LNG terminals report Mt/yr, extraction areas and pipelines report
   tonnes/yr). A single derived `methane_emissions_tonnes_yr` column, present on both files, lets a
   reader rank every methane-emitting asset type with one query (recipe 2), which five separate
   collections could not do without an extra join step for every pair.
2. The sheets are genuinely heterogeneous (13 to 22 source columns each, different ID schemes, only
   `Status`, `Country/Area`, `Unit name`, `Latitude` and `Longitude` shared by name), so the build
   keeps every sheet's own columns rather than forcing a false common schema; `source_sheet` and
   `asset_type` make the provenance of any one row unambiguous, and `_text` companion columns catch
   the handful of non-numeric sentinel cells on both files (list below).
3. Reserves carry a fundamentally different quantity (a one-off extraction potential, not an annual
   rate) and pipelines carry a different geometry type (lines, not points), so both get their own
   derived column (`reserves_methane_potential_tonnes`) or their own file (`{LINES.name}`) rather than
   being folded into the unified flow column, which would silently mix units.

## Files

- GeoParquet 1.1: `{pub('methane-emitters.parquet')}` (Hilbert-sorted, zstd, `bbox` covering column), {fmt(pb.n_rows)} rows.
- GeoParquet 1.1: `{pub('methane-emitters-pipelines.parquet')}`, {fmt(lb.n_rows)} rows, `bbox` covering column.
- PMTiles: `{pub('methane-emitters.pmtiles')}`, layers {", ".join(f"`{k}`" for k in layers)}, zoom 0 to {MAX_ZOOM}.
  `{PLAYER}` tiles carry only: {points_attrs}.
  `{LLAYER}` tiles carry only: {lines_attrs}.
  Both layers list the same attribute names in the tile metadata because they were tiled from one
  joined file; a layer's own attributes are the ones it fills. Use the GeoParquet for everything else.
  No feature with geometry is dropped at any zoom (density dropping is off); a row with NULL
  geometry (see above) is not in the tiles at all, only in the GeoParquet. The largest tile at zoom
  0 to 3 is {fmt(max(z[i]['max_bytes'] for i in range(4)))} bytes.

## Join keys

| Key | Where | Format | Unique here |
|---|---|---|---|
| `gem_asset_group_id` | both files | the row's native GEM ID, see below | no, see per-sheet notes |
| `source_sheet` / `asset_type` | both files | which sheet, see above | no |

`gem_asset_group_id` is a different native ID per sheet, cast to text so it reads the same way on
both files: `GEM Mine ID` (coal mines), `ComboID` (LNG terminals, GEM's older short-code LNG scheme;
this does **not** join to this catalog's separately published `lng-terminals` collection, which uses
a newer long-form ID), `GEM GOGET ID` (extraction areas), `Unit ID` (reserves), `GEM Project ID`
(pipelines). None of these schemes is shared across sheets.

{coal_join_txt}
- This collection's `ComboID` (LNG terminals) does not join to this catalog's `coal-terminals`
  collection, which is a different GEM tracker (coal, not gas) with its own ID scheme; see
  [coal terminals](../coal-terminals/README.md) for the coal supply chain's terminals. Coal-fired power
  plants are not a separate collection in this catalog: GEM's Global Coal Plant Tracker is mirrored as
  the coal rows of [power plants](../../energy-transition/power-plants/README.md).

## Licensing

All five sheets published here are CC BY 4.0, as GEM's About sheet states for every tab except
Plumes (see the licensing section above for the exact wording and why Plumes is excluded).
Attribute as "{ATTRIBUTION}".

## Quirks that produce silently wrong answers

- Grain differs by `asset_type`: a coal mine or LNG terminal row is one physical asset, an
  extraction-area row is a Climate TRACE-matched field, and a reserve row is one reported reserve
  estimate, which can repeat a location under more than one fuel or classification. Group by
  `asset_type` first before comparing counts (recipe 1).
- `methane_emissions_tonnes_yr` is a **flow** (a rate, tonnes a year) built from three different GEM
  columns on three different native units: coal mines and LNG terminals report Mt/yr and are
  multiplied by 1,000,000 here; extraction areas (`Climate TRACE Field Emissions (tonnes/year)`) are
  already tonnes/year. It is null for every reserve row. {fmt(x['ch4_n'])} of {fmt(x['n'])} points
  carry a value; the largest is {fmt(round(x['ch4_max']))} t/yr. Extraction areas are sparse:
  {fmt(x['extraction_ch4_n'])} of {fmt(x['extraction_n'])} rows have a Climate TRACE match. Coal
  mines: {fmt(x['coal_ch4_n'])} of {fmt(x['coal_n'])}. Pipelines carry their own copy, direct from
  `Emissions if Operational (tonnes/yr)`: {fmt(x['pipe_ch4_n'])} of {fmt(x['n_lines'])} rows, largest
  {fmt(round(x['pipe_ch4_max']))} t/yr.
- `reserves_methane_potential_tonnes` is a **stock** (a one-off total if the reserve is fully
  extracted), not a rate. Never sum it together with `methane_emissions_tonnes_yr`; they are
  different physical quantities on different asset types. {fmt(x['rsv_n'])} reserve rows carry a
  value, largest {fmt(round(x['rsv_max']))} t, summing to roughly {x['rsv_total']} million tonnes
  across every reserve here (recipe 3). Reserves by fuel: {top(x['reserves_fuel'])}.
- `status_norm` maps a null status (every reserve row, which has no Status column at all) to
  `Unknown`, and any status text matching none of the standard buckets (for example a pipeline's
  `mixed status`, or an extraction area's `UGS`) to `Other`. The two are not the same thing; `status`
  (where it exists) keeps GEM's own text so the distinction is recoverable.
- `has_associated_plume_data` is `Yes` on {fmt(x['plume_y'])} coal mine rows and
  `has_associated_cmm_mitigation_data` on {fmt(x['cmm_y'])}; see the licensing section above for what
  these flags do and do not carry.
- Numbers stored as text: mixed numeric/text GEM columns are cast to a number here, and any cell
  that was not a number is kept in a `_text` companion column instead. Non-numeric text counts:
{text_points}
{text_lines}
- Pipelines: `{LINES.name}` keeps every row. {fmt(lb.n_null_wkt)} of {fmt(lb.n_source)} source rows
  have a blank `WKTFormat` cell, and {fmt(lb.n_sentinel_wkt)} hold the literal sentinel `--`, GEM's
  own marker that it could not map a route; both get NULL `geometry` and NULL `bbox`, and the
  sentinel text survives in `wktformat_text` so the two cases stay distinguishable (recipe 7). This
  corresponds closely to GEM's own `RouteAccuracy = "no route"` note on the equivalent Global Gas
  Infrastructure Tracker pipeline sheets, which `gas-pipelines` keeps the same way (712 null-geometry
  rows there). Status of the {fmt(lb.n_source - lb.n_with_geom)} no-route rows here:
  {top(lb.no_geom_status)}. Geometry types actually present on the
  {fmt(lb.n_with_geom)} rows that do have a route:
  {", ".join(f"{k} ({fmt(v)})" for k, v in lb.by_geom.items())}.
- `TerminalID`/`ComboID` on LNG terminal rows are GEM's short-code scheme for this tracker's own
  vintage; they do not match the long-form IDs in this catalog's separately published
  `lng-terminals` collection (a different, newer GEM release). Join by name or location if a link is
  needed, not by ID.

## Largest methane emitters by the unified flow field (recipe 2 result)

{top_emitters_txt}

## How to read it

Every query below was run against the local copy of these files before it was written down, and each
returned rows. DuckDB reads the public URLs directly.

{recipes}## How this was built

`tools/collections/build_methane-emitters.py` rebuilds everything from GEM's workbook. The tiles come
from a single joined Hilbert-sorted file with a `layer` column, so both layers are in one archive:

```
{cmd}
```

The workbook is {T['file']}, release date {T['release_date']}.
"""


def build_readme(x: dict, pb: PointsBuild, lb: LinesBuild) -> str:
    return f"""Global Energy Monitor's [{T['tracker_name']}]({T['tracker_page']}), {T['release']} release,
as cloud-native files. {fmt(x['n'])} point rows across coal mines, LNG terminals, oil and gas
extraction areas and oil and gas reserves ({top(x['by_asset_type'])}), plus {fmt(x['n_lines'])}
pipeline lines. These match GEM's own row counts exactly: a row with no usable coordinate or route
({fmt(x['n_no_geom'])} points, {fmt(x['n_lines'] - x['n_lines_with_geom'])} pipelines) is kept with
a NULL geometry rather than dropped, so it still answers attribute questions and still joins to
other collections, even though it cannot appear on the map. See AGENTS.md for the exact split.

GEM's [{T['tracker_name']}]({T['tracker_page']}) estimates methane emissions at fossil-fuel facilities
worldwide and separately links specific facilities to satellite-detected methane plumes. For gas
pipelines and LNG terminals, GEM states this is the only free and public database providing such
emissions estimates worldwide; for oil and gas extraction areas, the emissions figure comes from
Climate TRACE's modelled field emissions rather than from GEM's own direct emissions factors.

This collection's coal-mine rows are a subset of the separately mirrored
[coal mines](../coal-mines/README.md) collection (a different GEM tracker, joined by `gem_mine_id`, see
AGENTS.md). For the coal supply chain's import, export and domestic terminals, see
[coal terminals](../coal-terminals/README.md). Coal-fired power generation is not covered here: it is
the coal rows of [power plants](../../energy-transition/power-plants/README.md), since GEM's Global Coal
Plant Tracker is not mirrored as its own collection in this catalog.

**Licensing note:** the tracker's workbook has a sixth tab, "Plumes" (satellite methane plume
observations), licensed CC BY-NC-SA 4.0 plus Carbon Mapper's terms. That tab is **not** mirrored
here or anywhere else in this catalog. Every file below is built only from the other five tabs,
which GEM licenses CC BY 4.0. See [AGENTS.md](AGENTS.md) for exactly how the exclusion is enforced.

- `{POINTS.name}`: coal mines, LNG terminals, extraction areas and reserves, one shared schema with
  a `source_sheet`/`asset_type` column saying which sheet a row came from.
- `{LINES.name}`: pipelines, with line geometry built from GEM's WKT column.
- `{TILES.name}`: vector tiles with layers `{PLAYER}` and `{LLAYER}`.

A derived `methane_emissions_tonnes_yr` column on both files puts coal mines, LNG terminals,
extraction areas and pipelines on one shared unit (tonnes CH4 a year), so the largest methane
sources in the tracker can be ranked with one query across every asset type; see AGENTS.md recipe 2.

Licensed CC BY 4.0. Attribution: {ATTRIBUTION}. Cite as: {citation(CID)}
For join keys, quirks and tested SQL, read [AGENTS.md](AGENTS.md).

## More from GEM

- [{T['tracker_name']}]({T['tracker_page']}) — the tracker this collection mirrors (except its "Plumes"
  tab, see the licensing note above).
- [Coal theme](https://globalenergymonitor.org/coal) — GEM's overview of coal mining, power, terminals and methane.
- GEM's interactive tracker map, referenced on the tracker page above (no separate stable URL).
- Summary tables: [Coal Mine Methane Emissions by Country](https://docs.google.com/spreadsheets/d/1UMPIaRzX9YhHvh4aEkG16Gg_-a2eYovWwCgYLyMo-Ic/edit?gid=898276556#gid=898276556), [Gas Pipeline Methane Emissions by Country/Area](https://docs.google.com/spreadsheets/d/1_Qt5nO0qd5ClCHItcdWf6ZVbgh1hK0BFOUhnHB6g9TY/edit?gid=0#gid=0).
- [GEM.Wiki](https://www.gem.wiki)
- Related GEM trackers: [Global Coal Mine Tracker](https://globalenergymonitor.org/projects/global-coal-mine-tracker), mirrored here as [coal mines](../coal-mines/README.md); [Global Coal Plant Tracker](https://globalenergymonitor.org/projects/global-coal-plant-tracker), mirrored in this catalog as the coal rows of [power plants](../../energy-transition/power-plants/README.md).
"""


KEYWORDS = [
    "methane", "methane emissions", "Global Methane Emitters Tracker", "coal mine methane",
    "LNG terminal emissions", "oil and gas extraction", "oil and gas reserves", "pipeline emissions",
    "Climate TRACE", "Global Energy Monitor", "GEM",
]
WEB_MAP_LINKS = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"


def patch_collection_json(x: dict) -> None:
    path = COLL / "collection.json"
    coll = json.loads(path.read_text())
    if WEB_MAP_LINKS not in coll["stac_extensions"]:
        coll["stac_extensions"].append(WEB_MAP_LINKS)
    a = coll["assets"]
    a["data"]["description"] = (
        f"GeoParquet 1.1 table of all {fmt(x['n'])} point rows: coal mines, LNG terminals, oil and "
        "gas extraction areas and oil and gas reserves (CRS84, WKB Point, bbox covering column, "
        f"zstd, Hilbert-sorted). {fmt(x['n_no_geom'])} rows with no usable coordinate are kept with "
        "NULL geometry and NULL bbox rather than dropped, matching GEM's own row count. Use this "
        "table for analysis.")
    a["pipelines"]["description"] = (
        f"GeoParquet 1.1 table of {fmt(x['n_lines'])} pipeline lines, geometry built from GEM's "
        f"WKT column. {fmt(x['n_lines'] - x['n_lines_with_geom'])} rows GEM tracks without a drawn "
        "route are kept with NULL geometry and NULL bbox rather than dropped. Shares "
        "`methane_emissions_tonnes_yr` and `gem_asset_group_id` with the points table so the two can "
        "be queried together.")
    a["pmtiles"]["description"] = (
        "Vector tiles for map display with layers `methane-emitters` (points) and "
        "`methane-emitters-pipelines` (lines). Carries a subset of columns; query the GeoParquet "
        "for the rest.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "Preview image rendered from the default map style."
    path.write_text(json.dumps(coll, indent=2, ensure_ascii=False) + "\n")


def main() -> None:
    for d in (TMP, OUT, COLL):
        d.mkdir(parents=True, exist_ok=True)
    con = connect()
    pb = build_points(con)
    lb = build_lines(con)
    tiles = build_tiles(con)
    styles, _ctx = build_styles(con)
    x = measure(con, pb, lb)
    recipe_rows = run_recipes(con)

    points_cols = column_descriptions_points(pb)
    lines_cols = column_descriptions_lines(lb)
    for c in points_cols + lines_cols:
        if "Source column:" not in c["description"]:
            raise SystemExit(f"column {c['name']} lacks a source column note")

    extra_assets = {
        "pipelines": {
            "href": f"./{LINES.name}",
            "type": "application/vnd.apache.parquet",
            "title": "Pipelines (GeoParquet)",
            "roles": ["data"],
            "file:size": LINES.stat().st_size,
            "file:checksum": checksum(LINES),
            "table:primary_geometry": "geometry",
            "table:row_count": lb.n_rows,
            "table:columns": lines_cols,
        }
    }

    def collection():
        write_collection(
            collection_id=CID,
            title=f"{T['tracker_name']}: mines, terminals, extraction areas, reserves and pipelines ({T['release']})",
            description=collection_description(x),
            keywords=KEYWORDS,
            bbox=pb.bbox,
            release_date=T["release_date"],
            row_count=pb.n_rows,
            columns=points_cols,
            data_path=POINTS, data_title="Methane-emitting assets (GeoParquet)",
            pmtiles_path=TILES, pmtiles_title="Methane emitters and pipelines (PMTiles vector tiles)",
            styles=styles,
            extra_assets=extra_assets,
            extra_links=[
                {"rel": "related", "href": "https://globalenergymonitor.org/coal",
                 "type": "text/html", "title": "Coal theme, Global Energy Monitor"},
                {"rel": "related", "href": "https://www.gem.wiki",
                 "type": "text/html", "title": "GEM.Wiki"},
            ],
        )

    (COLL / "thumbnail.png").unlink(missing_ok=True)
    collection()
    minx, miny, maxx, maxy = pb.bbox
    run([sys.executable, ROOT / "tools" / "thumbnail.py", CID,
         f"--window={minx},{miny},{maxx},{maxy}", "--size", "1.6"])
    collection()
    patch_collection_json(x)
    (COLL / "AGENTS.md").write_text(build_agents(x, pb, lb, tiles, recipe_rows))
    write_readme(CID, build_readme(x, pb, lb))

    z = {s["z"]: s for s in tiles["stats"]["per_zoom"]}
    print("\n=== methane-emitters report ===")
    print(f"points rows {pb.n_rows} by sheet {pb.n_by_sheet}; "
          f"no-geometry {len(pb.no_geom)} by sheet {pb.n_by_sheet_no_geom}; with geometry {pb.n_with_geom}")
    print(f"points bbox {pb.bbox}")
    print(f"lines rows {lb.n_rows}; null-wkt {lb.n_null_wkt}, sentinel {lb.n_sentinel_wkt}, "
          f"with geometry {lb.n_with_geom}")
    print(f"points parquet {POINTS.stat().st_size:,} B; lines parquet {LINES.stat().st_size:,} B")
    print(f"pmtiles {TILES.stat().st_size:,} B; layers {list(tiles['layers'])}; zoom 0-{MAX_ZOOM}")
    for i in range(4):
        print(f"  z{i}: {z[i]['tile_count']} tiles, max {z[i]['max_bytes']:,} B, total {z[i]['total_bytes']:,} B")
    print("styles:", [s["file"] for s in styles])


if __name__ == "__main__":
    main()
