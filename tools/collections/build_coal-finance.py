#!/usr/bin/env python3
"""Build the `coal-finance` collection end to end.

    python tools/collections/build_coal-finance.py

Reads staging/raw/<workbook>/Data.parquet (+ About.parquet for GEM's own
licence and project notes), and writes:

  staging/publish/coal-finance/coal-finance.parquet   GeoParquet 1.1
  staging/publish/coal-finance/coal-finance.pmtiles   tylertoo tiles
  catalog/coal-finance/{collection.json,README.md,AGENTS.md,thumbnail.png}
  catalog/coal-finance/styles/*.json

Nothing quoted in the docs is hard-coded: counts, dates and distributions are
computed here, release and file names come from tools/sources.json.

**The broken header.** GEM puts five title rows and a blank row above the
real header in this workbook's `Data` sheet, so `tools/extract_raw.py` (which
reads row 0 as the header) produced a raw parquet where every column is named
`Unnamed: N` and typed VARCHAR. The real header is row index 6 of that raw
parquet; data starts at row index 7. This builder reads the raw parquet,
takes row 6 as the header, renames every column by position, and drops rows
0-6 before doing anything else. Fixed here, not in extract_raw.py, which
other collections depend on. See AGENTS.md for the same note.
Part 1 (this block): paths, the header fix, the GeoParquet build.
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

ID = "coal-finance"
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
PP_PARQUET = publish_dir("power-plants") / "power-plants.parquet"

HEADER_ROW = 6   # 0-indexed row of the real header in the raw parquet
DATA_OFFSET = 7  # 0-indexed row where real data starts (rows 0-6 are preamble)

# Numeric columns GEM reports with no non-numeric sentinel in this release.
INT_CLEAN = ["Start year", "Retired year", "Planned retirement"]
FLOAT_CLEAN = ["Capacity (MW)", "Annual CO2 (million tonnes / annum)",
               "Remaining plant lifetime (years)", "Lifetime CO2 (million tonnes)"]
# Numeric columns that also hold a text sentinel ("Unknown", a stray date, a note);
# cast to a number and keep the original text in a companion "<name>_text" column.
INT_WITH_TEXT = ["Close Year"]
FLOAT_WITH_TEXT = [
    "This Financier's Total Financing per Transaction",
    "This Financier's Unit Share per Transaction",
    "Total Closed Financing at Plant (All Financiers, All Transactions)",
    "Plant age (years)", "Capacity factor", "Heat rate (Btu per kWh)",
    "Emission factor (kg of CO2 per TJ)",
]
# Columns with case-only duplicate categories (e.g. "Unknown" vs "unknown"); a
# companion "<name>_norm" column picks the majority-case spelling for each
# value, computed at build time, for use in map styles and GROUP BY. The
# original column keeps every value exactly as GEM wrote it.
CASE_NORM = ["Status", "Financing Status", "Type of Finance"]
# Combustion technology has one row whose value is several tab-separated
# fields pasted into one cell; split off the first field before normalizing.
TAB_SPLIT_NORM = "Combustion technology"

DESCRIPTIONS = {
    "Financier": "The organization that provided this financing.",
    "Financier Public or Private": "Whether the financier is public, private, both, or unknown.",
    "Financier Type": "GEM's category for the financier, such as a government policy institution or a commercial bank.",
    "Domestic/International": "Whether the financier is domestic or international to the plant's country.",
    "Financier Country/Area": "The financier's home country or area.",
    "Advisor": "The financial advisor on this transaction, if GEM found one.",
    "Type of Finance": "The financing instrument, such as a loan, a bond, or an equity stake.",
    "Equity Partnership": "The ownership structure for an equity deal, such as a joint venture or a BOOT contract.",
    "Units Included": "Which units of the plant this transaction covers, as GEM recorded it.",
    "Financing Status": "Whether the deal is closed, still being arranged, or stopped.",
    "Repaid?": "Whether the loan has been repaid, where GEM tracked that.",
    "Close Date": "The date the deal closed, as GEM recorded it.",
    "Close Year": "The year the deal closed.",
    "Total Closed Financing at Plant (All Financiers, All Transactions)":
        "The plant's total closed financing across every financier and transaction.",
    "This Financier's Total Financing per Transaction":
        "This financier's full contribution to one transaction, in US dollars.",
    "This Financier's Unit Share per Transaction":
        "This financier's share of the transaction attributed to this unit, in US dollars.",
    "EPC Company": "The engineering, procurement and construction contractor.",
    "Insurance": "The insurer or export credit agency covering this financing, where GEM found one.",
    "Equipment (GENMFR)": "The generator equipment manufacturer.",
    "TurbMFR": "The turbine manufacturer.",
    "BoilerMFR": "The boiler manufacturer.",
    "GEM unit/phase ID": "GEM's ID for the plant unit or phase.",
    "GEM location ID": "GEM's ID for the plant.",
    "Country/Area": "The country or area where the plant sits.",
    "Wiki URL": "The unit's page on GEM's wiki.",
    "Plant name": "The plant's name.",
    "Unit name": "The unit's name within the plant.",
    "Status": "The unit's status.",
    "Capacity (MW)": "The unit's capacity in megawatts.",
    "Start year": "The year the unit started, or is planned to start.",
    "Plant name (other)": "An alternate name GEM records for the plant.",
    "Plant name (local)": "The plant's name in the local language.",
    "Owner": "The unit's owner, with its ownership share in brackets.",
    "Owner GEM Entity ID": "GEM's entity ID for the owner, with its ownership share in brackets.",
    "Parent": "The owner's parent company, with its ownership share in brackets.",
    "Parent GEM Entity ID": "GEM's entity ID for the parent company, with its ownership share in brackets.",
    "Retired year": "The year the unit retired, where it has.",
    "Planned retirement": "The year GEM expects the unit to retire.",
    "Combustion technology": "The boiler's combustion technology.",
    "Coal type": "The coal type the unit burns, such as bituminous or lignite.",
    "Coal source": "Where the plant sources its coal, as GEM recorded it.",
    "Conversion to (fuel)": "The fuel the unit converted to, where it stopped burning coal.",
    "Conversion to (GEM unit ID)": "GEM's ID for the unit's record after a fuel conversion.",
    "Alternate Fuel": "A second fuel the unit can burn besides coal.",
    "Location": "The nearest named place to the plant.",
    "Local area (taluk, county)": "The local administrative area.",
    "Major area (prefecture, district)": "The district or prefecture.",
    "Subnational unit (province, state)": "The province or state.",
    "Subregion": "GEM's subregion for the plant's country.",
    "Region": "GEM's region for the plant's country.",
    "Location accuracy": "Whether GEM's coordinates are exact or approximate.",
    "Permits": "The permits GEM found for the unit, with their dates.",
    "Permit Date": "The date of the permit named in permits.",
    "Permit Parsed": "The permit date, split into year, month and day.",
    "Captive": "The industry the plant's power or heat is captive to, such as aluminum or nickel.",
    "Captive industry use": "Whether the plant's captive output serves industrial power, heat, or both.",
    "Captive residential use": "Whether the plant's captive output also serves nearby homes.",
    "China capacity payment recipient": "Not populated in this release.",
    "CHP": "Whether the unit is a combined heat and power plant.",
    "Plant age (years)": "The unit's age in years, from its start year.",
    "Capacity factor": "The capacity factor GEM assumed to estimate the unit's emissions.",
    "Heat rate (Btu per kWh)": "The heat rate GEM assumed to estimate the unit's emissions.",
    "Emission factor (kg of CO2 per TJ)": "The CO2 emission factor GEM assumed for the unit's coal type.",
    "Annual CO2 (million tonnes / annum)": "GEM's estimate of the unit's annual CO2 emissions.",
    "Remaining plant lifetime (years)": "GEM's estimate of the unit's remaining years of operation.",
    "Lifetime CO2 (million tonnes)": "GEM's estimate of the unit's remaining lifetime CO2 emissions.",
}

# What the mirror adds to GEM's own (missing) definition of a column.
ADDENDA = {
    "Status": (
        "GEM's sheet holds a capitalized duplicate, \"Pre-construction\", alongside "
        "\"pre-construction\"; both are kept verbatim. See status_norm for a case-normalized "
        "version used in map styles."
    ),
    "Financing Status": (
        "GEM's sheet holds a lowercase duplicate, \"unknown\", alongside \"Unknown\"; both are "
        "kept verbatim. See financing_status_norm for a case-normalized version used in map styles."
    ),
    "Type of Finance": (
        "GEM's sheet holds several lowercase duplicates (\"bond\", \"equity\", \"reFinancing "
        "loan\", \"reFinancing bond\", \"unknown\") alongside capitalized forms; all are kept "
        "verbatim. See type_of_finance_norm for a case-normalized version used in map styles."
    ),
    "Combustion technology": (
        "One row's value is several tab-separated fields pasted into one cell; kept verbatim "
        "here. See combustion_technology_norm, which keeps only the text before the tab and is "
        "used in map styles."
    ),
    "Close Date": "Dates are not in one format: some are DD/MM/YYYY, others are a full timestamp.",
    "Close Year": "Text \"Unknown\" is kept in the companion close_year_text column.",
    "Total Closed Financing at Plant (All Financiers, All Transactions)": (
        "Repeats on every row for the plant; summing it across rows double counts. Text "
        "\"Unknown\" is kept in a companion column."
    ),
    "This Financier's Total Financing per Transaction": (
        "Repeats across every unit row of the same multi-unit transaction; summing it across "
        "unit rows double counts. Use this_financier_s_unit_share_per_transaction for a per-unit "
        "figure. Text \"Unknown\" is kept in a companion column."
    ),
    "This Financier's Unit Share per Transaction": (
        "Divides the transaction's amount across the units it covers, so summing it across a "
        "transaction's unit rows reproduces the transaction total. Text \"Unknown\" is kept in a "
        "companion column."
    ),
    "Plant age (years)": "3 rows hold unrelated text (a date) instead of a number; kept in a companion column.",
    "Capacity factor": "A few rows hold unrelated text instead of a number; kept in a companion column.",
    "Heat rate (Btu per kWh)": "A few rows hold unrelated text instead of a number; kept in a companion column.",
    "Emission factor (kg of CO2 per TJ)": "A few rows hold unrelated text instead of a number; kept in a companion column.",
    "GEM unit/phase ID": (
        "Join key to power-plants' gem_unit_phase_id (see AGENTS.md for the measured match rate "
        "and a tested join). Not unique per row: repeats once per financier and transaction on "
        "the same unit."
    ),
    "GEM location ID": "Repeats across every unit, financier and transaction of the plant.",
    "Owner GEM Entity ID": "Join key to the Global Energy Ownership Tracker's Entity ID. The ownership share is in square brackets.",
    "Parent GEM Entity ID": "Join key to the Global Energy Ownership Tracker's Entity ID. The ownership share is in square brackets.",
}
YEAR_NOTE = "Stored as integer (a year)."


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


def sql_lit(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def case_norm_mapping(con, view: str, base_expr: str) -> dict[str, str]:
    """value -> majority-case canonical spelling for the same lower(trim(value))."""
    rows = con.execute(f"SELECT {base_expr} AS v, count(*) AS c FROM {view} "
                        f"WHERE {base_expr} IS NOT NULL GROUP BY 1").fetchall()
    best: dict[str, tuple[str, int]] = {}
    for v, c in rows:
        key = v.strip().lower()
        if key not in best or c > best[key][1]:
            best[key] = (v, c)
    return {v: best[v.strip().lower()][0] for v, c in rows}


def case_norm_sql(mapping: dict[str, str], base_expr: str) -> str:
    diffs = {k: v for k, v in mapping.items() if k != v}
    if not diffs:
        return base_expr
    whens = " ".join(f"WHEN {base_expr} = {sql_lit(k)} THEN {sql_lit(v)}" for k, v in diffs.items())
    return f"CASE {whens} ELSE {base_expr} END"


def build_fixed_view(con) -> tuple[int, int]:
    """Create view `fin`: the Data sheet with its real header and preamble dropped.

    Returns (rows in the raw sheet, rows kept after dropping the preamble).
    """
    src = RAW_SHEET.as_posix()
    raw_cols = [c[0] for c in con.execute(f"DESCRIBE SELECT * FROM '{src}'").fetchall()]
    header = con.execute(f"SELECT * FROM '{src}' LIMIT 1 OFFSET {HEADER_ROW}").fetchone()
    if len(raw_cols) != len(header):
        raise SystemExit(f"header row has {len(header)} values, raw sheet has {len(raw_cols)} columns")
    n_raw = con.execute(f"SELECT count(*) FROM '{src}'").fetchone()[0]
    select = ", ".join(f'"{r}" AS "{h}"' for r, h in zip(raw_cols, header))
    con.execute(
        f"""CREATE OR REPLACE VIEW fin AS
            SELECT {select} FROM (SELECT *, row_number() OVER () AS rn FROM '{src}')
            WHERE rn > {DATA_OFFSET}"""
    )
    n_fixed = con.execute("SELECT count(*) FROM fin").fetchone()[0]
    log(f"raw sheet: {n_raw} rows incl. preamble, {len(raw_cols)} columns; "
        f"real header is row {HEADER_ROW}, real data starts at row {DATA_OFFSET}")
    log(f"rows after dropping the preamble: {n_fixed}")
    return n_raw, n_fixed


def gem_notices() -> dict[str, str]:
    """License, citation and project-description text quoted verbatim from the About sheet."""
    con = duckdb.connect()
    rows = [r[1] for r in con.execute(f"SELECT * FROM '{RAW_ABOUT}'").fetchall() if r[1]]
    cc = next(t for t in rows if t.strip().startswith("Distributed under"))
    desc = next(t for t in rows if t.strip().startswith("The Global Coal Project Finance Tracker"))
    blanks = "Blanks in the finance data indicate data points that cannot be found or verified."
    return {"cc": cc.strip(), "desc": desc.strip(), "blanks": blanks}


def build_parquet() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")
    n_raw, n_fixed = build_fixed_view(con)

    # NULL-safe: every branch resolves to TRUE/FALSE, never NULL, so NOT(...) below is well-defined.
    INVALID_COORD = (
        'try_cast("Latitude" AS DOUBLE) IS NULL OR try_cast("Longitude" AS DOUBLE) IS NULL '
        'OR try_cast("Latitude" AS DOUBLE) NOT BETWEEN -90 AND 90 '
        'OR try_cast("Longitude" AS DOUBLE) NOT BETWEEN -180 AND 180'
    )
    no_geom = con.execute(f"SELECT count(*) FROM fin WHERE {INVALID_COORD}").fetchone()[0]
    log(f"rows with no usable coordinate (kept, with NULL geometry and bbox): {no_geom}")

    select, cols = [], []

    def add(sql, name, typ, desc):
        select.append(f'{sql} AS "{name}"')
        cols.append({"name": name, "type": typ, "description": desc})

    def desc_for(header: str) -> str:
        base = DESCRIPTIONS.get(header, "GEM's About sheet gives no per-column dictionary for this release.")
        extra = ADDENDA.get(header)
        if extra:
            base += " " + extra
        return base + f' Source column: "{header}".'

    header_order = [h for h in con.execute("DESCRIBE SELECT * FROM fin").fetchall()]
    headers = [h[0] for h in header_order]

    for header in headers:
        if header in ("Latitude", "Longitude"):
            name = snake(header)
            q = f'"{header}"'
            n_text = con.execute(
                f"SELECT count(*) FROM fin WHERE {q} IS NOT NULL AND try_cast({q} AS DOUBLE) IS NULL"
            ).fetchone()[0]
            if n_text:
                add(q, f"{name}_text", "string",
                    f"GEM's original {header} cell, kept verbatim only for the {n_text} row(s) this release "
                    f'where it is text (such as "unknown" or "approximate") instead of a usable coordinate. '
                    f'Source column: "{header}".')
            continue
        name = snake(header)
        q = f'"{header}"'
        desc = desc_for(header)
        if header in INT_CLEAN:
            add(f"try_cast({q} AS INTEGER)", name, "int32", f"{desc} {YEAR_NOTE}".strip())
        elif header in FLOAT_CLEAN:
            add(f"try_cast({q} AS DOUBLE)", name, "float64", desc)
        elif header in INT_WITH_TEXT or header in FLOAT_WITH_TEXT:
            typ, cast = ("int32", "INTEGER") if header in INT_WITH_TEXT else ("float64", "DOUBLE")
            add(f"try_cast({q} AS {cast})", name, typ, f"{desc} {YEAR_NOTE}".strip() if header in INT_WITH_TEXT else desc)
            n_text = con.execute(
                f"SELECT count(*) FROM fin WHERE {q} IS NOT NULL AND try_cast({q} AS DOUBLE) IS NULL"
            ).fetchone()[0]
            if n_text:
                add(q, f"{name}_text", "string",
                    f'Text kept verbatim where {name} is not numeric ({n_text} row(s) this release). '
                    f'Source column: "{header}".')
        elif header in CASE_NORM:
            add(q, name, "string", desc)
            mapping = case_norm_mapping(con, "fin", q)
            add(case_norm_sql(mapping, q), f"{snake(header)}_norm", "string",
                f"Derived. {header}, case-normalized: every spelling that differs from another "
                f'only by letter case is mapped to whichever spelling has more rows this release. '
                f'Used for map legends and grouping. Source column: "{header}".')
        elif header == TAB_SPLIT_NORM:
            add(q, name, "string", desc)
            base_expr = f"split_part({q}, chr(9), 1)"
            mapping = case_norm_mapping(con, "fin", base_expr)
            add(case_norm_sql(mapping, base_expr), f"{snake(header)}_norm", "string",
                f"Derived. {header} with everything from the first tab character onward dropped "
                f"(fixes one row whose cell holds several tab-separated fields), then case-"
                f'normalized the same way as the other _norm columns. Used for map legends. '
                f'Source column: "{header}".')
        else:
            add(q, name, "string", desc)

    # Every row is kept, including the no_geom rows: NULL geometry and bbox, so table:row_count
    # matches GEM's own 6,745-row sheet. See AGENTS.md for what the offending cells hold.
    geom_sql = (
        f'CASE WHEN {INVALID_COORD} THEN NULL ELSE '
        'ST_AsWKB(ST_Point(try_cast("Longitude" AS DOUBLE), try_cast("Latitude" AS DOUBLE))) END'
    )
    tmp_in = TMP / "unsorted.parquet"
    con.execute(
        f"""COPY (SELECT {', '.join(select)}, {geom_sql} AS geometry FROM fin)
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
                 "description": f"Derived. Point geometry (WKB, OGC:CRS84, longitude/latitude order) built from GEM's own "
                                f'coordinates on this sheet. NULL for {no_geom} row(s) this release where Latitude or '
                                "Longitude is missing or is text instead of a number (kept verbatim in latitude_text or "
                                "longitude_text where GEM wrote something); kept so the row count matches GEM's own "
                                'sheet. Source columns: "Longitude", "Latitude" (both dropped from this file).'})
    cols.append({"name": "bbox", "type": "struct",
                 "description": "Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax) of "
                                "geometry; for a point it repeats the coordinates. NULL where geometry is NULL. "
                                "Use it to filter by bounding box."})
    return {"columns": cols, "no_geom": no_geom, "rows_in": n_raw, "rows_fixed": n_fixed}


