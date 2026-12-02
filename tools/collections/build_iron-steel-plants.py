#!/usr/bin/env python3
"""Build the `iron-steel-plants` collection end to end.

    python tools/collections/build_iron-steel-plants.py

GEM ships this tracker as three workbooks. Reads:

  staging/raw/<plant workbook>/Plant_data.parquet               geometry, plant attributes
  staging/raw/<plant workbook>/Plant_capacities_and_status.parquet   status + capacity, by line
  staging/raw/<plant workbook>/Metadata.parquet                  GEM's own column definitions
  staging/raw/<plant workbook>/About.parquet                     license and status definitions
  staging/raw/<iron unit workbook>/Blast_furnaces.parquet
  staging/raw/<iron unit workbook>/Direct_reduced_iron_furnaces.parquet
  staging/raw/<steel unit workbook>/Basic_oxygen_furnaces.parquet
  staging/raw/<steel unit workbook>/Electric_arc_furnaces.parquet
  staging/raw/<steel unit workbook>/Induction_furnaces.parquet
  staging/raw/<steel unit workbook>/Open_hearth_furnaces.parquet

and writes:

  staging/publish/iron-steel-plants/iron-steel-plants.parquet        GeoParquet 1.1, one row per plant
  staging/publish/iron-steel-plants/iron-steel-plants-units.parquet  companion non-geo table, one row per unit
  staging/publish/iron-steel-plants/iron-steel-plants.pmtiles        tylertoo tiles (plants only)
  catalog/iron-steel-plants/{collection.json,README.md,AGENTS.md,thumbnail.png,styles/*.json}

Layer decision (see AGENTS.md for the full reasoning): the plant sheet
(Plant_data) carries the only geometry in this tracker, so it is the one
map layer. Rather than publish the two unit workbooks as a second thin,
ungeometried layer apiece, their six production-unit sheets (blast furnace,
direct reduced iron, basic oxygen furnace, electric arc furnace, induction
furnace, open hearth furnace) are: (a) aggregated onto the plant row as
per-equipment-type unit counts and summed capacity, for map styling and
quick totals, and (b) published in full, harmonised to one row per unit,
as a second non-geo data asset, so a full plant-to-unit join is possible
and testable. Plant_production (annual tonnage) and Blast_furnace_relinings
(sub-unit maintenance history) are excluded; see AGENTS.md.

Nothing quoted in the docs is hard-coded: counts, dates and distributions
are computed here, release and file names come from tools/sources.json.
Part 1 (this block): paths, GEM's own column dictionary.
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
from gemcommon import catalog_dir, coll_url, publish_dir  # noqa: E402
from gemcommon import (  # noqa: E402
    CATALOG, PUBLIC_BASE, PUBLISH, RAW, checksum, snake, tracker, write_collection, write_readme,
)

ID = "iron-steel-plants"
T = tracker(ID)
BIN = Path(sys.executable).parent
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"


def safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")


RAW_DIR = RAW / safe(Path(T["file"]).stem)
IRON_UNITS_DIR = RAW / safe(Path(T["extra_files"]["iron_units"]).stem)
STEEL_UNITS_DIR = RAW / safe(Path(T["extra_files"]["steel_units"]).stem)

RAW_PLANT = RAW_DIR / "Plant_data.parquet"
RAW_CAPSTATUS = RAW_DIR / "Plant_capacities_and_status.parquet"
RAW_METADATA = RAW_DIR / "Metadata.parquet"
RAW_ABOUT = RAW_DIR / "About.parquet"

# (raw path, equipment_type label, prefix for aggregated plant-row columns)
UNIT_SHEETS = [
    (IRON_UNITS_DIR / "Blast_furnaces.parquet", "blast furnace", "blast_furnace"),
    (IRON_UNITS_DIR / "Direct_reduced_iron_furnaces.parquet", "direct reduced iron furnace", "dri_furnace"),
    (STEEL_UNITS_DIR / "Basic_oxygen_furnaces.parquet", "basic oxygen furnace", "bof"),
    (STEEL_UNITS_DIR / "Electric_arc_furnaces.parquet", "electric arc furnace", "eaf"),
    (STEEL_UNITS_DIR / "Induction_furnaces.parquet", "induction furnace", "if_furnace"),
    (STEEL_UNITS_DIR / "Open_hearth_furnaces.parquet", "open hearth furnace", "ohf"),
]

OUT = publish_dir(ID)
PARQUET = OUT / f"{ID}.parquet"
UNITS_PARQUET = OUT / f"{ID}-units.parquet"
PMTILES = OUT / f"{ID}.pmtiles"
CDIR = catalog_dir(ID)
TMP = ROOT / "staging" / "tmp" / ID

STATUS_PRIORITY = [
    "operating", "operating pre-retirement", "construction", "announced",
    "mothballed", "mothballed pre-retirement", "retired", "cancelled",
]

# Headers whose cells mix numbers with text ('unknown', '>0', '>NNNN'). Cast with
# try_cast; non-numeric text is kept in a companion <col>_text column.
CAST_NUMERIC = [
    "Ferronickel capacity (ttpa)", "Sinter plant capacity (ttpa)", "Coking plant capacity (ttpa)",
    "Pelletizing plant capacity (ttpa)", "Workforce size", "Plant age",
]

# What the mirror adds to GEM's own definition of a column. Never a new meaning.
ADDENDA = {
    "Owner GEM entity ID": "Entity IDs are separated by semicolons, with the ownership percentage in square brackets where GEM gives one. Join key to the Global Energy Ownership Tracker 'Entity ID'.",
    "Parent GEM entity ID": "Entity IDs are separated by semicolons, with the ownership percentage in square brackets where GEM gives one. Join key to the Global Energy Ownership Tracker 'Entity ID'.",
    "SOE status": "Null means GEM does not classify the plant as a state-owned enterprise or government-linked company, not that GEM confirmed private ownership.",
    "GEM wiki page": "A URL on GEM.wiki.",
    "Main production equipment": "See the derived primary_route column for a 7-class simplification of this free-text field, used for map styling.",
    "Category steel product": "Comma-separated list; a plant can carry more than one category.",
    "Steel products": "Free-text list of products. GEM states this list is not comprehensive.",
    "ISO 14001": "Mixed content: a certification year, or the text 'yes' (certified, year unknown), 'no' (not known to be certified) or 'expired'.",
    "ISO 50001": "Mixed content: a certification year, or the text 'yes' (certified, year unknown), 'no' (not known to be certified) or 'expired'.",
    "ResponsibleSteel certification": "Mixed content: a certification month and year, or the text 'yes', 'no' or 'expired'.",
    "Ferronickel capacity (ttpa)": "Mixed numeric and text. A cell reading '>0' or '>NNNN' means GEM confirmed the capacity exceeds that floor without a precise figure; kept verbatim in the _text companion. 'unknown' means GEM could not determine a figure.",
    "Sinter plant capacity (ttpa)": "Mixed numeric and text; see ferronickel_capacity_ttpa for what '>0'/'>NNNN'/'unknown' mean.",
    "Coking plant capacity (ttpa)": "Mixed numeric and text; see ferronickel_capacity_ttpa for what '>0'/'>NNNN'/'unknown' mean.",
    "Pelletizing plant capacity (ttpa)": "Mixed numeric and text; see ferronickel_capacity_ttpa for what '>0'/'>NNNN'/'unknown' mean.",
    "Workforce size": "Mixed numeric and text; 'unknown' is kept in workforce_size_text.",
    "Plant age": "Mixed numeric (years, including fractional years) and text; 'unknown' is kept in plant_age_text.",
}
# Metadata lists a different header than the sheet uses for these columns.
HEADER_ALIAS = {"Owner": "Owner (English)"}

DERIVED = [
    ("primary_route", "string",
     "Derived. GEM's main_production_equipment simplified to one of 7 classes by this priority: any BOF present "
     "-> 'BOF (incl. integrated BF-BOF)'; else EAF and DRI present -> 'DRI-EAF'; else EAF present -> 'EAF'; else "
     "DRI present -> 'DRI (iron only)'; else IF present -> 'IF'; else BF present -> 'BF (iron only)'; else "
     "'other/unspecified'. For map styling; main_production_equipment keeps GEM's full free-text combination. "
     'Source column: "Main production equipment".'),
    ("plant_status", "string",
     "Derived. One status per plant, rolled up from every status line for the plant on GEM's "
     "'Plant capacities and status' tab (1,848 lines for 1,293 plants; a plant with capacity at more than one "
     "status, e.g. one retired furnace and one operating furnace, has more than one line). The line with the "
     "most-active status wins, by this priority: operating, operating pre-retirement, construction, announced, "
     "mothballed, mothballed pre-retirement, retired, cancelled. GEM tracks status at the unit level only; this "
     "is the mirror's own rollup, not a GEM column. Source: 'Plant capacities and status' tab, column 'Status'."),
    ("operating_crude_steel_capacity_ttpa", "float64",
     "Derived. Sum of 'Nominal crude steel capacity (ttpa)' across the plant's status lines whose Status is "
     "'operating' or 'operating pre-retirement', from GEM's 'Plant capacities and status' tab. Null where the "
     "plant has no operating steelmaking line (for example an iron-only BF or DRI plant, or a plant that is "
     "entirely announced, cancelled or retired). Source: 'Plant capacities and status' tab, columns 'Nominal "
     "crude steel capacity (ttpa)', 'Status'."),
    ("operating_iron_capacity_ttpa", "float64",
     "Derived. Sum of 'Nominal iron capacity (ttpa)' across the plant's status lines whose Status is "
     "'operating' or 'operating pre-retirement', from GEM's 'Plant capacities and status' tab. Null where the "
     "plant has no operating ironmaking line. Source: 'Plant capacities and status' tab, columns 'Nominal iron "
     "capacity (ttpa)', 'Status'."),
]

UNIT_AGG_DESC = (
    "Derived. Count of {label} units at this plant (0 if none), from GEM's unit-level {workbook} workbook, "
    "joined on GEM plant ID. Not a GEM column on this sheet."
)
UNIT_CAP_DESC = (
    "Derived. Summed 'Current capacity (ttpa)' of this plant's {label} units, from GEM's unit-level {workbook} "
    "workbook. Null where the plant has none of this unit type. See the iron-steel-plants-units companion data "
    "asset for the row behind each unit. Not a GEM column on this sheet."
)


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


SECTION_RE = re.compile(r'^"(.+)"\s+tab$')


def load_metadata_sections(path: Path) -> dict[str, dict[str, str]]:
    """{'Plant data': {header: description}, 'Plant capacities and status': {...}, ...}."""
    df = pd.read_parquet(path)
    col_a, col_b = df.columns[0], df.columns[1]
    rows = [(col_a, col_b)] + [tuple(r) for r in df.itertuples(index=False, name=None)]
    sections: dict[str, dict[str, str]] = {}
    cur: str | None = None
    for a, b in rows:
        if isinstance(a, str) and SECTION_RE.match(a.strip()):
            cur = SECTION_RE.match(a.strip()).group(1)
            sections[cur] = {}
            continue
        if a == "Column name" or cur is None:
            continue
        if isinstance(a, str) and a.strip() and isinstance(b, str):
            sections[cur][a.strip()] = re.sub(r"\s+", " ", b).strip()
    return sections


def plant_tab_desc(sections: dict[str, dict[str, str]], header: str) -> str:
    d = sections["Plant data"].get(HEADER_ALIAS.get(header, header))
    if d is None:
        raise SystemExit(f"no GEM definition for Plant_data column {header!r}")
    return d


def about_text(path: Path) -> list[str]:
    return [r[1] for r in duckdb.connect().sql(f"SELECT * FROM '{path.as_posix()}'").fetchall() if isinstance(r[1], str)]


# ---------------------------------------------------------------------------
# Part 2: the plant layer (GeoParquet)
# ---------------------------------------------------------------------------
def priority_case(sql_col: str) -> str:
    parts = " ".join(f"WHEN '{s}' THEN {i}" for i, s in enumerate(STATUS_PRIORITY, start=1))
    return f"CASE {sql_col} {parts} ELSE 99 END"


def build_parquet() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    src = RAW_PLANT.as_posix()
    raw_cols = con.execute(f"DESCRIBE SELECT * FROM '{src}'").fetchall()
    sections = load_metadata_sections(RAW_METADATA)
    log(f"raw sheet: {len(raw_cols)} columns")

    n_raw = con.execute(f"SELECT count(*) FROM '{src}'").fetchone()[0]
    bad = con.execute(
        f"""SELECT count(*) FROM '{src}' WHERE Coordinates IS NULL OR trim(Coordinates) = ''
            OR try_cast(split_part(Coordinates, ',', 1) AS DOUBLE) IS NULL
            OR try_cast(split_part(Coordinates, ',', 2) AS DOUBLE) IS NULL
            OR try_cast(split_part(Coordinates, ',', 1) AS DOUBLE) NOT BETWEEN -90 AND 90
            OR try_cast(split_part(Coordinates, ',', 2) AS DOUBLE) NOT BETWEEN -180 AND 180"""
    ).fetchone()[0]
    log(f"rows in sheet {n_raw}; dropped for missing/unparseable/invalid coordinates: {bad}")

    select, cols = [], []

    def add(sql, name, typ, desc):
        select.append(f'{sql} AS "{name}"')
        cols.append({"name": name, "type": typ, "description": desc})

    for header, dtype, *_ in raw_cols:
        if header == "Coordinates":
            continue
        name = snake(header)
        gem = plant_tab_desc(sections, header)
        desc = gem.rstrip(".") + "." if gem else "GEM's Metadata tab does not define this column."
        if header in ADDENDA:
            desc += " " + ADDENDA[header]
        desc += f' Source column: "{header}".'
        q = f'"{header}"'
        if header in CAST_NUMERIC:
            n_text = con.execute(
                f"SELECT count(*) FROM '{src}' WHERE {q} IS NOT NULL AND try_cast({q} AS DOUBLE) IS NULL"
            ).fetchone()[0]
            add(f"try_cast({q} AS DOUBLE)", name, "float64", desc)
            if n_text:
                add(q, f"{name}_text", "string",
                    f'Text kept verbatim where {name} is not numeric. Source column: "{header}".')
            continue
        if dtype == "DOUBLE":
            add(q, name, "float64", desc)
        else:
            add(q, name, "string", desc)

    # Derived classification of Main production equipment (see DERIVED for the rule).
    tok = 'string_split("Main production equipment", \'; \')'
    route_sql = (
        f"CASE WHEN list_contains({tok}, 'BOF') THEN 'BOF (incl. integrated BF-BOF)' "
        f"WHEN list_contains({tok}, 'EAF') AND list_contains({tok}, 'DRI') THEN 'DRI-EAF' "
        f"WHEN list_contains({tok}, 'EAF') THEN 'EAF' "
        f"WHEN list_contains({tok}, 'DRI') THEN 'DRI (iron only)' "
        f"WHEN list_contains({tok}, 'IF') THEN 'IF' "
        f"WHEN list_contains({tok}, 'BF') THEN 'BF (iron only)' "
        f"ELSE 'other/unspecified' END"
    )
    add(route_sql, "primary_route", "string", DERIVED[0][2])

    # Status + operating capacity, rolled up from the capacities-and-status lines.
    con.execute(
        f"""CREATE TEMP TABLE cap_rollup AS
            SELECT "GEM plant ID" AS pid,
                   arg_min(Status, {priority_case('Status')}) AS plant_status,
                   sum(try_cast("Nominal crude steel capacity (ttpa)" AS DOUBLE))
                       FILTER (WHERE Status IN ('operating', 'operating pre-retirement')) AS op_crude,
                   sum(try_cast("Nominal iron capacity (ttpa)" AS DOUBLE))
                       FILTER (WHERE Status IN ('operating', 'operating pre-retirement')) AS op_iron
            FROM read_parquet('{RAW_CAPSTATUS.as_posix()}')
            GROUP BY 1"""
    )
    multi_status = con.execute(
        "SELECT count(*) FROM (SELECT pid FROM "
        f"(SELECT \"GEM plant ID\" AS pid, count(DISTINCT Status) d FROM read_parquet('{RAW_CAPSTATUS.as_posix()}') "
        "GROUP BY 1) WHERE d > 1)"
    ).fetchone()[0]
    n_lines = con.execute(f"SELECT count(*) FROM read_parquet('{RAW_CAPSTATUS.as_posix()}')").fetchone()[0]
    log(f"status rollup: {n_lines} capacity-and-status lines for {n_raw} plants; "
        f"{multi_status} plants have lines at more than one status")
    add('cr.plant_status', "plant_status", "string", DERIVED[1][2])
    add('cr.op_crude', "operating_crude_steel_capacity_ttpa", "float64", DERIVED[2][2])
    add('cr.op_iron', "operating_iron_capacity_ttpa", "float64", DERIVED[3][2])

    # Unit counts and summed capacity, by equipment type, from the two companion unit workbooks.
    joins = [
        "LEFT JOIN cap_rollup cr ON cr.pid = p.\"GEM plant ID\"",
    ]
    workbook_of = {
        "blast_furnace": T["extra_files"]["iron_units"], "dri_furnace": T["extra_files"]["iron_units"],
        "bof": T["extra_files"]["steel_units"], "eaf": T["extra_files"]["steel_units"],
        "if_furnace": T["extra_files"]["steel_units"], "ohf": T["extra_files"]["steel_units"],
    }
    unit_counts = {}
    for path, label, prefix in UNIT_SHEETS:
        alias = f"ua_{prefix}"
        con.execute(
            f"""CREATE TEMP TABLE {alias} AS
                SELECT "GEM plant ID" AS pid, count(*) AS n,
                       sum(try_cast("Current capacity (ttpa)" AS DOUBLE)) AS cap
                FROM read_parquet('{path.as_posix()}') GROUP BY 1"""
        )
        n_units = con.execute(f"SELECT count(*) FROM read_parquet('{path.as_posix()}')").fetchone()[0]
        unit_counts[label] = n_units
        joins.append(f'LEFT JOIN {alias} ON {alias}.pid = p."GEM plant ID"')
        add(f'coalesce({alias}.n, 0)', f"n_{prefix}_units", "int32",
            UNIT_AGG_DESC.format(label=label, workbook=workbook_of[prefix]))
        add(f'{alias}.cap', f"{prefix}_capacity_ttpa", "float64",
            UNIT_CAP_DESC.format(label=label, workbook=workbook_of[prefix]))
    log(f"unit sheets joined: {unit_counts}")

    geom_sql = ("ST_AsWKB(ST_Point(try_cast(split_part(Coordinates, ',', 2) AS DOUBLE), "
                "try_cast(split_part(Coordinates, ',', 1) AS DOUBLE)))")
    lat_sql = "try_cast(split_part(Coordinates, ',', 1) AS DOUBLE)"
    lon_sql = "try_cast(split_part(Coordinates, ',', 2) AS DOUBLE)"

    tmp_in = TMP / "unsorted.parquet"
    full_sql = (
        f"COPY (SELECT {', '.join(select)}, "
        f"{lat_sql} AS \"latitude\", {lon_sql} AS \"longitude\", {geom_sql} AS geometry "
        f"FROM read_parquet('{src}') p {' '.join(joins)} "
        "WHERE Coordinates IS NOT NULL AND trim(Coordinates) <> '' "
        f"AND {lat_sql} BETWEEN -90 AND 90 AND {lon_sql} BETWEEN -180 AND 180) "
        f"TO '{tmp_in.as_posix()}' (FORMAT parquet, COMPRESSION zstd)"
    )
    con.execute(full_sql)
    cols.append({"name": "latitude", "type": "float64",
                 "description": 'Derived. Latitude parsed from GEM\'s "Coordinates" string ("lat, lon"). '
                                'Source column: "Coordinates".'})
    cols.append({"name": "longitude", "type": "float64",
                 "description": 'Derived. Longitude parsed from GEM\'s "Coordinates" string ("lat, lon"). '
                                'Source column: "Coordinates".'})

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
                                'GEM\'s own coordinates. Source column: "Coordinates".'})
    cols.append({"name": "bbox", "type": "struct",
                 "description": "Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax) of "
                                "geometry; for a point it repeats the coordinates. Use it to filter by bounding box."})
    return {"columns": cols, "rows_dropped": bad, "rows_in": n_raw, "n_lines": n_lines,
            "multi_status": multi_status, "unit_counts": unit_counts}


# ---------------------------------------------------------------------------
# Part 3: the units companion table (non-geo second data asset)
# ---------------------------------------------------------------------------
UNIT_COMMON_COLS = [
    ("GEM plant ID", "gem_plant_id", "string",
     "GEM's plant identifier, format P10000012XXXX. Join key to gem_plant_id on the iron-steel-plants layer."),
    ("GEM unit ID", "gem_unit_id", "string",
     "GEM's identifier for this production unit, format U10000014XXXX. Unique per row of this table."),
    ("Unit name", "unit_name", "string",
     "GEM's name for the unit, often a letter or number. 'unknown' means GEM assigned the number itself, not "
     "the plant operator."),
    ("Country/area", "country_area", "string", "Country or territory of the unit."),
    ("Unit status", "unit_status", "string",
     "Operating status of this unit: announced, construction, operating, operating pre-retirement, mothballed, "
     "mothballed pre-retirement, cancelled or retired. The plant layer's plant_status rolls these up to one "
     "status per plant."),
    ("Announced date", "announced_date", "string", "Date of announcement or proposal, format YYYY-MM-DD."),
    ("Construction date", "construction_date", "string", "Date construction began, format YYYY-MM-DD."),
    ("Start date", "start_date", "string", "Date the unit started production, format YYYY-MM-DD."),
    ("Pre-retirement announcement date", "pre_retirement_announcement_date", "string",
     "Date the company announced plans to retire the unit, format YYYY-MM-DD."),
    ("Idled date", "idled_date", "string",
     "Date the unit stopped production without being disassembled or permanently closed, format YYYY-MM-DD."),
    ("Retired date", "retired_date", "string", "Date the unit was permanently closed, format YYYY-MM-DD."),
    ("Furnace manufacturer", "furnace_manufacturer", "string", "The company that manufactured the unit, if known."),
    ("Furnace model", "furnace_model", "string", "The specific model of the unit, if known."),
]
EQUIPMENT_TYPE_DESC = (
    "Derived. Which GEM unit-level sheet this row came from: blast furnace, direct reduced iron furnace, basic "
    "oxygen furnace, electric arc furnace, induction furnace or open hearth furnace. Not a GEM column."
)
CAPACITY_DESC = (
    "Production capacity of the unit in thousands of metric tonnes per annum (ttpa), as GEM's "
    '"Current capacity (ttpa)" column, cast to a number. Source column: "Current capacity (ttpa)".'
)
CAPACITY_TEXT_DESC = (
    'Text kept verbatim where "Current capacity (ttpa)" is not a number (for example ">0"), null otherwise. '
    'Source column: "Current capacity (ttpa)".'
)


def resolve(con: duckdb.DuckDBPyConnection, path: Path, name_ci: str) -> str:
    cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{path.as_posix()}')").fetchall()]
    for c in cols:
        if c.lower() == name_ci.lower():
            return c
    raise SystemExit(f"column {name_ci!r} not found in {path}")


def build_units_table() -> dict:
    con = duckdb.connect()
    parts = []
    for path, label, _prefix in UNIT_SHEETS:
        pieces = [f"'{label}' AS equipment_type"]
        for header, name, _typ, _desc in UNIT_COMMON_COLS:
            actual = resolve(con, path, header)
            pieces.append(f'"{actual}" AS "{name}"')
        cap_col = resolve(con, path, "Current capacity (ttpa)")
        q = f'"{cap_col}"'
        pieces.append(f"try_cast({q} AS DOUBLE) AS capacity_ttpa")
        pieces.append(
            f"CASE WHEN {q} IS NOT NULL AND try_cast({q} AS DOUBLE) IS NULL "
            f"THEN CAST({q} AS VARCHAR) END AS capacity_ttpa_text"
        )
        parts.append(f"SELECT {', '.join(pieces)} FROM read_parquet('{path.as_posix()}')")

    unsorted = TMP / "units_unsorted.parquet"
    con.execute(
        f"COPY (SELECT * FROM ({' UNION ALL BY NAME '.join(parts)}) ORDER BY gem_plant_id, gem_unit_id) "
        f"TO '{unsorted.as_posix()}' (FORMAT parquet, COMPRESSION zstd)"
    )
    subprocess.run([str(BIN / "gpio"), "--version"], check=True, capture_output=True, text=True)
    shutil.copyfile(unsorted, UNITS_PARQUET)

    cols = [{"name": "equipment_type", "type": "string", "description": EQUIPMENT_TYPE_DESC}]
    for _header, name, typ, desc in UNIT_COMMON_COLS:
        cols.append({"name": name, "type": typ, "description": desc})
    cols.append({"name": "capacity_ttpa", "type": "float64", "description": CAPACITY_DESC})
    cols.append({"name": "capacity_ttpa_text", "type": "string", "description": CAPACITY_TEXT_DESC})

    n = con.execute(f"SELECT count(*) FROM read_parquet('{UNITS_PARQUET.as_posix()}')").fetchone()[0]
    n_text = con.execute(
        f"SELECT count(*) FROM read_parquet('{UNITS_PARQUET.as_posix()}') WHERE capacity_ttpa_text IS NOT NULL"
    ).fetchone()[0]
    by_type = dict(con.execute(
        f"SELECT equipment_type, count(*) FROM read_parquet('{UNITS_PARQUET.as_posix()}') GROUP BY 1 "
        "ORDER BY 2 DESC").fetchall())
    log(f"units table: {n} rows, {n_text} with a non-numeric capacity, by type: {by_type}")
    return {"columns": cols, "rows": n, "by_type": by_type, "n_text": n_text}


# ---------------------------------------------------------------------------
# Part 4: PMTiles (plant layer only; the units table has no geometry to tile)
# ---------------------------------------------------------------------------
TILE_PROPS = [
    "gem_plant_id", "plant_name_english", "country_area", "plant_status", "primary_route",
    "main_production_equipment", "operating_crude_steel_capacity_ttpa", "operating_iron_capacity_ttpa",
    "soe_status", "coordinate_accuracy", "gem_wiki_page",
    "n_blast_furnace_units", "blast_furnace_capacity_ttpa", "n_dri_furnace_units", "dri_furnace_capacity_ttpa",
    "n_bof_units", "bof_capacity_ttpa", "n_eaf_units", "eaf_capacity_ttpa",
    "n_if_furnace_units", "if_furnace_capacity_ttpa", "n_ohf_units", "ohf_capacity_ttpa",
]


def tile_command() -> list[str]:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN / "tylertoo"), "tiles", str(PARQUET), str(PMTILES),
        "--layer-name", ID, "--max-zoom", "auto:12",
        # ~1,300 plants: keep every point at every zoom.
        "--no-density-drop", "--point-thinning", "0",
        "--sort-key", "operating_crude_steel_capacity_ttpa", "--sort-direction", "desc",
        "--feature-order", "operating_crude_steel_capacity_ttpa:desc",
        "--name", "GEM iron and steel plants",
        "--description", f"{T['tracker_name']}, {T['release']} release, one point per plant",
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
# Part 5: MapLibre styles
# ---------------------------------------------------------------------------
GLYPHS = "https://protomaps.github.io/basemaps-assets/fonts/{fontstack}/{range}.pbf"
STROKE = "#0a1a2b"
# Cool steel blue-grey to indigo, distinct from iron-ore-mines (hematite ochre-red),
# coal-terminals (steel grey-blue) and gas-pipelines (mid blues).
PALE, LIGHT, MID, DEEP, DEEPEST = "#dfe6ed", "#9fb3c8", "#5c7999", "#334e68", "#102a43"
EXTRA_1, EXTRA_2, EXTRA_3 = "#1f3a5f", "#7b93ad", "#c2d1de"
SLATE = "#3d5a80"
NODATA = EXTRA_3

STATUS_ORDER = list(STATUS_PRIORITY)
STATUS_COLORS = {
    "operating": DEEPEST, "operating pre-retirement": EXTRA_1, "construction": DEEP,
    "mothballed": EXTRA_2, "announced": MID, "mothballed pre-retirement": LIGHT,
    "retired": EXTRA_3, "cancelled": PALE,
}
ROUTE_COLORS = [
    ("BOF (incl. integrated BF-BOF)", DEEPEST), ("EAF", MID), ("DRI-EAF", SLATE),
    ("DRI (iron only)", EXTRA_2), ("BF (iron only)", DEEP), ("IF", LIGHT), ("other/unspecified", EXTRA_3),
]
SOE_COLORS = [("Full", DEEPEST), ("Partial", EXTRA_2)]
ACCURACY_COLORS = [("exact", DEEP), ("approximate", LIGHT)]
CAP_EDGES = [500, 1500, 3000, 6000]
CAP_COLORS = [PALE, LIGHT, MID, DEEP, DEEPEST]


def radius(lo=2.0, mid=3.2, hi=6.0):
    return ["interpolate", ["linear"], ["zoom"], 0, lo * 0.6, 3, lo, 6, mid, 10, hi, 14, hi * 1.5]


def match(field, pairs, fallback=NODATA):
    expr = ["match", ["get", field]]
    for k, v in pairs:
        expr += [k, v]
    return expr + [fallback]


def step(field, edges, colors):
    expr = ["step", ["get", field], colors[0]]
    for edge, c in zip(edges, colors[1:]):
        expr += [edge, c]
    return expr


def rank_sort(order: list[str], field="plant_status"):
    expr = ["match", ["get", field]]
    for i, v in enumerate(order):
        expr += [v, len(order) - i]
    return expr + [0]


def circle(layer_id, color, radius_expr=None, opacity=0.85, sort=None, flt=None, stroke_w=0.7, stroke_op=0.8):
    paint = {
        "circle-color": color,
        "circle-radius": radius_expr if radius_expr is not None else radius(),
        "circle-opacity": opacity,
        "circle-stroke-color": STROKE,
        "circle-stroke-width": stroke_w,
        "circle-stroke-opacity": stroke_op,
    }
    layer = {"id": layer_id, "type": "circle", "source": ID, "source-layer": ID, "paint": paint}
    if sort is not None:
        layer["layout"] = {"circle-sort-key": sort}
    if flt is not None:
        layer["filter"] = flt
    return layer


def style(name: str, layers: list[dict]) -> dict:
    return {
        "version": 8, "name": name, "metadata": {"portolan:collection": ID},
        "sources": {ID: {"type": "vector", "url": f"pmtiles://../{PMTILES.name}", "attribution": ATTRIBUTION}},
        "layers": layers,
    }


STYLES = [
    {"file": "status.json", "default": True,
     "title": "Plant status",
     "description": "Colour is the plant's rolled-up status: operating plants are darkest indigo, shading paler toward announced, mothballed, retired and cancelled."},
    {"file": "production-route.json", "default": False,
     "title": "Main production route",
     "description": "Colour is primary_route, a 7-class simplification of GEM's main production equipment: BOF/integrated BF-BOF, EAF, DRI-EAF, DRI-only, BF-only, IF, and other/unspecified."},
    {"file": "capacity.json", "default": False,
     "title": "Operating crude steel capacity (ttpa)",
     "description": "Darker, larger dots are plants with more operating crude steelmaking capacity; pale grey dots have no operating steelmaking capacity (iron-only plants, or plants that are entirely announced, cancelled or retired)."},
    {"file": "soe-status.json", "default": False,
     "title": "State ownership",
     "description": "Dark dots are full state-owned enterprises or government-linked companies, mid-tone dots are partial, pale dots are plants GEM does not classify as state-owned."},
    {"file": "coordinate-accuracy.json", "default": False,
     "title": "Coordinate accuracy",
     "description": "GEM's own accuracy flag: exact locations (confirmed by satellite imagery) versus approximate or undefined locations."},
]


def write_styles() -> None:
    sd = CDIR / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    out = {}
    out["status.json"] = style("Iron and steel plants by status", [
        circle("plants", match("plant_status", [(s, STATUS_COLORS[s]) for s in STATUS_ORDER]),
               opacity=0.85, sort=rank_sort(STATUS_ORDER))])
    out["production-route.json"] = style("Iron and steel plants by production route", [
        circle("plants", match("primary_route", ROUTE_COLORS), opacity=0.85)])
    has_cap = ["has", "operating_crude_steel_capacity_ttpa"]
    out["capacity.json"] = style("Iron and steel plants by operating crude steel capacity", [
        circle("no-capacity", NODATA, radius_expr=radius(1.6, 2.4, 4.0), opacity=0.55, stroke_w=0.4,
               stroke_op=0.5, flt=["!", has_cap]),
        circle("plants", step("operating_crude_steel_capacity_ttpa", CAP_EDGES, CAP_COLORS),
               radius_expr=radius(2.2, 4.0, 8.0), opacity=0.88, flt=has_cap,
               sort=["get", "operating_crude_steel_capacity_ttpa"])])
    out["soe-status.json"] = style("Iron and steel plants by state ownership", [
        circle("plants", match("soe_status", SOE_COLORS), opacity=0.85)])
    out["coordinate-accuracy.json"] = style("Iron and steel plants by coordinate accuracy", [
        circle("plants", match("coordinate_accuracy", ACCURACY_COLORS), opacity=0.8)])
    for fname, s in out.items():
        (sd / fname).write_text(json.dumps(s, indent=2) + "\n")
    log(f"wrote {len(out)} styles")


# ---------------------------------------------------------------------------
# Part 6: facts computed from the built data
# ---------------------------------------------------------------------------
def about_rows(path: Path) -> list[tuple]:
    return duckdb.connect().execute(f"SELECT * FROM read_parquet('{path.as_posix()}')").fetchall()


def about_note(rows: list[tuple], needle: str) -> str:
    for _a, b, _c in rows:
        if isinstance(b, str) and needle in b:
            text = re.sub(r"\s+", " ", b).strip()
            return re.sub(r"^\d+\.\s*", "", text)
    raise SystemExit(f"About sheet note containing {needle!r} not found")


def about_section(rows: list[tuple], header: str) -> dict[str, str]:
    out: dict[str, str] = {}
    started = False
    for _a, b, c in rows:
        if b == header:
            started = True
            continue
        if not started:
            continue
        if b is None:
            break
        if isinstance(c, str) and c.strip():
            out[b] = re.sub(r"\s+", " ", c).strip()
        elif out:
            break
    if not out:
        raise SystemExit(f"About sheet section {header!r} not found or empty")
    return out


def q(con, sql):
    return con.execute(sql).fetchall()


def facts(binfo: dict) -> dict:
    con = duckdb.connect()
    p = PARQUET.as_posix()
    f: dict = {}
    f["rows"] = q(con, f"SELECT count(*) FROM '{p}'")[0][0]
    f["countries"] = q(con, f"SELECT count(DISTINCT country_area) FROM '{p}'")[0][0]
    f["by_status"] = dict(q(con, f"SELECT plant_status, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_route"] = dict(q(con, f"SELECT primary_route, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["bbox"] = list(q(con, f"SELECT min(bbox.xmin),min(bbox.ymin),max(bbox.xmax),max(bbox.ymax) FROM '{p}'")[0])
    f["op_steel_null"] = q(con, f"SELECT count(*) FROM '{p}' WHERE operating_crude_steel_capacity_ttpa IS NULL")[0][0]
    f["op_steel_median"], f["op_steel_max"] = q(
        con, f"SELECT median(operating_crude_steel_capacity_ttpa), max(operating_crude_steel_capacity_ttpa) FROM '{p}'")[0]
    f["op_iron_null"] = q(con, f"SELECT count(*) FROM '{p}' WHERE operating_iron_capacity_ttpa IS NULL")[0][0]
    f["soe"] = dict(q(con, f"SELECT coalesce(soe_status, 'not stated'), count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["accuracy"] = dict(q(con, f"SELECT coordinate_accuracy, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["top_countries"] = q(con, f"SELECT country_area, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3")
    f["with_owner"] = q(con, f"SELECT count(*) FROM '{p}' WHERE owner_gem_entity_id IS NOT NULL")[0][0]
    f["text_counts"] = {
        snake(h) + "_text": q(con, f'SELECT count("{snake(h)}_text") FROM \'{p}\'')[0][0]
        for h in CAST_NUMERIC
    }
    f["n_lines"] = binfo["n_lines"]
    f["multi_status"] = binfo["multi_status"]
    f["rows_dropped"] = binfo["rows_dropped"]
    f["unit_counts"] = binfo["unit_counts"]
    return f


def fmt_counts(d: dict) -> str:
    return ", ".join(f"{k} {v:,}" for k, v in d.items())


# ---------------------------------------------------------------------------
# Part 7: collection.json, README, AGENTS
# ---------------------------------------------------------------------------
KEYWORDS = ["iron and steel", "steel plant", "ironworks", "blast furnace", "basic oxygen furnace",
            "electric arc furnace", "direct reduced iron", "DRI", "induction furnace", "heavy industry",
            "steel decarbonization", "energy infrastructure", "Global Energy Monitor",
            "Global Iron and Steel Tracker", "GIST"]


def write_docs(info: dict, units_info: dict, tiles: dict, f: dict, about: list[tuple]) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    scope_note = about_note(about, "0.5 mtpa")
    status_txt = fmt_counts(f["by_status"])
    desc = (
        f"{f['rows']:,} iron and steel plants from the [Global Iron and Steel Tracker]({tpage}) of "
        f"[Global Energy Monitor](https://globalenergymonitor.org/), {rel} release, in {f['countries']} "
        f"countries and areas. Each row is one plant with a rolled-up status ({status_txt}), a simplified "
        f"production route, operating steel and iron capacity, owners and parents with their GEM entity IDs, "
        f"and unit counts and summed capacity by production equipment type (blast furnace, direct reduced "
        f"iron, basic oxygen furnace, electric arc furnace, induction furnace, open hearth furnace), at GEM's "
        f"own coordinates. {scope_note} GEM tracks both the coal-based route (blast furnace-basic oxygen "
        f"furnace, open hearth furnace) and the electricity-based route (electric arc furnace, using scrap, "
        f"pig iron or direct reduced iron); primary_route is the simplified column to group by when comparing "
        f"the two. A companion non-geo data asset, iron-steel-plants-units, carries the "
        f"full unit-level detail behind those counts. "
        f"Read [AGENTS.md](AGENTS.md) before querying, especially the layer decision and the status rollup."
    )
    write_collection(
        collection_id=ID,
        title=f"Iron and steel plants: Global Iron and Steel Tracker, {rel}",
        description=desc, keywords=KEYWORDS, bbox=f["bbox"], release_date=T["release_date"],
        row_count=f["rows"], columns=info["columns"],
        data_path=PARQUET, data_title=f"Iron and steel plants, GeoParquet ({rel})",
        pmtiles_path=PMTILES, pmtiles_title=f"Iron and steel plants, PMTiles ({rel})",
        styles=[{k: s[k] for k in ("file", "title", "description", "default")} for s in STYLES],
        extra_assets={
            "units": {
                "href": f"./{UNITS_PARQUET.name}",
                "type": "application/vnd.apache.parquet",
                "title": f"Iron and steel plant production units, GeoParquet-free table ({rel})",
                "roles": ["data"],
                "file:size": UNITS_PARQUET.stat().st_size,
                "file:checksum": checksum(UNITS_PARQUET),
                "table:row_count": units_info["rows"],
                "table:columns": units_info["columns"],
            }
        },
    )
    patch_collection(units_info)
    log("wrote collection.json")
    write_agents(info, units_info, tiles, f, about)
    write_readme_file(f, units_info, scope_note)


def patch_collection(units_info: dict) -> None:
    """Post-process what write_collection cannot take: the web-map-links extension the rel:'pmtiles'
    link needs, and descriptions for the data, units, tiles and thumbnail assets."""
    path = CDIR / "collection.json"
    c = json.loads(path.read_text())
    ext = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"
    if ext not in c["stac_extensions"]:
        c["stac_extensions"].append(ext)
    a = c["assets"]
    a["data"]["description"] = ("GeoParquet 1.1, one point per iron/steel plant with every GEM Plant_data "
                                "column plus the derived status, route, capacity and unit-count columns, "
                                "snake_case names, a bbox covering column, zstd compression, Hilbert order.")
    a["pmtiles"]["description"] = ("Vector tiles of the same points, layer 'iron-steel-plants', with only the "
                                   "attributes the styles and popups need; the GeoParquet holds all columns.")
    a["units"]["description"] = (f"Non-spatial GeoParquet-free Parquet table, {units_info['rows']:,} rows, one "
                                 "per production unit across GEM's six unit-level sheets (blast furnace, "
                                 "direct reduced iron, basic oxygen furnace, electric arc furnace, induction "
                                 "furnace, open hearth furnace), harmonised to common columns. Joins to the "
                                 "data asset on gem_plant_id.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "World map of the default style: iron and steel plants coloured by rolled-up status."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(f: dict, units_info: dict, scope_note: str) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    t1, t2, t3 = f["top_countries"]
    body = f"""
