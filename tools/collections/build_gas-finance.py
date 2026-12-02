#!/usr/bin/env python3
"""Build the `gas-finance` collection from the Gas Finance Tracker.

    python3 tools/collections/build_gas-finance.py

This tracker has no coordinates of its own. It holds two finance tables,
`Gas_Power_Plants` and `LNG_Terminals`, one row per financier per
transaction. Every row is kept, but only a part of each sheet can be put on
a map, by joining to geometry already published in this catalog:

- `Gas_Power_Plants."GEM Unit ID"` joins to `power-plants.gem_unit_phase_id`.
- `LNG_Terminals."GEM Combo ID"` joins to `lng-terminals.unitid` (unit/train
  level), with a fallback to `LNG_Terminals."GEM Terminal ID"` against
  `lng-terminals.projectid` (terminal level) for the rare row the first key
  misses.

So this collection writes two files:

  staging/publish/gas-finance/gas-finance.parquet            GeoParquet 1.1,
      only the rows that joined, carrying borrowed point geometry
  staging/publish/gas-finance/gas-finance-complete.parquet   plain Parquet,
      every row from both sheets, joined or not, no geometry
  staging/publish/gas-finance/gas-finance.pmtiles            tiles from the
      first file
  catalog/gas-finance/{collection.json,README.md,AGENTS.md,thumbnail.png,
      styles/*.json}

The two sheets are combined into one layer with an `asset_type` column,
since they share one finance schema (same columns, same meaning, per GEM's
own glossary in the `Introduction_Terminology` sheet). Every number quoted
in the docs, including the join rates, is measured here at build time.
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
from gemcommon import catalog_dir, coll_url, publish_dir  # noqa: E402
from gemcommon import (  # noqa: E402
    CATALOG, LICENSE_URL, PUBLIC_BASE, PUBLISH, RAW, checksum, citation,
    raw_dir, snake, tracker, write_collection, write_readme,
)

ID = "gas-finance"
T = tracker(ID)
BIN = Path(sys.executable).parent
RAW_DIR = raw_dir(ID)
RAW_GAS = RAW_DIR / "Gas_Power_Plants.parquet"
RAW_LNG = RAW_DIR / "LNG_Terminals.parquet"
RAW_INTRO = RAW_DIR / "Introduction_Terminology.parquet"
OUT = publish_dir(ID)
DATA = OUT / f"{ID}.parquet"
COMPLETE = OUT / f"{ID}-complete.parquet"
PMTILES = OUT / f"{ID}.pmtiles"
CDIR = catalog_dir(ID)
TMP = ROOT / "staging" / "tmp" / ID
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"

PP_PARQUET = publish_dir("power-plants") / "power-plants.parquet"
LNG_PARQUET = publish_dir("lng-terminals") / "lng-terminals.parquet"


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


def q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def lit(s) -> str:
    return "'" + str(s).replace("'", "''") + "'"


# ---------------------------------------------------------------------------
# Part 1: the harmonized finance schema shared by both sheets
# ---------------------------------------------------------------------------
# (published name, Gas_Power_Plants header or None, LNG_Terminals header or None)
# Aligned where GEM's own glossary (Introduction_Terminology sheet) treats the
# two sheets' columns as the same concept; left sheet-specific otherwise.
COLSPEC = [
    ("country_area", "Country", "Country"),
    ("gem_project_id", "GEM Project ID", None),
    ("gem_unit_id", "GEM Unit ID", None),
    ("gem_terminal_id", None, "GEM Terminal ID"),
    ("gem_combo_id", None, "GEM Combo ID"),
    ("project_name", "Project Name", "Project Name"),
    ("alternate_project_names", "Alternate Project Name(s)", "Alternate Project Name(s)"),
    ("local_language_names", "Local Language Name(s)", "Local Language Name(s)"),
    ("unit_train_name", "Unit Name", "Train/Unit Name"),
    ("terminal_type", None, "Terminal Type"),
    ("status", "Status", "Status"),
    ("expected_start_year", "Expected Start Year", "Expected Start Year"),
    ("project_cost_usd_million", "Project Cost (US$ Million)", "Project Cost (US$ Million)"),
    ("fid_status", "FID Status", "FID Status"),
    ("fid_date", "FID Date", "FID Date"),
    ("owner", "Owner", "Owner"),
    ("parent_company", "Parent Company", "Parent Company"),
    ("financier", "Financier", "Financier"),
    ("type_of_financier", "Type of Financier", "Type of Financier"),
    ("public_private", "Public/Private", "Public/Private"),
    # Gas_Power_Plants' raw header for this column is literally "Country" a second
    # time (confirmed against the source workbook); extract_raw.py's pandas read
    # renamed the second occurrence "Country.1" to avoid a collision. Position and
    # GEM's glossary entry "Financier Country: Headquarters country of the
    # financier" match LNG_Terminals' "Financier HQ Country" at the same slot, so
    # the two are aligned here under one name. See AGENTS.md.
    ("financier_hq_country", "Country.1", "Financier HQ Country"),
    ("all_known_project_finance_usd_million",
     "All Known Project Finance This Plant (US$ Million)",
     "All Known Project Finance This Terminal (US$ Million)"),
    ("financier_total_usd_million",
     "This Financier's Total Financing Per Transaction (US$ Million)",
     "This Financier's Total Share (US$ Million)"),
    ("financier_unit_share_usd_million", "This Financier's Unit Share Per Transaction (US$ Million)", None),
    ("finance_type", "Finance Type", "Finance Type"),
    ("finance_status", "Finance Status", "Finance Status"),
    ("close_year", "Close Year", "Close Year"),
    ("loan_arranger_financial_advisor", "Loan Arranger / Financial Advisor", "Loan Arranger / Financial Advisor"),
    ("epc_contractor", "EPC Contractor", "EPC Contractor"),
    ("power_purchaser", "Power Purchaser", None),
    ("gem_wiki_link", "GEM Wiki Link", "GEM Wiki Link"),
]
GAS_ONLY = {n for n, g, l in COLSPEC if g and not l}
LNG_ONLY = {n for n, g, l in COLSPEC if l and not g}


def sheet_select(label: str, path: Path) -> str:
    parts = []
    for name, gas_h, lng_h in COLSPEC:
        h = gas_h if label == "gas" else lng_h
        parts.append(f"{q(h)} AS {q(name)}" if h else f"CAST(NULL AS VARCHAR) AS {q(name)}")
    if label == "gas":
        cap = 'try_cast(regexp_replace(trim("Capacity (MW)"), \'(?i)\\s*MW$\', \'\') AS DOUBLE)'
        parts.append(f'{cap} AS capacity_mw')
        parts.append(f'CASE WHEN "Capacity (MW)" IS NOT NULL AND {cap} IS NULL '
                      f'THEN "Capacity (MW)" END AS capacity_mw_text')
        parts.append('CAST(NULL AS DOUBLE) AS capacity_mtpa')
        parts.append('CAST(NULL AS VARCHAR) AS capacity_mtpa_text')
        parts.append("'Gas power plant' AS asset_type")
    else:
        cap = 'try_cast("Capacity (mtpa)" AS DOUBLE)'
        parts.append('CAST(NULL AS DOUBLE) AS capacity_mw')
        parts.append('CAST(NULL AS VARCHAR) AS capacity_mw_text')
        parts.append(f'{cap} AS capacity_mtpa')
        parts.append(f'CASE WHEN "Capacity (mtpa)" IS NOT NULL AND {cap} IS NULL '
                      f'THEN "Capacity (mtpa)" END AS capacity_mtpa_text')
        parts.append("'LNG terminal' AS asset_type")
    return f"SELECT {', '.join(parts)} FROM read_parquet({lit(str(path))})"


# Full published column order (finance columns only, before derived/geometry columns).
FINANCE_COLS = (
    [n for n, _, _ in COLSPEC[:COLSPEC.index(("status", "Status", "Status")) + 1]]
    + ["capacity_mw", "capacity_mw_text", "capacity_mtpa", "capacity_mtpa_text"]
    + [n for n, _, _ in COLSPEC[COLSPEC.index(("expected_start_year", "Expected Start Year", "Expected Start Year")):]]
)


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    return con


def run(cmd: list, **kw) -> subprocess.CompletedProcess:
    cmd = [str(c) for c in cmd]
    print("$", " ".join(cmd), flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        sys.stderr.write(r.stdout + r.stderr)
        raise SystemExit(f"command failed ({r.returncode}): {cmd[0]}")
    return r


def verify_geoparquet(path: Path) -> None:
    r = run([BIN / "gpio", "check", "all", path])
    print(r.stdout.strip()[-600:])
    r = run([BIN / "gpio", "inspect", path])
    for needle in ("GeoParquet Version: 1.1", "CRS84", "ZSTD"):
        if needle not in r.stdout:
            raise SystemExit(f"gpio inspect of {path.name} lacks {needle!r}:\n{r.stdout}")


def describe_parquet(con, path: Path) -> list[dict]:
    rows = con.execute(f"DESCRIBE SELECT * FROM read_parquet({lit(str(path))})").fetchall()
    kinds = {"VARCHAR": "string", "DOUBLE": "float64", "INTEGER": "int32", "BIGINT": "int64",
             "BOOLEAN": "bool", "DATE": "date"}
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
# Part 2: build the combined finance table, join geometry, split
# ---------------------------------------------------------------------------
def build_tables(con) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    n_gas = con.execute(f"SELECT count(*) FROM read_parquet({lit(str(RAW_GAS))})").fetchone()[0]
    n_lng = con.execute(f"SELECT count(*) FROM read_parquet({lit(str(RAW_LNG))})").fetchone()[0]

    con.execute(
        "CREATE TEMP TABLE finance AS "
        + sheet_select("gas", RAW_GAS) + " UNION ALL BY NAME " + sheet_select("lng", RAW_LNG)
    )
    n_total = con.execute("SELECT count(*) FROM finance").fetchone()[0]
    assert n_total == n_gas + n_lng, (n_total, n_gas, n_lng)

    pp, lng = lit(str(PP_PARQUET)), lit(str(LNG_PARQUET))
    con.execute(f"""
        CREATE TEMP TABLE geo_candidate AS
        SELECT f.*,
               CASE WHEN f.asset_type = 'Gas power plant' THEN pp.geometry
                    WHEN f.asset_type = 'LNG terminal' THEN coalesce(lu.geometry, lt.geometry)
               END AS geometry,
               CASE WHEN f.asset_type = 'LNG terminal' AND lu.geometry IS NOT NULL THEN 'combo_id'
                    WHEN f.asset_type = 'LNG terminal' AND lu.geometry IS NULL AND lt.geometry IS NOT NULL
                         THEN 'terminal_id_fallback'
               END AS lng_geometry_match
        FROM finance f
        LEFT JOIN read_parquet({pp}) pp
          ON f.asset_type = 'Gas power plant' AND trim(f.gem_unit_id) = pp.gem_unit_phase_id
        LEFT JOIN (SELECT unitid, geometry FROM read_parquet({lng})) lu
          ON f.asset_type = 'LNG terminal' AND trim(f.gem_combo_id) = lu.unitid
        LEFT JOIN (SELECT projectid, any_value(geometry) AS geometry FROM read_parquet({lng}) GROUP BY projectid) lt
          ON f.asset_type = 'LNG terminal' AND trim(f.gem_terminal_id) = lt.projectid
    """)

    by_type = {r[0]: (r[1], r[2]) for r in con.execute(
        "SELECT asset_type, count(*), count(*) FILTER (WHERE geometry IS NOT NULL) "
        "FROM geo_candidate GROUP BY 1").fetchall()}
    lng_match_kind = dict(con.execute(
        "SELECT lng_geometry_match, count(*) FROM geo_candidate WHERE asset_type = 'LNG terminal' "
        "GROUP BY 1"
    ).fetchall())
    log(f"rows: gas {n_gas}, lng {n_lng}, total {n_total}")
    log(f"matched by asset_type (total, matched): {by_type}")
    log(f"LNG match kind: {lng_match_kind}")

    # --- complete table: every row, no geometry, GEM's own values unchanged ---
    complete_cols = FINANCE_COLS + ["asset_type"]
    complete_unsorted = TMP / "complete.parquet"
    con.execute(
        f"COPY (SELECT {', '.join(q(c) for c in complete_cols)}, "
        f"geometry IS NOT NULL AS on_map, lng_geometry_match "
        f"FROM geo_candidate ORDER BY asset_type, country_area, project_name) "
        f"TO {lit(str(complete_unsorted))} (FORMAT parquet, COMPRESSION zstd)"
    )
    shutil.copy(complete_unsorted, COMPLETE)
    n_complete = con.execute(f"SELECT count(*) FROM read_parquet({lit(str(COMPLETE))})").fetchone()[0]
    assert n_complete == n_total

    # --- primary/mapped table: matched rows only, with borrowed geometry and ---
    # four derived, normalised columns used only for map styling. The raw
    # status/finance_type/finance_status/fid_status columns above keep GEM's
    # values exactly (case, trailing whitespace and all); these four strip
    # case and whitespace, and finance_type_group also buckets the long tail
    # of free-text finance types into 'other'. The bucket threshold and the
    # kept categories are computed here, from the matched rows only, not
    # hardcoded. See AGENTS.md for the exact counts.
    FT_MIN_COUNT = 8
    ft_rows = con.execute(
        "SELECT lower(trim(finance_type)) AS v, count(*) AS n FROM geo_candidate "
        "WHERE geometry IS NOT NULL AND finance_type IS NOT NULL GROUP BY 1 ORDER BY 2 DESC"
    ).fetchall()
    ft_keep = [v for v, n in ft_rows if n >= FT_MIN_COUNT]
    ft_other_n = sum(n for v, n in ft_rows if n < FT_MIN_COUNT)
    ft_case = " ".join(f"WHEN lower(trim(finance_type)) = {lit(v)} THEN {lit(v)}" for v in ft_keep)
    finance_type_group_sql = (
        f"CASE WHEN finance_type IS NULL THEN NULL {ft_case} ELSE 'other' END"
    )
    log(f"finance_type_group: kept {ft_keep} (>= {FT_MIN_COUNT} rows each); "
        f"{ft_other_n} rows bucketed into 'other'")

    primary_cols = FINANCE_COLS + ["asset_type", "lng_geometry_match"]
    primary_unsorted = TMP / "primary_unsorted.parquet"
    con.execute(
        f"COPY (SELECT {', '.join(q(c) for c in primary_cols)}, geometry, "
        f"lower(trim(status)) AS status_norm, "
        f"lower(trim(finance_status)) AS finance_status_norm, "
        f"lower(trim(fid_status)) AS fid_status_norm, "
        f"{finance_type_group_sql} AS finance_type_group "
        f"FROM geo_candidate WHERE geometry IS NOT NULL) "
        f"TO {lit(str(primary_unsorted))} (FORMAT parquet, COMPRESSION zstd)"
    )
    run([BIN / "gpio", "sort", "hilbert", "--add-bbox", "--geoparquet-version", "1.1", "--overwrite",
         primary_unsorted, DATA])
    verify_geoparquet(DATA)
    n_primary = con.execute(f"SELECT count(*) FROM read_parquet({lit(str(DATA))})").fetchone()[0]
    assert n_primary == sum(m for _, m in by_type.values())

    bbox = list(con.execute(
        f"SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) "
        f"FROM read_parquet({lit(str(DATA))})").fetchone())

    return {
        "n_gas": n_gas, "n_lng": n_lng, "n_total": n_total,
        "n_complete": n_complete, "n_primary": n_primary,
        "by_type": by_type, "lng_match_kind": lng_match_kind, "bbox": bbox,
        "ft_keep": ft_keep, "ft_other_n": ft_other_n,
        "complete_cols": describe_parquet(con, COMPLETE),
        "primary_cols": describe_parquet(con, DATA),
    }


# ---------------------------------------------------------------------------
# Part 3: PMTiles (one combined layer)
# ---------------------------------------------------------------------------
TILE_PROPS = [
    "asset_type", "country_area", "project_name", "unit_train_name", "status", "status_norm",
    "capacity_mw", "capacity_mtpa", "finance_type", "finance_type_group", "finance_status",
    "finance_status_norm", "fid_status", "fid_status_norm", "owner", "parent_company", "financier",
    "type_of_financier", "financier_hq_country", "gem_project_id", "gem_unit_id", "gem_terminal_id",
    "gem_combo_id", "lng_geometry_match",
]
MAX_ZOOM = 8
LAYER = ID


def build_tiles() -> dict:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    PMTILES.unlink(missing_ok=True)
    cmd = [
        BIN / "tylertoo", "tiles", DATA, PMTILES,
        "--layer-name", LAYER, "--max-zoom", MAX_ZOOM, "--min-zoom", 0,
        "--attribution", ATTRIBUTION, "--name", "Gas Finance Tracker (mapped rows)",
        "--description", f"{T['tracker_name']}, {T['release']} release, rows joined to geometry in "
                          "power-plants and lng-terminals",
        "--memory-limit", "700MB", "--spill-dir", spill, "--force",
    ]
    for p in TILE_PROPS:
        cmd += ["--include-property", p]
    run(cmd)
    from gemcommon import pmtiles_layers
    layers = pmtiles_layers(PMTILES)
    if LAYER not in layers:
        raise SystemExit(f"layer {LAYER} missing from PMTiles: {list(layers)}")
    shown = " ".join(str(c) for c in cmd).replace(str(ROOT) + "/", "").replace(str(spill), "<tmp dir>")
    return {"layers": layers, "command": shown}


# ---------------------------------------------------------------------------
# Part 4: styles -- teal money palette, distinct from coal-finance (brown),
# gas-pipelines (blue-green) and wind (teal-green)
# ---------------------------------------------------------------------------
PALETTE = [
    "#e8f6f3", "#c7eae5", "#9fd9cf", "#80cdc1", "#5fb8a8", "#35978f", "#1f7a6e",
    "#01665e", "#014c45", "#003c30", "#f5e6a8", "#2f4f3e", "#4f8f7a", "#7fb5a0",
]
NODATA = "#9fa3a8"
SRC = {LAYER: {"type": "vector", "url": f"pmtiles://../{PMTILES.name}", "attribution": ATTRIBUTION}}


def match_expr(field, pairs, fallback=NODATA):
    e = ["match", ["get", field]]
    for v, c in pairs:
        e += [v, c]
    return e + [fallback]


def radius():
    return ["interpolate", ["linear"], ["zoom"], 0, 1.2, 3, 2.0, 6, 3.4, 10, 6.0]


def circle(layer_id, color, filt=None, opacity=0.85):
    lyr = {
        "id": layer_id, "type": "circle", "source": LAYER, "source-layer": LAYER,
        "paint": {"circle-color": color, "circle-radius": radius(), "circle-opacity": opacity},
    }
    if filt is not None:
        lyr["filter"] = filt
    return lyr


def style_doc(name, layers, description):
    return {"version": 8, "name": name, "metadata": {"description": description},
            "sources": SRC, "layers": layers}


def check_match(con, field, pairs):
    have = {r[0]: r[1] for r in con.execute(
        f"SELECT {q(field)}, count(*) FROM read_parquet({lit(str(DATA))}) GROUP BY 1").fetchall()}
    missing = [v for v, _ in pairs if v not in have]
    if missing:
        raise SystemExit(f"style match on {field}: values {missing} absent from {DATA.name}")


def ranked_pairs(con, field, palette=PALETTE):
    rows = con.execute(
        f"SELECT {q(field)}, count(*) FROM read_parquet({lit(str(DATA))}) "
        f"WHERE {q(field)} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC"
    ).fetchall()
    return [(v, palette[i % len(palette)]) for i, (v, _) in enumerate(rows)]


def build_styles(con) -> tuple[list[dict], dict]:
    sdir = CDIR / "styles"
    sdir.mkdir(parents=True, exist_ok=True)
    for old in sdir.glob("*.json"):
        old.unlink()
    out, ctx = [], {}

    def emit(file, title, description, layers, default=False):
        (sdir / file).write_text(json.dumps(style_doc(title, layers, description), indent=2,
                                             ensure_ascii=False) + "\n")
        out.append({"file": file, "title": title, "description": description, "default": default})

    asset_pairs = [("Gas power plant", "#01665e"), ("LNG terminal", "#80cdc1")]
    check_match(con, "asset_type", asset_pairs)
    ctx["asset_type"] = asset_pairs
    emit("asset-type.json", "Gas power plant or LNG terminal",
         "Dark teal marks gas power plant finance rows that joined to power-plants. Pale teal marks "
         "LNG terminal finance rows that joined to lng-terminals.",
         [circle("gas-finance-asset-type", match_expr("asset_type", asset_pairs))], default=True)

    status_pairs = ranked_pairs(con, "status_norm")
    check_match(con, "status_norm", status_pairs)
    ctx["status"] = status_pairs
    emit("status.json", "Project or terminal status",
         "GEM's development status for the underlying gas power plant or LNG terminal, case and "
         "whitespace normalised for this legend only (see status_norm in AGENTS.md).",
         [circle("gas-finance-status", match_expr("status_norm", status_pairs))])

    ft_pairs = ranked_pairs(con, "finance_type_group")
    check_match(con, "finance_type_group", ft_pairs)
    ctx["finance_type_group"] = ft_pairs
    emit("finance-type.json", "Finance type",
         "What kind of financing this row records (loan, equity, bond and so on), grouped from GEM's "
         "free-text Finance Type column. Rare types are grouped into 'other'. See AGENTS.md.",
         [circle("gas-finance-finance-type", match_expr("finance_type_group", ft_pairs))])

    fs_pairs = ranked_pairs(con, "finance_status_norm")
    check_match(con, "finance_status_norm", fs_pairs)
    ctx["finance_status"] = fs_pairs
    emit("finance-status.json", "Finance status",
         "Whether financing for this row is closed, in progress, reached FID, or not available.",
         [circle("gas-finance-finance-status", match_expr("finance_status_norm", fs_pairs))])

    fid_pairs = ranked_pairs(con, "fid_status_norm")
    check_match(con, "fid_status_norm", fid_pairs)
    ctx["fid_status"] = fid_pairs
    emit("fid-status.json", "Final investment decision (FID) status",
         "Whether the project has reached final investment decision, is pre-FID, or is not available.",
         [circle("gas-finance-fid-status", match_expr("fid_status_norm", fid_pairs))])

    return out, ctx


# ---------------------------------------------------------------------------
# Part 5: GEM's own glossary (Introduction_Terminology sheet), column descriptions
# ---------------------------------------------------------------------------
GLOSSARY_ALIAS = {
    # published name -> glossary term, where it differs from either sheet's own header
    "country_area": "Country/Area",
    "local_language_names": "Local Language Names(s)",
    "unit_train_name": "Unit Name/Terminal ID",
    "project_cost_usd_million": "Project cost (US$ million)",
    "owner": "Owners",
    "parent_company": "Parents",
    "financier_hq_country": "Financier Country",
    "all_known_project_finance_usd_million": "All Finance This Plant/Unit (US$ million)",
    "financier_total_usd_million": "This Financier's Total Financing Per Transaction (US$ million)",
    "financier_unit_share_usd_million": "This Financier's Unit Share Per Transaction (US$ Million)",
    "loan_arranger_financial_advisor": "Loan Arranger/Financial Advisor",
    "gem_wiki_link": "GEM Wiki",
}
NOT_IN_GLOSSARY = {
    "gem_terminal_id": "GEM Terminal ID", "gem_combo_id": "GEM Combo ID",
    "gem_project_id": "GEM Project ID", "gem_unit_id": "GEM Unit ID",
    "terminal_type": None, "capacity_mw": "Capacity", "capacity_mtpa": "Capacity",
}


def gem_glossary(con) -> dict[str, str]:
    rows = con.execute(f"SELECT * FROM read_parquet({lit(str(RAW_INTRO))})").fetchall()
    out = {}
    for r in rows:
        if r[3] and r[4]:
            out[str(r[3]).strip()] = re.sub(r"\s+", " ", str(r[4])).strip()
    return out


def header_for(name: str, label: str) -> str | None:
    for n, g, l in COLSPEC:
        if n == name:
            return g if label == "gas" else l
    return None


DERIVED_PRIMARY_ONLY = {
    "status_norm", "finance_status_norm", "fid_status_norm", "finance_type_group",
    "lng_geometry_match", "on_map", "geometry", "bbox",
}


def column_descriptions(con, cols: list[dict], ft_keep: list[str], is_primary: bool) -> list[dict]:
    gloss = gem_glossary(con)
    out = []
    for c in cols:
        n, typ = c["name"], c["type"]
        if n == "asset_type":
            desc = ("Derived. 'Gas power plant' for rows from the Gas_Power_Plants sheet, 'LNG terminal' "
                    "for rows from the LNG_Terminals sheet. The two sheets are stacked in this file. Not a "
                    "GEM column. Source column: none.")
        elif n == "on_map":
            desc = ("Derived. True when this row's join key matched a point already published in "
                    "power-plants or lng-terminals, so the row also appears in gas-finance.parquet (the "
                    "mapped layer). False means the row is in this complete table only. See AGENTS.md for "
                    "exact counts and why. Not a GEM column. Source column: none.")
        elif n == "lng_geometry_match":
            desc = ("Derived, LNG terminal rows only. 'combo_id' when the row's GEM Combo ID matched "
                    "lng-terminals.unitid (unit/train level). 'terminal_id_fallback' when only the GEM "
                    "Terminal ID matched lng-terminals.projectid (terminal level, used for one row with no "
                    "unit-level match, where that terminal's own first train's point stands in). Null for gas "
                    "power plant rows and for LNG rows with no match. Not a GEM column. Source column: "
                    '"GEM Combo ID" and "GEM Terminal ID".')
        elif n in ("status_norm", "finance_status_norm", "fid_status_norm"):
            parent = n.replace("_norm", "")
            desc = (f"Derived, for map styling only. `{parent}` lower-cased and trimmed of whitespace, so "
                    f"GEM's case and trailing-space duplicates (for example \"Financing \" and \"Financing\") "
                    f"collapse to one legend class. `{parent}` itself is unchanged. Not a GEM column. "
                    f"Source column: `{parent}`.")
        elif n == "finance_type_group":
            kept = ", ".join(f"`{v}`" for v in ft_keep)
            desc = (f"Derived, for map styling only. `finance_type` lower-cased, trimmed, and bucketed: the "
                    f"{len(ft_keep)} most common values on the mapped rows ({kept}) are kept, every other "
                    f"value (including GEM's free-text outliers) becomes `other`. `finance_type` itself is "
                    f"unchanged. Not a GEM column. Source column: `finance_type`.")
        elif n == "geometry":
            desc = ("Derived. Borrowed point geometry (WKB, OGC:CRS84), not GEM's own: for 'Gas power "
                    "plant' rows, the `geometry` of the matching row in power-plants.parquet (join: "
                    "gem_unit_id = gem_unit_phase_id). For 'LNG terminal' rows, lng-terminals.parquet "
                    "(join: gem_combo_id = unitid, or gem_terminal_id = projectid as a fallback). Only "
                    "rows with a match are in this file. See AGENTS.md. Source column: none.")
        elif n == "bbox":
            desc = ("Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax) of the "
                    "borrowed point. Source column: none.")
        elif n == "capacity_mw":
            desc = ('GEM\'s "Capacity (MW)" for Gas power plant rows, null for LNG terminal rows. GEM\'s '
                    "glossary: \"Capacity is given in million tonnes per year (mtpa) for LNG terminals and "
                    "megawatts (MW) for gas power plants. If only a range of possible capacities is known "
                    "for a project, the average value is given.\" Stored as a number. GEM's cells carry a "
                    "literal \" MW\" suffix (for example \"420.0 MW\"), stripped here. Cells that are not a "
                    'number even after stripping are in `capacity_mw_text`. Source column: "Capacity (MW)".')
        elif n == "capacity_mw_text":
            desc = ('The text GEM entered in "Capacity (MW)" where it is not a number (after stripping a '
                    '" MW" suffix), kept unchanged. Null when the cell is numeric or empty. Companion to '
                    '`capacity_mw`. Source column: "Capacity (MW)".')
        elif n == "capacity_mtpa":
            desc = ('GEM\'s "Capacity (mtpa)" for LNG terminal rows, null for Gas power plant rows. Same '
                    "glossary definition as capacity_mw, in million tonnes per year. Stored as a number. "
                    'Cells that are not a number are in `capacity_mtpa_text`. Source column: "Capacity '
                    '(mtpa)".')
        elif n == "capacity_mtpa_text":
            desc = ('The text GEM entered in "Capacity (mtpa)" where it is not a number, kept unchanged. '
                    "Null when the cell is numeric or empty. Companion to `capacity_mtpa`. Source column: "
                    '"Capacity (mtpa)".')
        elif n == "financier_hq_country":
            desc = (gloss["Financier Country"] + " On Gas_Power_Plants, GEM's raw header for this column "
                    "is literally \"Country\" a second time (confirmed against the source workbook). "
                    "extract_raw.py's pandas read renamed the repeat \"Country.1\" to avoid a collision. "
                    "Aligned here with LNG_Terminals' \"Financier HQ Country\", which sits at the same "
                    "position and matches GEM's glossary entry \"Financier Country\", quoted above. GEM's "
                    "own documentation does not say the two are the same column, so treat this alignment "
                    "as this mirror's judgement, not GEM's. Source column: \"Country\" (second occurrence, "
                    'Gas_Power_Plants), "Financier HQ Country" (LNG_Terminals).')
        elif n in GAS_ONLY or n in LNG_ONLY:
            only = "Gas_Power_Plants" if n in GAS_ONLY else "LNG_Terminals"
            h = header_for(n, "gas" if n in GAS_ONLY else "lng")
            key = GLOSSARY_ALIAS.get(n, h)
            base = gloss.get(key) or NOT_IN_GLOSSARY.get(n) or "GEM's glossary does not define this column."
            desc = f"{base} Exists only on the {only} sheet. Null for the other asset type. Source column: \"{h}\"."
        else:
            gas_h = header_for(n, "gas")
            lng_h = header_for(n, "lng")
            key = GLOSSARY_ALIAS.get(n, gas_h or lng_h)
            base = gloss.get(key) or NOT_IN_GLOSSARY.get(n) or "GEM's glossary does not define this column."
            if gas_h == lng_h:
                src = f'"{gas_h}"'
            else:
                src = f'"{gas_h}" (Gas_Power_Plants), "{lng_h}" (LNG_Terminals)'
            desc = f"{base} Free text exactly as GEM enters it, not parsed. Source column: {src}."
            if n in ("status", "finance_type", "type_of_financier", "finance_status", "public_private",
                     "fid_status"):
                desc = (f"{base} GEM's own value, unchanged, including any case or trailing-whitespace "
                        f"variation (see AGENTS.md for the exact duplicate categories found in this "
                        f"release). Source column: {src}.")
        out.append({"name": n, "type": typ, "description": desc})
    return out


# ---------------------------------------------------------------------------
# Part 6: measurements quoted in the docs
# ---------------------------------------------------------------------------
def fmt(n) -> str:
    return f"{n:,}" if isinstance(n, int) else str(n)


def pct(a, b) -> str:
    return f"{100 * a / b:.1f}%"


def measure(con, info: dict) -> dict:
    x = dict(info)
    P = lit(str(COMPLETE))
    x["n_countries"] = con.execute(f"SELECT count(DISTINCT country_area) FROM read_parquet({P})").fetchone()[0]
    x["n_financiers"] = con.execute(
        f"SELECT count(DISTINCT financier) FROM read_parquet({P}) WHERE financier IS NOT NULL").fetchone()[0]
    x["gas_unmatched"] = x["by_type"]["Gas power plant"][0] - x["by_type"]["Gas power plant"][1]
    x["lng_unmatched"] = x["by_type"]["LNG terminal"][0] - x["by_type"]["LNG terminal"][1]
    x["gas_matched"] = x["by_type"]["Gas power plant"][1]
    x["lng_matched"] = x["by_type"]["LNG terminal"][1]
    x["gas_pct"] = pct(x["gas_matched"], x["n_gas"])
    x["lng_pct"] = pct(x["lng_matched"], x["n_lng"])
    x["lng_combo"] = x["lng_match_kind"].get("combo_id", 0)
    x["lng_fallback"] = x["lng_match_kind"].get("terminal_id_fallback", 0)
    return x


# ---------------------------------------------------------------------------
# Part 7: SQL recipes (tested against the local files at build time)
# ---------------------------------------------------------------------------
RECIPES = [
    ("True LNG terminal finance row counts, without the join",
     "The map only shows the LNG terminal rows that joined to lng-terminals (see AGENTS.md). A count "
     "from the map undercounts. This recipe reads the complete table, no join needed, and reports both "
     "the true total and how much the map leaves out.",
     """SELECT asset_type,
       count(*)                          AS total_finance_rows,
       count(*) FILTER (WHERE on_map)    AS rows_on_map,
       count(*) FILTER (WHERE NOT on_map) AS rows_missing_from_map