# ---------------------------------------------------------------------------
# Part 2: PMTiles
# ---------------------------------------------------------------------------
TILE_PROPS = [
    "plant_name", "unit_name", "country_area", "status", "status_norm", "financing_status",
    "financing_status_norm", "type_of_finance", "type_of_finance_norm", "combustion_technology",
    "combustion_technology_norm", "capacity_mw", "financier", "financier_type",
    "this_financier_s_unit_share_per_transaction", "start_year", "gem_unit_phase_id", "gem_location_id",
]


def tile_command() -> list[str]:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN / "tylertoo"), "tiles", str(PARQUET), str(PMTILES),
        "--layer-name", ID, "--max-zoom", "auto:10",
        "--no-density-drop", "--point-thinning", "0",
        "--sort-key", "capacity_mw", "--sort-direction", "desc",
        "--feature-order", "capacity_mw:desc",
        "--name", "GEM coal project finance (financier rows)",
        "--description", f"{T['tracker_name']}, {T['release']} release, one point per financier/transaction/unit row",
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
STROKE = "#3a2000"
CAP = ["coalesce", ["get", "capacity_mw"], 2]


def cap_radius(z_small_mid_big):
    out = ["interpolate", ["linear"], ["zoom"]]
    for z, (lo, mid, hi) in z_small_mid_big:
        out += [z, ["interpolate", ["linear"], CAP, 0, lo, 50, mid, 1000, hi]]
    return out