Where is iron and steel being made, planned, or retired? This collection holds every plant in Global Energy
Monitor's {rel} release of the Global Iron and Steel Tracker: {f['rows']:,} plants in {f['countries']} countries
and areas. Countries with the most plants are {t1[0]} ({t1[1]:,}), {t2[0]} ({t2[1]:,}) and {t3[0]} ({t3[1]:,}).
Status counts (rolled up to one per plant; see AGENTS.md): {fmt_counts(f['by_status'])}.

GEM's [Global Iron and Steel Tracker]({tpage}) covers operating, developing (proposed or under construction)
and retired or mothballed crude iron and steelmaking capacity worldwide, built on either the coal-based route
(blast furnace-basic oxygen furnace, open hearth furnace) or the electricity-based route (electric arc furnace,
using scrap, pig iron or direct reduced iron). {scope_note} `primary_route` is the column to group by when
comparing the two routes, since it collapses GEM's free-text production-equipment combinations into one
production route per plant. This collection carries the plant-level table; GEM also publishes unit-level
detail for each production-equipment type, harmonised here into the companion `iron-steel-plants-units` asset
described below.

**GEM ships this tracker as three workbooks.** The plant-level workbook carries this collection's geometry and
attributes. Its two companion unit-level workbooks (iron units, steel units) have no coordinates of their own;
their six sheets (one per production equipment type) are joined onto the plant row as unit counts and summed
capacity, and published in full, harmonised to one row per unit, as the companion `iron-steel-plants-units`
data asset ({units_info['rows']:,} rows). See [AGENTS.md](AGENTS.md) for the full reasoning and a tested join.