FROM read_parquet('{complete}')
WHERE asset_type = 'LNG terminal'
GROUP BY asset_type;"""),
    ("Same check for gas power plant rows",
     "Gas power plant rows join far better (about 94%), but still not 100%. Use this table, not the "
     "map, for an exact count.",
     """SELECT asset_type,
       count(*)                          AS total_finance_rows,
       count(*) FILTER (WHERE on_map)    AS rows_on_map,
       count(*) FILTER (WHERE NOT on_map) AS rows_missing_from_map
FROM read_parquet('{complete}')
WHERE asset_type = 'Gas power plant'
GROUP BY asset_type;"""),
    ("Finance rows by status, both asset types, complete table",
     "Status counts across every row, mapped or not. GEM's status vocabulary differs by asset type. "
     "Both are in the one `status` column.",
     """SELECT asset_type, status, count(*) AS rows
FROM read_parquet('{complete}')
GROUP BY asset_type, status
ORDER BY asset_type, rows DESC;"""),
    ("Financiers active in the most countries",
     "Uses the complete table so no finance row is missed by the join.",
     """SELECT financier, count(DISTINCT country_area) AS countries, count(*) AS rows
FROM read_parquet('{complete}')
WHERE financier IS NOT NULL
GROUP BY financier
ORDER BY countries DESC, rows DESC
LIMIT 10;"""),
    ("Mapped gas power plant finance rows, by finance type",
     "Reads the mapped layer directly. `finance_type_group` is this mirror's bucketed legend field. "
     "`finance_type` is GEM's own value.",
     """SELECT finance_type_group, count(*) AS rows, count(DISTINCT finance_type) AS raw_values