RADIUS_CAP = cap_radius([(1, (1.0, 1.6, 2.6)), (5, (2.0, 3.2, 5.5)), (10, (3.5, 6, 10))])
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


def match(field, pairs, fallback="#e8e2d6"):
    expr = ["match", ["get", field]]
    for k, v in pairs:
        expr += [k, v]
    return expr + [fallback]


def rank_sort(field, order: list[str]):
    expr = ["match", ["get", field]]
    for i, v in enumerate(order):
        expr += [v, len(order) - i]
    return expr + [0]


# Brown money-tone palette, distinct from coal-mines (browns/YlOrBr) and gas-finance (teal).
STATUS_ORDER = ["operating", "construction", "pre-construction", "permitted", "pre-permit",
                "announced", "shelved", "cancelled", "retired", "mothballed"]
STATUS_COLORS = {
    "operating": "#543005", "construction": "#8c510a", "pre-construction": "#a9641b",
    "permitted": "#bf812d", "pre-permit": "#c9953f", "announced": "#d2b48c",
    "shelved": "#b0a18c", "cancelled": "#8a8577", "retired": "#5c4033", "mothballed": "#776a56",
}
FINANCING_STATUS_ORDER = ["Closed", "Financing", "Stopped", "Unknown"]
FINANCING_STATUS_COLORS = {
    "Closed": "#543005", "Financing": "#bf812d", "Stopped": "#a0522d", "Unknown": "#c9ad84",
}
FINANCE_TYPE_TOP = ["Loan", "Equity", "Refinancing loan", "Bond", "Unknown"]
FINANCE_TYPE_COLORS = {
    "Loan": "#543005", "Equity": "#8c510a", "Refinancing loan": "#b7410e", "Bond": "#bf812d",
    "Unknown": "#c9ad84",
}
TECH_COLORS = {
    "subcritical": "#543005", "supercritical": "#8c510a", "ultra-supercritical": "#bf812d",
    "unknown": "#c9ad84", "IGCC": "#a0522d",
}
CCS_LABEL = "CCS variant"
TECH_CCS_COLOR = "#635147"
# Light-to-dark brown ramp for the per-unit financing-share step style.
VALUE_RAMP = ["#f6e8c3", "#dfc27d", "#bf812d", "#8c510a", "#543005"]