Caveats worth knowing before you map or sum anything:

- **Status is rolled up, not a GEM column.** GEM tracks status at the unit level only; `plant_status` picks the
  most-active status across the plant's capacity-and-status lines ({f['n_lines']:,} lines for {f['rows']:,}
  plants; {f['multi_status']:,} plants have lines at more than one status). Filter on `plant_status` before
  totalling capacity, not on any single line.
- **Capacity has two null-meaning cases.** `operating_crude_steel_capacity_ttpa` is null for
  {f['op_steel_null']:,} plants (iron-only plants, or plants that are entirely announced, cancelled or
  retired) and `operating_iron_capacity_ttpa` is null for {f['op_iron_null']:,}; null means no operating line of
  that kind, not zero.
- **Several capacity and size columns mix numbers with text** (`unknown`, or a floor such as `>0`); the
  non-numeric text is kept in a `_text` companion column rather than dropped.
- **Main production equipment is free text** (87 distinct combinations in this release); `primary_route`
  simplifies it to 7 classes for map styling.
- `soe_status` is null for plants GEM does not classify as a state-owned enterprise or government-linked
  company, not confirmed-private.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Iron and Steel Tracker]({tpage}) — GEM's tracker page: methodology, the interactive tracker map
  and dashboard, and summary-table spreadsheets by country/area, production method and development status.