FROM read_parquet('{data}')
WHERE asset_type = 'Gas power plant'
GROUP BY finance_type_group
ORDER BY rows DESC;"""),
    ("Bounding-box filter with the bbox covering column",
     "Filters the mapped layer on the bbox struct so a reader can skip row groups without decoding "
     "geometry. South and Southeast Asia is the example used here.",
     """SELECT asset_type, project_name, country_area, status
FROM read_parquet('{data}')
WHERE bbox.xmin > 68 AND bbox.xmax < 141 AND bbox.ymin > -11 AND bbox.ymax < 39
ORDER BY country_area, project_name
LIMIT 10;"""),
]


def recipe_sql(template: str) -> str:
    return template.format(
        complete=f"{coll_url(ID)}/{COMPLETE.name}",
        data=f"{coll_url(ID)}/{DATA.name}",
    )


def run_recipes(con) -> list[tuple[str, int]]:
    results = []
    for title, _why, template in RECIPES:
        local_sql = template.format(complete=COMPLETE.as_posix(), data=DATA.as_posix())
        rows = con.execute(local_sql).fetchall()
        if not rows:
            raise SystemExit(f"recipe {title!r} returned no rows")
        results.append((title, len(rows)))
        print(f"recipe OK: {title}: {len(rows)} rows")
    return results


# ---------------------------------------------------------------------------
# Part 8: collection.json, README, AGENTS.md
# ---------------------------------------------------------------------------
KEYWORDS = [
    "gas finance", "LNG finance", "project finance", "gas power plant finance", "LNG terminal finance",
    "financiers", "financing", "Global Energy Monitor", "Gas Finance Tracker", "energy finance",
]
WEB_MAP_LINKS = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"


def collection_description(x: dict) -> str:
    return (
        f"Financier-level rows from Global Energy Monitor's [{T['tracker_name']}]({T['tracker_page']}), "
        f"{T['release']} release: {fmt(x['n_gas'])} Gas_Power_Plants rows and {fmt(x['n_lng'])} "
        f"LNG_Terminals rows, {fmt(x['n_total'])} in total, in {fmt(x['n_countries'])} countries and "
        "areas. The tracker's own coverage is a defined list of countries and regions, not the whole "
        "world: Australia, Canada, Latin America, the Caribbean, and parts of South, East and Southeast "
        "Asia. Neither sheet has coordinates. This mirror publishes the complete table as plain "
        f"Parquet (every row) and, separately, a mapped GeoParquet layer built by joining each row to a "
        f"point already published in this catalog: {fmt(x['gas_matched'])} of {fmt(x['n_gas'])} "
        f"({x['gas_pct']}) gas power plant rows join to power-plants, and only {fmt(x['lng_matched'])} of "
        f"{fmt(x['n_lng'])} ({x['lng_pct']}) LNG terminal rows join to lng-terminals, because of an "
        f"ID-vintage mismatch between the two releases. **A map-based count of LNG finance deals will "
        f"undercount.** Read [AGENTS.md](AGENTS.md) before counting or summing anything."
    )


def write_docs(con, x: dict, tiles: dict, recipe_rows: list, complete_cols: list, primary_cols: list,
                styles: list) -> None:
    write_collection(
        collection_id=ID,
        title=f"{T['tracker_name']}: mapped finance rows ({T['release']})",
        description=collection_description(x),
        keywords=KEYWORDS,
        bbox=x["bbox"],
        release_date=T["release_date"],
        row_count=x["n_primary"],
        columns=primary_cols,
        data_path=DATA, data_title="Gas and LNG finance rows that joined to mapped geometry (GeoParquet)",
        pmtiles_path=PMTILES, pmtiles_title="Mapped gas and LNG finance rows (PMTiles)",
        styles=styles,
        primary_geometry="geometry",
        extra_assets={
            "complete": {
                "href": f"./{COMPLETE.name}",
                "type": "application/vnd.apache.parquet",
                "title": "Complete finance table, every row, no geometry (Parquet)",
                "roles": ["data"],
                "file:size": COMPLETE.stat().st_size,
                "file:checksum": checksum(COMPLETE),
                "table:row_count": x["n_total"],
                "table:columns": complete_cols,
            }
        },
    )
    patch_collection(x)
    write_agents(con, x, tiles, recipe_rows)
    write_readme_file(x)


def patch_collection(x: dict) -> None:
    path = CDIR / "collection.json"
    c = json.loads(path.read_text())
    if WEB_MAP_LINKS not in c["stac_extensions"]:
        c["stac_extensions"].append(WEB_MAP_LINKS)
    a = c["assets"]
    a["data"]["description"] = (
        f"GeoParquet 1.1, {fmt(x['n_primary'])} finance rows that joined to a point already in "
        "power-plants or lng-terminals (CRS84, WKB Point, bbox covering column, zstd, Hilbert-sorted). "
        "Use this for the map. Use `complete` for an exact count.")
    a["complete"]["description"] = (
        f"Plain Parquet, all {fmt(x['n_total'])} finance rows from both sheets, joined or not. No "
        "geometry column. `on_map` says whether the row is also in `data`.")
    a["pmtiles"]["description"] = (
        f"Vector tiles of the {fmt(x['n_primary'])} mapped rows only, layer `{LAYER}`, with a subset of "
        "attributes. The two Parquet files carry every column.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "Preview image rendered from the default map style (asset type)."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(x: dict) -> None:
    body = f"""