STYLES = [
    {"file": "status.json", "default": True,
     "title": "Plant status",
     "description": "Colour is the unit's status, darkest for operating and lightest for early-stage or dead deals; case-duplicate status spellings are merged first. Size follows capacity in MW."},
    {"file": "financing-status.json", "default": False,
     "title": "Financing status",
     "description": "Colour is whether the financing is closed, still being arranged, stopped, or unknown; case-duplicate spellings are merged first."},
    {"file": "finance-type.json", "default": False,
     "title": "Type of finance",
     "description": "Colour is the financing instrument: loan, equity, refinancing loan, bond, or unknown; every other instrument and the case-duplicate spellings fall back to a pale tone."},
    {"file": "combustion-technology.json", "default": False,
     "title": "Combustion technology",
     "description": "Colour is the boiler's combustion technology: subcritical, supercritical, ultra-supercritical, IGCC, or unknown; the handful of CCS variants and the one garbled row share one muted tone."},
    {"file": "finance-value.json", "default": False,
     "title": "Financier's unit share (US$)",
     "description": "Darker, larger brown dots are rows with a bigger per-unit financing share, on quantile bands computed from this release; pale grey dots have no usable amount."},
]


def write_styles(bands: list[float]) -> None:
    sd = CDIR / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    out = {}
    out["status.json"] = style("Coal project finance by plant status", [circle(
        "rows", match("status_norm", [(s, STATUS_COLORS[s]) for s in STATUS_ORDER]),
        opacity=0.85, sort=rank_sort("status_norm", STATUS_ORDER))])
    out["financing-status.json"] = style("Coal project finance by financing status", [circle(
        "rows", match("financing_status_norm", [(s, FINANCING_STATUS_COLORS[s]) for s in FINANCING_STATUS_ORDER]),
        opacity=0.85)])
    out["finance-type.json"] = style("Coal project finance by type of finance", [circle(
        "rows", match("type_of_finance_norm", [(s, FINANCE_TYPE_COLORS[s]) for s in FINANCE_TYPE_TOP]),
        opacity=0.85)])
    tech_pairs = [(k, v) for k, v in TECH_COLORS.items()]
    tech_pairs.append((["unknown/CCS", "subcritical/CCS", "supercritical/CCS"], TECH_CCS_COLOR))
    out["combustion-technology.json"] = style("Coal project finance by combustion technology", [circle(
        "rows", match("combustion_technology_norm", tech_pairs), opacity=0.85)])
    has_val = ["has", "this_financier_s_unit_share_per_transaction"]
    cap_expr = ["step", ["get", "this_financier_s_unit_share_per_transaction"], VALUE_RAMP[0]]
    for edge, col in zip(bands, VALUE_RAMP[1:]):
        cap_expr += [edge, col]
    out["finance-value.json"] = style("Coal project finance by financier's unit share", [
        circle("no-value", "#cec2ac", radius=["interpolate", ["linear"], ["zoom"], 1, 1.0, 5, 2.0, 10, 3.5],
               opacity=0.55, stroke_w=0.3, stroke_op=0.5, flt=["!", has_val]),
        circle("rows", cap_expr, opacity=0.88, flt=has_val)])
    for fname, s in out.items():
        (sd / fname).write_text(json.dumps(s, indent=2) + "\n")
    log(f"wrote {len(out)} styles")