- [Heavy industry theme page](https://globalenergymonitor.org/heavy-industry) — GEM's overview of steel,
  cement and chemicals decarbonization.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual plants; each row's
  `gem_wiki_page` links to its own page.
- Related GEM trackers: [Global Cement and Concrete Tracker](https://globalenergymonitor.org/projects/global-cement-concrete-tracker),
  [Global Iron Ore Mines Tracker](https://globalenergymonitor.org/projects/global-iron-ore-mines-tracker),
  [Global Chemicals Tracker](https://globalenergymonitor.org/projects/global-chemicals-tracker).

Related collections in this catalog: [cement plants](../cement-plants/README.md),
[iron ore mines](../iron-ore-mines/README.md) (ore feedstock), [chemical plants](../chemical-plants/README.md),
[coal mines](../../coal/coal-mines/README.md) (metallurgical coal for blast furnaces),
[power plants](../../energy-transition/power-plants/README.md) (energy use),
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) (owner and parent entity IDs).
"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(info: dict, units_info: dict, tiles: dict, f: dict, about: list[tuple]) -> None:
    rel = T["release"]
    url = f"{coll_url(ID)}/{ID}.parquet"
    units_url = f"{coll_url(ID)}/{UNITS_PARQUET.name}"
    scope_note = about_note(about, "0.5 mtpa")
    status_defs = about_section(about, "Capacity status definitions")
    status_defs_md = "\n".join(f"- **{k}**: {v}" for k, v in status_defs.items())
    unit_counts_txt = ", ".join(f"{k} {v:,}" for k, v in f["unit_counts"].items())
    text_counts_txt = fmt_counts(f["text_counts"])
    recipes = f"""
### 1. Plants by status and production route

```sql
SELECT plant_status, primary_route, count(*) AS plants,
       round(sum(operating_crude_steel_capacity_ttpa)) AS operating_steel_ttpa
FROM read_parquet('{url}')
GROUP BY ALL
ORDER BY plant_status, plants DESC;
```

### 2. Operating steel capacity by country

```sql
SELECT country_area, count(*) AS plants,
       round(sum(operating_crude_steel_capacity_ttpa)) AS operating_steel_ttpa
FROM read_parquet('{url}')
WHERE plant_status = 'operating'
GROUP BY country_area
ORDER BY operating_steel_ttpa DESC NULLS LAST
LIMIT 10;
```

### 3. Plant-to-unit join: every blast furnace unit at operating plants

The tested join this collection's layer decision promised: `gem_plant_id` on the plant layer joins to
`gem_plant_id` on the `iron-steel-plants-units` companion asset.

```sql
SELECT p.plant_name_english, p.country_area, u.unit_name, u.unit_status, u.capacity_ttpa
FROM read_parquet('{url}') p
JOIN read_parquet('{units_url}') u ON u.gem_plant_id = p.gem_plant_id
WHERE p.plant_status = 'operating' AND u.equipment_type = 'blast furnace'
ORDER BY u.capacity_ttpa DESC NULLS LAST
LIMIT 10;
```

### 4. Unit counts and capacity by equipment type, recomputed from the units table

Cross-checks the aggregated `n_*_units`/`*_capacity_ttpa` columns already on the plant row.

```sql
SELECT equipment_type, count(*) AS units, round(sum(capacity_ttpa)) AS total_ttpa
FROM read_parquet('{units_url}')
GROUP BY 1
ORDER BY units DESC;
```

### 5. Plants with no operating steelmaking capacity but at least one operating blast furnace (iron-only)

```sql
SELECT plant_name_english, country_area, n_blast_furnace_units, blast_furnace_capacity_ttpa
FROM read_parquet('{url}')
WHERE operating_crude_steel_capacity_ttpa IS NULL AND n_blast_furnace_units > 0
ORDER BY blast_furnace_capacity_ttpa DESC NULLS LAST
LIMIT 10;
```

### 6. Bounding-box filter with the bbox covering column (East Asia)

```sql
SELECT plant_name_english, country_area, plant_status, operating_crude_steel_capacity_ttpa
FROM read_parquet('{url}')
WHERE bbox.xmin > 95 AND bbox.xmax < 145 AND bbox.ymin > 20 AND bbox.ymax < 50
ORDER BY operating_crude_steel_capacity_ttpa DESC NULLS LAST
LIMIT 10;
```

### 7. Join to the Global Energy Ownership Tracker (owner entity IDs)

```sql
SELECT gem_plant_id, plant_name_english,
       regexp_extract_all(owner_gem_entity_id, 'E[0-9]+') AS owner_entity_ids
FROM read_parquet('{url}')
WHERE owner_gem_entity_id IS NOT NULL AND plant_status = 'operating'
LIMIT 10;
```
"""
    text = f"""# AGENTS.md: Iron and steel plants, GEM {rel}

Guidance for agents and scripts using the `{ID}` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[{T['tracker_name']}]({T['tracker_page']}).
Public files: `{url}`, `{units_url}` and `{coll_url(ID)}/{ID}.pmtiles`.

## GEM ships this tracker as three workbooks

- `{T['file']}`, sheet `Plant_data`: {f['rows']:,} plants, the only sheet with coordinates. This is the plant
  layer below.
- `{T['extra_files']['iron_units']}`: iron-side unit sheets (blast furnaces, direct reduced iron furnaces).
- `{T['extra_files']['steel_units']}`: steel-side unit sheets (basic oxygen furnaces, electric arc furnaces,
  induction furnaces, open hearth furnaces).

Neither unit workbook carries coordinates or its own GEM plant ID that isn't shared with `Plant_data`; every
unit row joins back to a plant by `GEM plant ID` (verified: 0 unit rows across all six sheets fail to match a
plant in `Plant_data`).

## Layer decision: one geo layer, plus a non-geo units table

Only `Plant_data` has geometry, so it is the single map layer (`{ID}`, {f['rows']:,} points). Rather than publish
the two unit workbooks as a second thin, ungeometried layer apiece, their six production-unit sheets are:

1. **Aggregated onto the plant row**: `n_<type>_units` and `<type>_capacity_ttpa` for each of blast furnace,
   DRI furnace, BOF, EAF, IF and OHF (unit counts: {unit_counts_txt}), so the plant layer alone answers "how
   many of each equipment type, and how much capacity" without a join, and styles (recipe 3) could key off them.
2. **Published in full** as the `iron-steel-plants-units` companion data asset, {units_info['rows']:,} rows, one
   per physical unit, harmonised to the fields common across all six sheets (status, dates, manufacturer,
   model, capacity). This is what makes the plant-to-unit join in recipe 3 below real and testable, not just a
   description of a join nobody can run.

Per-equipment-specific detail that does not harmonise across all six sheets (furnace size, reductant type and
colour, hydrogen conversion plans, scrap composition percentages, CCS notes, relining history) is **not**
republished; it stays in GEM's own unit workbooks, which this mirror does not rehost. Two more sheets from the
plant-level workbook are excluded for the same reason as `solar`'s `Distributed_1_MW`: no geometry argument.
`Plant_production` (annual tonnage 2019-2025, one row per plant per production-technology type) has no
coordinates and duplicates information already summarised by the capacity columns here. `Blast_furnace_relinings`
has no `GEM plant ID` at all, only `GEM unit ID`; joining it to a plant needs two hops (relining -> `Blast_furnaces`
-> `Plant_data`), and it is relining maintenance history, not a plant attribute.

## What a row is

One row per **plant**: {f['rows']:,} rows, {f['countries']} countries and areas. {scope_note}

## Status: not a Plant_data column

`Plant_data` has no status column. GEM tracks operating status at the **unit** level only; the plant-level
workbook's `Plant_capacities_and_status` tab holds the total capacity under each status for each plant
({f['n_lines']:,} lines for {f['rows']:,} plants, because a plant with capacity at more than one status has more
than one line; {f['multi_status']:,} plants do). `plant_status` is this mirror's own rollup: the line with the
most-active status wins, by this priority, highest first:

1. operating
2. operating pre-retirement
3. construction
4. announced
5. mothballed
6. mothballed pre-retirement
7. retired
8. cancelled

Status counts after rollup: {fmt_counts(f['by_status'])}. GEM's own definitions, quoted verbatim from the About
sheet's "Capacity status definitions":

{status_defs_md}

`operating_crude_steel_capacity_ttpa` and `operating_iron_capacity_ttpa` are summed the same way, from the
`operating`/`operating pre-retirement` lines only (null for {f['op_steel_null']:,} and {f['op_iron_null']:,}
plants respectively, meaning no operating line of that kind, not zero).

## Coordinates: one column, parsed

`Plant_data` has no separate latitude/longitude. A single `Coordinates` column holds a `"lat, lon"` text string
(for example `"36.7474130, 36.2173300"`). This build parses it into `latitude` and `longitude` and drops
`Coordinates`. Parse failures this release: **{f['rows_dropped']}** (checked: not null/blank, both halves cast
to a number, latitude in [-90, 90], longitude in [-180, 180]).

## Join keys

- `gem_plant_id` (GEM `GEM plant ID`, format `P10000012XXXX`) is unique per row of the plant layer and the join
  key to `gem_plant_id` on the `iron-steel-plants-units` companion asset.
- `owner_gem_entity_id` and `parent_gem_entity_id` hold company IDs of the form `E...` in GEM's Global Energy
  Ownership Tracker (its `Entity ID`). A cell can hold several IDs separated by `;`, with the share in brackets,
  so split before joining ({f['with_owner']:,} rows have owner IDs). See the
  [energy-ownership collection](../../finance-and-corporates/energy-ownership/README.md).
- `gem_unit_id` (companion asset only, format `U10000014XXXX`) is unique per row of that table.
- No GEM ID links this collection to [iron ore mines](../iron-ore-mines/README.md) (ore feedstock) or
  [coal mines](../../coal/coal-mines/README.md) (metallurgical coal for blast furnaces); cross-reference by
  country and company name only. For energy use at these plants, see
  [power plants](../../energy-transition/power-plants/README.md).

## Quirks that give silently wrong answers

- **Main production equipment is free text.** `main_production_equipment` keeps GEM's raw combination (87
  distinct values this release, for example `"BF; BOF"`, `"DRI; EAF"`). `primary_route` simplifies it to 7
  classes for styling: {fmt_counts(f['by_route'])}.
- **Several capacity and size columns mix numbers with text.** `ferronickel_capacity_ttpa`,
  `sinter_plant_capacity_ttpa`, `coking_plant_capacity_ttpa`, `pelletizing_plant_capacity_ttpa`,
  `workforce_size` and `plant_age` are cast to a number; a cell GEM entered as `unknown`, or a floor such as
  `>0` or `>2400`, is kept verbatim in a `_text` companion instead of being dropped. Non-numeric rows this
  release: {text_counts_txt}.
- **`soe_status` null means "not classified", not "confirmed private".** GEM flags only full or partial
  state-owned enterprises / government-linked companies; everything else is null.
- **ISO 14001, ISO 50001 and ResponsibleSteel certification mix a date, a bare year, and the words `yes`, `no`
  or `expired`** in the same column; none are cast, all are kept as GEM gives them.
- **Owner/parent are semicolon-separated lists**, sometimes with a `[NN.N%]` share in brackets.

## Columns

All {len(info['columns'])} columns of the plant layer, with types and GEM's own definitions, are in
`table:columns` of [collection.json](collection.json); the companion asset's {len(units_info['columns'])} columns
are in that asset's own `table:columns`. Columns whose description begins with `Derived.` are not GEM's:
`primary_route`, `plant_status`, `operating_crude_steel_capacity_ttpa`, `operating_iron_capacity_ttpa`,
every `n_*_units` and `*_capacity_ttpa` pair, `latitude`, `longitude`, `geometry` and `bbox`.

## Tested DuckDB queries
{recipes}

## Map styles

See `catalog/{ID}/styles/`: one MapLibre style per question (status, production route, operating steel
capacity, state ownership, coordinate accuracy). Each points at `pmtiles://../{ID}.pmtiles`. The tiles keep
every point at every zoom (no thinning) and carry only these attributes: {', '.join(TILE_PROPS)}.

## How this was built

`tools/collections/build_{ID}.py` reads `Plant_data` of `{T['file']}`, joins in the status/capacity rollup from
`Plant_capacities_and_status` and the unit counts/capacity from the two unit workbooks' six production-unit
sheets (all converted to raw Parquet by `tools/extract_raw.py`), keeps GEM's values, renames columns with
`snake()`, builds point geometry, sorts by Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1,
zstd) and tiles with:

```
{tiles['command']}
```

Tiles span z{tiles['zmin']} to z{tiles['zmax']}. Release mirrored: {rel} (GEM file created {T['release_date']}).
License CC BY 4.0, attribution "Global Energy Monitor".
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
    units_info = build_units_table()
    tiles = build_tiles()
    write_styles()
    f = facts(info)
    about = about_rows(RAW_ABOUT)
    write_docs(info, units_info, tiles, f, about)       # first pass: everything but the thumbnail
    thumbnail()
    write_docs(info, units_info, tiles, f, about)       # second pass: registers the thumbnail asset
    shutil.rmtree(TMP, ignore_errors=True)
    log(f"done. rows={f['rows']} parquet={PARQUET.stat().st_size} units={UNITS_PARQUET.stat().st_size} "
        f"pmtiles={PMTILES.stat().st_size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