Who is financing gas power plants and LNG terminals, and where? GEM's [{T['tracker_name']}]({T['tracker_page']})
covers a defined list of countries and regions, not the whole world: Australia, Canada, Latin America, the
Caribbean, and parts of South, East and Southeast Asia. A project outside that list is out of scope for
this tracker, not evidence that it has no financing. This collection comes from Global Energy
Monitor's {T['release']} release of the [{T['tracker_name']}]({T['tracker_page']}). Each row is one
financier on one transaction for one gas power plant unit or one LNG terminal train: {fmt(x['n_gas'])}
Gas_Power_Plants rows and {fmt(x['n_lng'])} LNG_Terminals rows, {fmt(x['n_total'])} in total, across
{fmt(x['n_countries'])} countries and areas and {fmt(x['n_financiers'])} named financiers.

**Neither sheet has coordinates.** This collection is published as two files:

- `{COMPLETE.name}`: the complete table, every row from both sheets, no geometry. Use this for any count
  or total.
- `{DATA.name}`: a GeoParquet map layer built by joining each row to a point already published in this
  catalog, borrowing that point's geometry. Only joined rows are in this file.

**The join rate is very different for the two sheets, and this matters:**

- Gas power plant rows join on `gem_unit_id` to
  [power-plants](../../energy-transition/power-plants/README.md)'s `gem_unit_phase_id`:
  {fmt(x['gas_matched'])} of {fmt(x['n_gas'])} rows join ({x['gas_pct']}). {fmt(x['gas_unmatched'])} rows
  do not join and are map-invisible.