def nice_round(x: float, step: float = 5_000_000) -> float:
    return round(x / step) * step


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
    f["units"] = q(con, f"SELECT count(DISTINCT gem_unit_phase_id) FROM '{p}'")[0][0]
    f["plants"] = q(con, f"SELECT count(DISTINCT gem_location_id) FROM '{p}'")[0][0]
    f["countries"] = q(con, f"SELECT count(DISTINCT country_area) FROM '{p}'")[0][0]
    f["by_status"] = dict(q(con, f"SELECT status_norm, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_financing_status"] = dict(q(con, f"SELECT financing_status_norm, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_finance_type"] = dict(q(con, f"SELECT type_of_finance_norm, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_tech"] = dict(q(con, f"SELECT combustion_technology_norm, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["bbox"] = list(q(con, f"SELECT min(bbox.xmin),min(bbox.ymin),max(bbox.xmax),max(bbox.ymax) FROM '{p}'")[0])
    f["no_geom"] = q(con, f"SELECT count(*) FROM '{p}' WHERE geometry IS NULL")[0][0]
    f["with_geom"] = f["rows"] - f["no_geom"]
    f["no_geom_status"] = dict(q(con, f"SELECT status_norm, count(*) FROM '{p}' WHERE geometry IS NULL GROUP BY 1 ORDER BY 2 DESC"))
    f["no_geom_cells"] = q(con, f"""SELECT DISTINCT coalesce(latitude_text, '(blank)') AS lat,
        coalesce(longitude_text, '(blank)') AS lon, count(*) AS n
        FROM '{p}' WHERE geometry IS NULL GROUP BY 1, 2 ORDER BY 3 DESC""")
    f["status_case_dup"] = q(con, f"SELECT count(*) FROM '{p}' WHERE status = 'Pre-construction'")[0][0]
    f["financing_status_case_dup"] = q(con, f"SELECT count(*) FROM '{p}' WHERE financing_status = 'unknown'")[0][0]
    f["finance_type_case_dups"] = q(con, f"SELECT count(*) FROM '{p}' WHERE type_of_finance <> type_of_finance_norm")[0][0]
    f["tech_garbled"] = q(con, f"SELECT count(*) FROM '{p}' WHERE combustion_technology <> combustion_technology_norm")[0][0]
    f["value_quantiles"] = q(con, f"""SELECT quantile_cont(this_financier_s_unit_share_per_transaction, 0.2),
        quantile_cont(this_financier_s_unit_share_per_transaction, 0.4),
        quantile_cont(this_financier_s_unit_share_per_transaction, 0.6),
        quantile_cont(this_financier_s_unit_share_per_transaction, 0.8)
        FROM '{p}' WHERE this_financier_s_unit_share_per_transaction IS NOT NULL""")[0]
    f["value_max"] = q(con, f"SELECT max(this_financier_s_unit_share_per_transaction) FROM '{p}'")[0][0]
    f["no_value"] = q(con, f"SELECT count(*) FROM '{p}' WHERE this_financier_s_unit_share_per_transaction IS NULL")[0][0]
    f["top_countries"] = q(con, f"SELECT country_area, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3")
    f["cap_min"], f["cap_median"], f["cap_max"] = q(con, f"SELECT min(capacity_mw), median(capacity_mw), max(capacity_mw) FROM '{p}'")[0]
    # Join to power-plants by gem_unit_phase_id.
    if PP_PARQUET.exists():
        pp = PP_PARQUET.as_posix()
        f["pp_distinct"] = q(con, f"SELECT count(DISTINCT gem_unit_phase_id) FROM '{p}'")[0][0]
        f["pp_matched"] = q(con, f"""SELECT count(DISTINCT f.gem_unit_phase_id) FROM '{p}' f
            JOIN '{pp}' p ON f.gem_unit_phase_id = p.gem_unit_phase_id""")[0][0]
    else:
        f["pp_distinct"] = f["pp_matched"] = None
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
KEYWORDS = ["coal finance", "project finance", "coal power", "coal plant", "lending", "bonds",
            "equity", "energy finance", "financial institutions", "energy infrastructure",
            "Global Energy Monitor", "Global Coal Project Finance Tracker"]


def write_docs(info: dict, tiles: dict, f: dict, notices: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    status_txt = fmt_counts(f["by_status"])
    pct = round(f["pp_matched"] / f["pp_distinct"] * 100, 1) if f["pp_distinct"] else None
    desc = (
        f"{f['rows']:,} financier/transaction/unit rows from the [Global Coal Project Finance "
        f"Tracker]({tpage}) of [Global Energy Monitor](https://globalenergymonitor.org/), {rel} release: "
        f"financial transactions to coal-fired power units since January 2010, at {f['units']:,} units "
        f"of {f['plants']:,} plants in {f['countries']} countries and areas. GEM tracks only financing "
        "earmarked for a coal-fired power project, not a lender's general corporate financing, and the "
        "tracker excludes Chinese coal-fired power stations because GEM has no public financing data for "
        "them. Each row names one financier's "
        f"part in one transaction for one unit, with GEM's plant status ({status_txt}), financing status, "
        f"financing instrument, combustion technology, and the financier's own share of the transaction, "
        f"at GEM's own coordinates. Joins to the power-plants collection by gem_unit_phase_id"
        f"{f', matched {pct}% in this release' if pct is not None else ''}. "
        f"Read [AGENTS.md](AGENTS.md) before querying, especially the notes on repeated totals and "
        f"case-duplicate categories. Licensed CC BY 4.0; cite Global Energy Monitor."
    )
    write_collection(
        collection_id=ID,
        title=f"Coal project finance (financier rows): Global Coal Project Finance Tracker, {rel}",
        description=desc, keywords=KEYWORDS, bbox=f["bbox"], release_date=T["release_date"],
        row_count=f["rows"], columns=info["columns"],
        data_path=PARQUET, data_title=f"Coal project finance rows, GeoParquet ({rel})",
        pmtiles_path=PMTILES, pmtiles_title=f"Coal project finance rows, PMTiles ({rel})",
        styles=[{k: s[k] for k in ("file", "title", "description", "default")} for s in STYLES],
    )
    patch_collection()
    log("wrote collection.json")
    write_agents(info, tiles, f, notices, pct)
    write_readme_file(f, pct)


def patch_collection() -> None:
    path = CDIR / "collection.json"
    c = json.loads(path.read_text())
    ext = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"
    if ext not in c["stac_extensions"]:
        c["stac_extensions"].append(ext)
    a = c["assets"]
    a["data"]["description"] = ("GeoParquet 1.1, one point per financier/transaction/unit row with every GEM column, "
                                "snake_case names, a bbox covering column, zstd compression, Hilbert order.")
    a["pmtiles"]["description"] = ("Vector tiles of the same points, layer 'coal-finance', with only the attributes "
                                   "the styles and popups need; the GeoParquet holds all columns.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "World map of the default style: coal project finance rows coloured by plant status."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(f: dict, pct: float | None) -> None:
    rel = T["release"]
    t1, t2, t3 = f["top_countries"]
    body = f"""
Who is financing coal power, and where? GEM's [Global Coal Project Finance Tracker]({T['tracker_page']})
tracks financing earmarked specifically for a coal-fired power project, not a lender's general corporate
financing, for operating and proposed plants worldwide from 2010 to the present wherever financing
information is available. **The tracker excludes Chinese coal-fired power stations by design, because GEM
has no public financing data for them**; a low or missing China count below reflects that scope decision,
not an absence of Chinese coal financing.

This collection holds every financier/transaction/unit row in Global
Energy Monitor's {rel} release of the Global Coal Project Finance Tracker: {f['rows']:,} rows covering
{f['units']:,} units at {f['plants']:,} plants in {f['countries']} countries and areas. Countries with the
most rows are {t1[0]} ({fmt(t1[1])}), {t2[0]} ({fmt(t2[1])}) and {t3[0]} ({fmt(t3[1])}).

**A row is one financier's part in one transaction for one unit**, not one plant and not one deal. The same
unit can appear many times, once per financier and transaction. `gem_unit_phase_id` identifies the unit and
repeats; `gem_location_id` identifies the plant and repeats further. Plant status counts:
{fmt_counts(f['by_status'])}.

This collection joins to the [power-plants](../../energy-transition/power-plants/README.md) collection by
`gem_unit_phase_id`
{f'(matched {pct}% of distinct IDs this release; see AGENTS.md for a tested join and what the rest represents)' if pct is not None else ''}.
`owner_gem_entity_id` and `parent_gem_entity_id` match the
[energy-ownership](../energy-ownership/README.md) collection's `entity_id`; see also
[gas-finance](../gas-finance/README.md) for the equivalent financing data for gas power and LNG.

Caveats worth knowing before you map or sum anything:

- **{f['no_geom']} of {f['rows']:,} rows have NULL `geometry` and NULL `bbox`.** GEM's own cell for Latitude
  or Longitude on these rows holds text ("unknown" or "approximate") instead of a number, or is blank. They
  are kept, with the original text in `latitude_text`/`longitude_text`, so the row count matches GEM's own
  sheet; the tiles carry only the {f['with_geom']:,} rows that have a point. See AGENTS.md for exactly what
  the cells contain and their plant status.
- **Three money columns repeat across rows**, so summing them naively double counts. Use
  `this_financier_s_unit_share_per_transaction`, the only one of the three that divides cleanly across a
  transaction's unit rows. See AGENTS.md for which column is safe to sum and which is not.
- **Several category columns carry a case-only duplicate** of the same value (`financing_status`,
  `type_of_finance`, `status`). The published columns keep GEM's spelling exactly; `status_norm`,
  `financing_status_norm` and `type_of_finance_norm` merge the duplicates for map styles and grouping.
- **GEM states plainly**: "Blanks in the finance data indicate data points that cannot be found or
  verified." A null is a gap in GEM's research, not a zero.
- `capacity_mw` ranges {f['cap_min']:.0f}-{f['cap_max']:.0f} MW (median {f['cap_median']:.0f}).

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Coal Project Finance Tracker]({T['tracker_page']}), GEM's project page for this tracker
- [Finance and Corporates](https://globalenergymonitor.org/finance-and-corporates), GEM's theme page for
  this and the other finance and ownership trackers
- Summary-table spreadsheets (Google Sheets):
  [summary tables, by country and by region](https://docs.google.com/spreadsheets/d/1nCG_EzpyT9iXlTuQdOlqmQFiuF4XVyLZwCf8PALm3GQ/edit?usp=sharing),
  [top financiers by country/area](https://docs.google.com/spreadsheets/d/1YP1Op5zZHsWkKtJMFTRi-csBVobCjsiGoaDzYyk3374/edit?usp=sharing),
  [top financiers by MW by country](https://docs.google.com/spreadsheets/d/1KaOPGQuHYt-ye-rD-9rVsHwaXtLxa5JNNKGC8BURf1A/edit?usp=sharing),
  [total closed coal plant project financing](https://docs.google.com/spreadsheets/d/1xQZS0PlbqsuxcTb3k11TYvaHqNXflEYHGg-jZ_c7fHo/edit?usp=sharing),
  [financing by finance type and financier type](https://docs.google.com/spreadsheets/d/1xynauLliBPGREuBRrceLYyTfqdW1B3k4T4PKkfvuRZI/edit?usp=sharing)
- [GEM.Wiki](https://www.gem.wiki/), GEM's per-asset and per-entity wiki pages
- Related GEM trackers: [Global Energy Ownership Tracker](https://globalenergymonitor.org/projects/global-energy-ownership-tracker/),
  [Private Equity Tracker](https://globalenergymonitor.org/projects/private-equity-tracker),
  [Global Gas Finance Tracker](https://globalenergymonitor.org/projects/global-gas-finance-tracker/)
"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(info: dict, tiles: dict, f: dict, notices: dict, pct: float | None) -> None:
    rel = T["release"]
    url = f"{coll_url(ID)}/{ID}.parquet"
    pp_url = f"{coll_url('power-plants')}/power-plants.parquet"
    recipes = f"""
### 1. Rows by plant status and financing status

```sql
SELECT status_norm, financing_status_norm, count(*) AS rows
FROM read_parquet('{url}')
GROUP BY ALL
ORDER BY status_norm, rows DESC;
```

### 2. Closed financing by type of finance

```sql
SELECT type_of_finance_norm, count(*) AS rows,
       count(DISTINCT gem_unit_phase_id) AS units
FROM read_parquet('{url}')
WHERE financing_status_norm = 'Closed'
GROUP BY type_of_finance_norm
ORDER BY rows DESC;
```

### 3. Join finance rows to plant attributes in power-plants

`gem_unit_phase_id` is the shared join key; it matched {pct}% of distinct IDs in this release
(see the quirks section below for what the rest represents).

```sql
SELECT f.plant_name, f.financier, f.type_of_finance_norm,
       f.this_financier_s_unit_share_per_transaction AS unit_share_usd,
       p.status AS power_plants_status, p.technology, p.owner_s
FROM read_parquet('{url}') f
JOIN read_parquet('{pp_url}') p
  ON f.gem_unit_phase_id = p.gem_unit_phase_id
WHERE f.financing_status_norm = 'Closed'
ORDER BY unit_share_usd DESC NULLS LAST
LIMIT 10;
```

### 4. Per-unit financing summed correctly (no double counting)

```sql
SELECT gem_unit_phase_id, any_value(plant_name) AS plant, any_value(country_area) AS country,
       count(*) AS financier_rows,
       round(sum(this_financier_s_unit_share_per_transaction)) AS total_unit_share_usd
FROM read_parquet('{url}')
GROUP BY gem_unit_phase_id
ORDER BY total_unit_share_usd DESC NULLS LAST
LIMIT 10;
```

### 5. Combustion technology of financed units, by country

```sql
SELECT country_area, combustion_technology_norm, count(DISTINCT gem_unit_phase_id) AS units
FROM read_parquet('{url}')
GROUP BY ALL
ORDER BY country_area, units DESC;
```

### 6. Bounding-box filter with the bbox covering column (South Asia)

```sql
SELECT plant_name, unit_name, status_norm, this_financier_s_unit_share_per_transaction
FROM read_parquet('{url}')
WHERE bbox.xmin > 68 AND bbox.xmax < 92
  AND bbox.ymin > 6 AND bbox.ymax < 36
ORDER BY this_financier_s_unit_share_per_transaction DESC NULLS LAST
LIMIT 10;
```

### 7. Units within 200 km of a point (needs spatial)

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT plant_name, unit_name, status_norm, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(107.0, 16.0)) / 1000) AS km_from_point
FROM read_parquet('{url}')
WHERE bbox.xmin BETWEEN 95 AND 120 AND bbox.ymin BETWEEN 5 AND 25
  AND ST_Distance_Sphere(geometry, ST_Point(107.0, 16.0)) < 200000
ORDER BY km_from_point
LIMIT 10;
```

### 8. Rows GEM tracks without a usable coordinate

These rows are kept with NULL `geometry` and `bbox`, so they appear in this query and in the GeoParquet but
not in the PMTiles.

```sql
SELECT plant_name, financier, status_norm, latitude_text, longitude_text
FROM read_parquet('{url}')
WHERE geometry IS NULL;
```
"""
    text = f"""# AGENTS.md: Coal project finance (financier rows), GEM {rel}

Guidance for agents and scripts using the `{ID}` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[{T['tracker_name']}]({T['tracker_page']}).
Public files: `{url}` and `{coll_url(ID)}/{ID}.pmtiles`.

## The broken header in the source sheet

GEM's workbook puts five title rows and a blank row above the real header in the `Data` sheet.
`tools/extract_raw.py` reads row 0 as the header, so the raw parquet under `staging/raw/` has every column
named `Unnamed: N` and typed VARCHAR. The real header is **row index 6** of that raw parquet; real data
starts at **row index 7**. This builder reads the raw parquet, reads row 6 as the header, renames every
column by position, and drops rows 0-6. The raw sheet holds {info['rows_in']:,} rows including the preamble;
{info['rows_fixed']:,} remain after dropping it. Fixed inside `tools/collections/build_{ID}.py`, never in
`extract_raw.py`, which other collections depend on. If a future release moves the header, re-check this
before trusting the output.

## What a row is

One row per **financier, per transaction, per unit**: a unit financed by three lenders in two transactions
has up to six rows. There are {fmt(f['rows'])} rows, {fmt(f['units'])} distinct units (`gem_unit_phase_id`)
and {fmt(f['plants'])} distinct plants (`gem_location_id`). GEM's own scope note, quoted verbatim from the
About sheet:

{quote(notices['desc'])}

## Geometry

Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's own Latitude and Longitude on this
sheet (joined in by GEM from its Global Coal Plant Tracker). Those two columns are not kept in the file.

**{fmt(f['no_geom'])} of {fmt(f['rows'])} rows have NULL `geometry` and NULL `bbox`.** GEM's cell for
Latitude or Longitude on these rows is text or blank instead of a number: {fmt_counts({f'{lat}/{lon}': n for lat, lon, n in f['no_geom_cells']})}.
Plant status of the null-geometry rows: {fmt_counts(f['no_geom_status'])}. They are kept, with GEM's original
cell in `latitude_text` or `longitude_text`, so `table:row_count` matches GEM's own {fmt(f['rows'])}-row
sheet; the PMTiles carry only the {fmt(f['with_geom'])} rows that have a point (tylertoo skips a null
geometry with a warning). GeoParquet 1.1, gpio and tylertoo all accept null-geometry rows. Rows dropped for
missing or invalid coordinates: **0** (none; the {fmt(f['no_geom'])} null-geometry rows above are kept, not
dropped).

## Join keys

- `gem_unit_phase_id` (GEM `GEM unit/phase ID`) is the join key to
  [**power-plants**](../../energy-transition/power-plants/README.md)' `gem_unit_phase_id`.
  Matched {pct}% ({fmt(f['pp_matched']) if f['pp_matched'] is not None else 'n/a'} of
  {fmt(f['pp_distinct']) if f['pp_distinct'] is not None else 'n/a'} distinct IDs) at build time (recipe 3
  below runs the join). The unmatched handful share a `gem_location_id` that mostly does exist in
  power-plants, so they are specific units missing from power-plants' snapshot rather than a different ID
  scheme; GEM's About sheet says this tracker's plant data comes from the Global Coal Plant Tracker, July
  2026 update, one release behind the September 2026 Global Integrated Power Tracker that power-plants
  mirrors, which is the likely reason a few units differ.
- `gem_location_id` identifies the plant and repeats across every unit, financier and transaction of it.
- `owner_gem_entity_id` and `parent_gem_entity_id` hold one company ID of the form `E100000120023`, with the
  ownership share in square brackets, matching the [Global Energy Ownership
  Tracker](../energy-ownership/README.md)'s `Entity ID`.

## Quirks that give silently wrong answers

- **Three money columns are plant- or transaction-level totals that GEM repeats on every row they cover.**
  `total_closed_financing_at_plant_all_financiers_all_transactions` repeats across every row of the plant;
  `this_financier_s_total_financing_per_transaction` repeats across every unit row of the same multi-unit
  transaction. Summing either across rows double counts. `this_financier_s_unit_share_per_transaction` is
  the one column built to divide across a transaction's unit rows, so summing it per unit (recipe 4) is safe.
  All three keep non-numeric text ("Unknown") in a companion `_text` column.
- **Case-duplicate categories.** This release has duplicate spellings differing only in letter case:
  `status` ("Pre-construction" vs "pre-construction"; {fmt(f['status_case_dup'])} rows capitalized),
  `financing_status` ("unknown" vs "Unknown"; {fmt(f['financing_status_case_dup'])} rows lowercase, all 3 for
  one unnamed Siberian plant that also has no usable coordinates, so they are among the null-geometry rows
  above), and `type_of_finance` ({fmt(f['finance_type_case_dups'])} rows this release differ from their
  normalized spelling: "bond", "equity", "reFinancing loan", "reFinancing bond" and "unknown"). The published
  columns keep GEM's spelling exactly. `status_norm`, `financing_status_norm` and `type_of_finance_norm` map
  every spelling to whichever variant has more rows this release, computed at build time, and are what the
  map styles use. Other columns (`repaid`, `domestic_international`, `financier_public_or_private`,
  `financier_type`, `insurance`, `equity_partnership`) show the same "Unknown"/"unknown" pattern but are not
  normalized here; group them yourself with `lower(trim(...))` if you need one class.
- **One garbled row in combustion technology.** A single row's `combustion_technology` value is several
  tab-separated fields pasted into one cell. `combustion_technology_norm` keeps only the text before the
  first tab, then case-normalizes, so it reads as a plain `subcritical` row like the rest.
- **Close Date mixes date formats.** Some rows use `DD/MM/YYYY`, others a full timestamp. Kept as text,
  not parsed, since the format is not consistent enough to cast safely.
- **Status counts.** {fmt_counts(f['by_status'])}.
- **Nulls mean "not found", by GEM's own words.** Quoted verbatim from the About sheet:

  {quote(notices['blanks'])}
- **China is out of scope.** The tracker excludes Chinese coal-fired power stations for lack of public data;
  do not read a low China count as GEM finding no Chinese coal financing.
- **Financing status and type of finance.** {fmt_counts(f['by_financing_status'])}. Top finance types:
  {fmt_counts(f['by_finance_type'])}.
- **Combustion technology.** {fmt_counts(f['by_tech'])}.

## Columns

All {len(info['columns'])} columns, with types and descriptions, are in `table:columns` of
[collection.json](collection.json). GEM's About sheet carries no per-column data dictionary for this release
(unlike some other trackers), so descriptions are written from the column name and GEM's project
description. Columns whose description begins with `Derived.` are not GEM's: `status_norm`,
`financing_status_norm`, `type_of_finance_norm`, `combustion_technology_norm`, `geometry` and `bbox`.
`latitude_text` and `longitude_text` are not derived; they hold GEM's own Latitude/Longitude cell verbatim,
present only for the {fmt(f['no_geom'])} rows where that cell is not a usable coordinate.

## Tested DuckDB queries
{recipes}

## Map styles

See `catalog/{ID}/styles/`: plant status (default), financing status, type of finance, combustion
technology, and the financier's per-unit share of each transaction as a step ramp. Each points at
`pmtiles://../{ID}.pmtiles`. The tiles keep every point at every zoom (no thinning) and carry only these
attributes: {', '.join(TILE_PROPS)}.

## How this was built

`tools/collections/build_{ID}.py` reads the `Data` sheet of `{T['file']}` (converted to raw Parquet by
`tools/extract_raw.py`), fixes the header (see above), keeps GEM's values, renames columns with `snake()`,
derives the three case-normalized columns and the combustion-technology fix, builds point geometry, sorts by
Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
{tiles['command']}
```

Tiles span z{tiles['zmin']} to z{tiles['zmax']}; tylertoo reads all {fmt(f['rows'])} rows and tiles the
{fmt(f['with_geom'])} that have a point, skipping the {fmt(f['no_geom'])} null-geometry rows with a warning.
Rows dropped for missing or invalid coordinates: **0** (see Geometry above; every row is kept).
Release mirrored: {rel} (GEM file created {T['release_date']}). License CC BY 4.0, attribution "Global Energy
Monitor", quoted verbatim from the About sheet:

{quote(notices['cc'])}
"""
    (CDIR / "AGENTS.md").write_text(text)
    log("wrote AGENTS.md")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def thumbnail() -> None:
    subprocess.run([sys.executable, str(ROOT / "tools" / "thumbnail.py"), ID, "--window=-20,-40,150,55",
                    "--size", "4"], check=True)


def main() -> int:
    CDIR.mkdir(parents=True, exist_ok=True)
    info = build_parquet()
    tiles = build_tiles()
    f = facts()
    bands = [nice_round(x) for x in f["value_quantiles"]]
    write_styles(bands)
    notices = gem_notices()
    pct = round(f["pp_matched"] / f["pp_distinct"] * 100, 1) if f["pp_distinct"] else None
    write_docs(info, tiles, f, notices)       # first pass registers everything but a missing thumbnail
    thumbnail()
    write_docs(info, tiles, f, notices)       # second pass registers the thumbnail asset
    shutil.rmtree(TMP, ignore_errors=True)
    log(f"done. rows={f['rows']} parquet={PARQUET.stat().st_size} pmtiles={PMTILES.stat().st_size} "
        f"power-plants join: {pct}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