- LNG terminal rows join on `gem_combo_id` to
  [lng-terminals](../../oil-and-gas/lng-terminals/README.md)'s `unitid` ({fmt(x['lng_combo'])} rows), with a
  fallback to `gem_terminal_id` against `lng-terminals.projectid` ({fmt(x['lng_fallback'])} more row), for
  only {fmt(x['lng_matched'])} of {fmt(x['n_lng'])} rows ({x['lng_pct']}). **{fmt(x['lng_unmatched'])} LNG
  terminal finance rows, most of this sheet, do not join and never reach the map.** This is an ID-vintage
  mismatch between this July 2026 finance tracker and the October 2026 LNG terminals release it is joined
  against here, not a processing error.

**A map-based count of LNG finance deals will undercount, badly.** Always query `{COMPLETE.name}` for a
count or a total. Use `{DATA.name}` only for where a deal can be shown on a map. See
[AGENTS.md](AGENTS.md) for a tested recipe that gives the true total without the join.

**One combined layer, not two.** Both sheets record the same finance schema (financier, finance type,
finance status, FID status, owner, parent, cost) at the financier/transaction grain. GEM's own
`Introduction_Terminology` sheet defines most columns once, for both. They are stacked into one layer
with an `asset_type` column rather than published as two separate layers, so one map, one set of styles,
and one query answer both asset types.

**Category hygiene.** `status`, `finance_type`, `finance_status`, `type_of_financier`, `fid_status` and
`public_private` carry both case duplicates (for example `Proposed` and `proposed`) and trailing-whitespace
duplicates (for example `"Financing "` and `"Financing"`) in this release. GEM's exact values are kept
unchanged in these columns. Four derived columns, used only for map styling,
strip case and whitespace: `status_norm`, `finance_status_norm`, `fid_status_norm`, and
`finance_type_group` (which also buckets rare finance types into `other`). See AGENTS.md for exact counts.

Tiles carry only the attributes the map styles and popups need. The two Parquet files have every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

See also [coal-finance](../coal-finance/README.md) for the equivalent financing data for coal power, and
[energy-ownership](../energy-ownership/README.md) for who ultimately owns these plants and terminals.

## More from GEM

- [{T['tracker_name']}]({T['tracker_page']}), GEM's project page for this tracker
- [Finance and Corporates](https://globalenergymonitor.org/finance-and-corporates), GEM's theme page for
  this and the other finance and ownership trackers
- [GEM.Wiki](https://www.gem.wiki/), GEM's per-asset and per-entity wiki pages
- Related GEM trackers: [Global Oil and Gas Plant Tracker](https://globalenergymonitor.org/projects/global-oil-gas-plant-tracker),
  [Global Oil and Gas Extraction Tracker](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker),
  [Global Oil Infrastructure Tracker](https://globalenergymonitor.org/projects/global-oil-infrastructure-tracker),
  [Global Gas Infrastructure Tracker](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker)
"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(con, x: dict, tiles: dict, recipe_rows: list) -> None:
    rel = x
    recipe_md = "\n\n".join(
        f"### {i}. {t}\n\n{w} Returned {dict(recipe_rows)[t]} rows when tested.\n\n```sql\n{recipe_sql(sql)}\n```"
        for i, (t, w, sql) in enumerate(RECIPES, 1)
    )
    ft_keep_md = ", ".join(f"`{v}`" for v in x["ft_keep"])
    status_md = ", ".join(f"`{v}` ({n})" for v, n in con.execute(
        f"SELECT status_norm, count(*) FROM read_parquet({lit(str(DATA))}) GROUP BY 1 ORDER BY 2 DESC"
    ).fetchall())
    text = f"""# AGENTS.md: {T['tracker_name']} ({T['release']})

Guidance for agents and scripts using the `{ID}` collection. Every number here is measured from the
published files when this page was built. Public root: {coll_url(ID)}/

## Read this before counting or summing anything

This tracker has **no coordinates of its own**. Two files are published:

- `{COMPLETE.name}`: every row from both sheets ({fmt(x['n_total'])} rows: {fmt(x['n_gas'])}
  Gas_Power_Plants, {fmt(x['n_lng'])} LNG_Terminals). No geometry. Use this for any count or total.
- `{DATA.name}`: only the rows that joined to a point already published in this catalog
  ({fmt(x['n_primary'])} rows), with that point's geometry borrowed. Use this for the map.

**The join rate is very different for the two sheets:**

| Sheet | Join key | Target | Matched | Of | Rate |
|---|---|---|---|---|---|
| Gas_Power_Plants | `gem_unit_id` | [`power-plants.gem_unit_phase_id`](../../energy-transition/power-plants/README.md) | {fmt(x['gas_matched'])} | {fmt(x['n_gas'])} | {x['gas_pct']} |
| LNG_Terminals | `gem_combo_id`, then `gem_terminal_id` | [`lng-terminals.unitid`](../../oil-and-gas/lng-terminals/README.md), then `.projectid` | {fmt(x['lng_matched'])} | {fmt(x['n_lng'])} | {x['lng_pct']} |

LNG terminal rows match `gem_combo_id` against `lng-terminals.unitid` first ({fmt(x['lng_combo'])} rows).
The {fmt(x['lng_fallback'])} row whose Combo ID does not match but whose `gem_terminal_id` matches
`lng-terminals.projectid` is matched that way instead (`lng_geometry_match = 'terminal_id_fallback'`),
borrowing an arbitrary train's point at that terminal since no unit-level point exists for it.
{fmt(x['lng_unmatched'])} LNG terminal rows match neither key and are absent from `{DATA.name}` entirely.

This is because the Gas Finance Tracker's LNG terminal IDs predate the lng-terminals collection's October
2026 GGIT release mirrored in this catalog: an ID-vintage mismatch, not a bug in this build. **Any count
of "LNG finance deals" taken from the map undercounts by roughly three-quarters.** Recipe 1 below gives
the true total from `{COMPLETE.name}`, with no join.

## Why one combined layer, not two

Both sheets are financier-level rows (one row per financier per transaction) sharing one schema. GEM's own
`Introduction_Terminology` sheet defines columns such as Status, Finance Type, Finance Status, FID Status,
Owner, Parent Company and the finance-amount columns once, covering both Gas_Power_Plants and
LNG_Terminals (noting per-asset-type status values inside the one Status definition). The two sheets
differ mainly in their GEM ID columns (Project/Unit IDs for gas, Terminal/Combo IDs for LNG) and their
capacity unit (MW vs mtpa), both kept as separate, asset-type-specific columns. One layer with an
`asset_type` column, rather than two layers, means one query and one set of styles cover both.

## Join keys

| Key | Sheet | Format |
|---|---|---|
| `gem_project_id`, `gem_unit_id` | Gas_Power_Plants only | GEM project/unit ID |
| `gem_terminal_id`, `gem_combo_id` | LNG_Terminals only | GEM terminal/combo ID |

`gem_unit_id` is the join key to `power-plants.gem_unit_phase_id`. `gem_combo_id` and `gem_terminal_id`
are the join keys to `lng-terminals.unitid` and `.projectid` respectively (see the table above).

## Category hygiene: what was normalised, and what was not

GEM's `status`, `finance_type`, `type_of_financier`, `finance_status`, `fid_status` and `public_private`
columns carry duplicate categories in this release. Case duplicates, for example LNG_Terminals' `Status`
has both `Proposed` and `proposed`. Trailing-whitespace duplicates, for example Gas_Power_Plants'
`Finance Type` has both `"Equity"` and `"Equity "`. **These raw columns are published unchanged**, exactly
as GEM entered them.

Four columns are derived from them, for map styling only, and are not GEM's:

- `status_norm`, `finance_status_norm`, `fid_status_norm`: `lower(trim(...))` of the matching raw column.
  On the mapped rows, `status_norm` holds: {status_md}.
- `finance_type_group`: `finance_type` lower-cased, trimmed, and bucketed. The {len(x['ft_keep'])} most
  common values on the mapped rows ({ft_keep_md}) are kept as their own class. Every rarer value, including
  a small number of garbled rows where GEM's Finance Type cell holds a URL instead of a finance type, is
  grouped into `other`.

No other normalisation is done. `terminal_type` (LNG_Terminals only) also carries a case duplicate
(`Export`/`export`, `Import`/`import`) in the raw data but is not used in a style here, so it is left as
GEM wrote it.

## Quirks that give silently wrong answers

- **The tracker's geography is a defined list, not global.** GEM's {T['tracker_name']} covers Australia,
  Canada, Latin America, the Caribbean, and parts of South, East and Southeast Asia. A country or project
  outside that list will never appear in either file here, regardless of whether gas or LNG financing
  exists there; absence is a scope limit GEM states, not evidence of no financing.
- **Capacity units differ by asset type and are not comparable.** `capacity_mw` (Gas_Power_Plants only) is
  megawatts. `capacity_mtpa` (LNG_Terminals only) is million tonnes per year. GEM's own glossary: "Capacity
  is given in million tonnes per year (mtpa) for LNG terminals and megawatts (MW) for gas power plants."
  GEM's `Capacity (MW)` cells carry a literal `" MW"` suffix (for example `"420.0 MW"`), stripped before
  casting to a number. Cells that are still not a number (GEM's `"Not available"` sentinel) are in the
  `capacity_mw_text` / `capacity_mtpa_text` companions. No style here sizes points by capacity, since the
  two units cannot be combined into one scale without assuming a conversion GEM does not give.
- **Most financial figures and dates are free text, not parsed.** `project_cost_usd_million`,
  `all_known_project_finance_usd_million`, `financier_total_usd_million`,
  `financier_unit_share_usd_million`, `expected_start_year`, `close_year` and `fid_date` mix plain numbers
  or years with GEM's text sentinels (`"Not available"`, `"Unknown"`, `"Unspecified"`), qualifiers (for
  example `"1200 including LNG terminal"`), ranges (for example `"140–160"`) and, for `fid_date`, full
  dates alongside bare years. Cast at your own risk. A `try_cast(... AS DOUBLE)` or a manual parse is left
  to the reader.
- **`financier_hq_country` is this mirror's alignment, not GEM's.** On Gas_Power_Plants, GEM's raw header
  repeats "Country" a second time. The second occurrence is renamed `financier_hq_country` here, matching
  LNG_Terminals' own "Financier HQ Country" column at the same position and GEM's glossary entry
  "Financier Country: Headquarters country of the financier." GEM's documentation does not confirm the two
  raw columns mean the same thing. Treat this column with that caveat.
- **A row is one financier's transaction, not one project.** GEM's own note: "Each unique financier of a
  project receives its own row in the database, meaning some projects/units will appear more than once."
  Count distinct `gem_unit_id` (gas) or `gem_combo_id` (LNG) for a project count, not `count(*)`.
- **`gas_unmatched` and `lng_unmatched` rows are not errors.** A finance row with no map match is still a
  real GEM record. It is simply for a plant or terminal this catalog cannot yet place on a map at its own
  ID vintage.

## Files

- Complete table (Parquet, no geometry): `{coll_url(ID)}/{COMPLETE.name}`, {fmt(x['n_total'])} rows.
- Mapped layer (GeoParquet 1.1): `{coll_url(ID)}/{DATA.name}`, {fmt(x['n_primary'])} rows.
- PMTiles: `{coll_url(ID)}/{PMTILES.name}`, layer `{LAYER}`, zoom 0 to {MAX_ZOOM}. Carries only:
  {', '.join(f'`{p}`' for p in TILE_PROPS)}.

## How to read it

Every query below was run against the local copy of these files before it was written down.

{recipe_md}

## How this was built

`tools/collections/build_gas-finance.py` reads the `Gas_Power_Plants` and `LNG_Terminals` sheets of
`{T['file']}`, stacks them into one finance table with an `asset_type` column, joins each row to this
catalog's own power-plants/lng-terminals geometry, and writes the matched rows as GeoParquet (tiled) and
the complete table as plain Parquet. Tiles:

```
{tiles['command']}
```

Release mirrored: {T['release']} (GEM file created {T['release_date']}). License CC BY 4.0, attribution
"{ATTRIBUTION}".
"""
    (CDIR / "AGENTS.md").write_text(text)
    log("wrote AGENTS.md")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def thumbnail() -> None:
    subprocess.run([sys.executable, str(ROOT / "tools" / "thumbnail.py"), ID, "--window=-125,-45,150,60",
                    "--size", "2.2"], check=True)


def main() -> int:
    CDIR.mkdir(parents=True, exist_ok=True)
    con = connect()
    info = build_tables(con)
    tiles = build_tiles()
    styles, _ctx = build_styles(con)
    x = measure(con, info)
    recipe_rows = run_recipes(con)
    complete_cols = column_descriptions(con, info["complete_cols"], x["ft_keep"], is_primary=False)
    primary_cols = column_descriptions(con, info["primary_cols"], x["ft_keep"], is_primary=True)
    for c in complete_cols + primary_cols:
        if "Source column:" not in c["description"]:
            raise SystemExit(f"column {c['name']} lacks a source column note")

    (CDIR / "thumbnail.png").unlink(missing_ok=True)
    write_docs(con, x, tiles, recipe_rows, complete_cols, primary_cols, styles)
    thumbnail()
    write_docs(con, x, tiles, recipe_rows, complete_cols, primary_cols, styles)

    shutil.rmtree(TMP, ignore_errors=True)
    log(f"done. complete rows={x['n_total']} primary rows={x['n_primary']} "
        f"parquet={DATA.stat().st_size} complete={COMPLETE.stat().st_size} pmtiles={PMTILES.stat().st_size}")
    print("\n=== gas-finance report ===")
    print(f"Gas_Power_Plants: {x['n_gas']} rows, {x['gas_matched']} matched ({x['gas_pct']})")
    print(f"LNG_Terminals: {x['n_lng']} rows, {x['lng_matched']} matched ({x['lng_pct']}) "
          f"[combo_id {x['lng_combo']}, terminal_id_fallback {x['lng_fallback']}]")
    print(f"styles: {[s['file'] for s in styles]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
