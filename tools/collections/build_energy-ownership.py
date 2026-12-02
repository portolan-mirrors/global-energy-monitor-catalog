#!/usr/bin/env python3
"""Build the `energy-ownership` collection: the Global Energy Ownership Tracker.

    python3 tools/collections/build_energy-ownership.py

This tracker has no coordinates of its own. It is the catalog's join
collection: every row names an asset by the same ID scheme GEM's other
trackers use, and a GEM entity ID for each owner. This builder borrows point
or line geometry from four collections already built in this catalog
(power-plants, coal-mines, gas-pipelines, lng-terminals), rolls the
edge-level ownership data up to one row per asset, and publishes that as a
map layer. It also republishes the tracker's own tables at full edge-level
detail, unchanged, so nothing is lost for an asset this catalog does not map.

Writes:

  staging/publish/energy-ownership/energy-ownership.parquet        joined, mapped assets (GeoParquet 1.1)
  staging/publish/energy-ownership/asset-ownership.parquet         full Asset_Ownership sheet (plain Parquet)
  staging/publish/energy-ownership/entity-ownership.parquet        full Entity_Ownership sheet (plain Parquet)
  staging/publish/energy-ownership/entities.parquet                full All_Entities sheet (plain Parquet)
  staging/publish/energy-ownership/energy-ownership.pmtiles        tylertoo tiles of the joined layer
  catalog/energy-ownership/{collection.json,README.md,AGENTS.md,thumbnail.png,styles/*.json}

Every number quoted in the docs is computed here at build time. This builder
depends on power-plants, coal-mines, gas-pipelines and lng-terminals already
being built (their staging/publish/*.parquet must exist).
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
from gemcommon import (  # noqa: E402
    CATALOG, PUBLIC_BASE, PUBLISH, ownership_dir,
    checksum, snake, tracker, write_collection, write_readme,
)

ID = "energy-ownership"
T = tracker(ID)
BIN = Path(sys.executable).parent
RAW_DIR = ownership_dir()
OUT = publish_dir(ID)
TMP = ROOT / "staging" / "tmp" / ID
COLL = catalog_dir(ID)
DATA = OUT / f"{ID}.parquet"
ASSET_OWNERSHIP = OUT / "asset-ownership.parquet"
ENTITY_OWNERSHIP = OUT / "entity-ownership.parquet"
ENTITIES = OUT / "entities.parquet"
TILES = OUT / f"{ID}.pmtiles"
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"
PUBLIC_URL = f"{coll_url(ID)}/{ID}.parquet"

# The nine collections this release's Asset_Ownership sheet joins to (measured below; all
# of this catalog's built collections for the tracker's 11 asset types). Every type now
# reaches a host collection; Oil or NGL Pipeline is the one that does not join at 100% (see
# AGENTS.md: release skew between this tracker and the newer oil-ngl-pipelines build).
PP = publish_dir("power-plants") / "power-plants.parquet"
CM = publish_dir("coal-mines") / "coal-mines.parquet"
GP = publish_dir("gas-pipelines") / "gas-pipelines.parquet"
LT = publish_dir("lng-terminals") / "lng-terminals.parquet"
CP = publish_dir("cement-plants") / "cement-plants.parquet"
CHEM = publish_dir("chemical-plants") / "chemical-plants.parquet"
ISP = publish_dir("iron-steel-plants") / "iron-steel-plants.parquet"
IOM = publish_dir("iron-ore-mines") / "iron-ore-mines.parquet"
ONP = publish_dir("oil-ngl-pipelines") / "oil-ngl-pipelines.parquet"
UNIT_TYPES = ("Coal Plant", "Oil & Gas Plant", "Bioenergy Plant", "LNG Terminals")
STATE_TYPES = ("state", "state body")
# Host collections whose geometry is a line, not a point; styles need a line layer for these.
LINE_HOSTS = ("gas-pipelines", "oil-ngl-pipelines")
HOST_OF = {
    "Coal Plant": "power-plants", "Oil & Gas Plant": "power-plants", "Bioenergy Plant": "power-plants",
    "Coal Mine": "coal-mines", "Natural Gas Transmission Pipeline": "gas-pipelines",
    "LNG Terminals": "lng-terminals", "Cement or Concrete Plant": "cement-plants",
    "Chemicals": "chemical-plants", "Iron & Steel Plant": "iron-steel-plants",
    "Iron Ore Mine": "iron-ore-mines", "Oil or NGL Pipeline": "oil-ngl-pipelines",
}


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


def lit(s) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def run(cmd: list, **kw) -> subprocess.CompletedProcess:
    cmd = [str(c) for c in cmd]
    log("$ " + " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        sys.stderr.write(r.stdout + r.stderr)
        raise SystemExit(f"command failed ({r.returncode}): {cmd[0]}")
    return r


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    return con


def require_dependencies() -> None:
    missing = [p for p in (PP, CM, GP, LT, CP, CHEM, ISP, IOM, ONP) if not p.exists()]
    if missing:
        raise SystemExit(
            "energy-ownership joins to power-plants, coal-mines, gas-pipelines, lng-terminals, "
            "cement-plants, chemical-plants, iron-steel-plants, iron-ore-mines and "
            f"oil-ngl-pipelines; build those first, missing: {[str(m) for m in missing]}"
        )


def describe_parquet(con, path: Path) -> list[dict]:
    rows = con.execute(f"DESCRIBE SELECT * FROM read_parquet({lit(str(path))})").fetchall()
    kinds = {"VARCHAR": "string", "DOUBLE": "float64", "INTEGER": "int32", "BIGINT": "int64",
             "BOOLEAN": "bool", "DATE": "date", "TIMESTAMP": "timestamp"}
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


def verify_geoparquet(path: Path) -> None:
    r = run([BIN / "gpio", "check", "all", path])
    log("gpio check all: " + r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "gpio check all: ok")
    r = run([BIN / "gpio", "inspect", path])
    for needle in ("GeoParquet Version: 1.1", "CRS84"):
        if needle not in r.stdout:
            raise SystemExit(f"gpio inspect of {path.name} lacks {needle!r}:\n{r.stdout}")


# ---------------------------------------------------------------------------
# 1. Raw sheet row counts (reported, not hardcoded)
# ---------------------------------------------------------------------------
SHEETS = ("All_Entities", "Asset_Ownership", "Entity_Ownership")


def sheet_counts(con) -> dict[str, int]:
    out = {}
    for s in SHEETS:
        p = RAW_DIR / f"{s}.parquet"
        if not p.exists():
            raise SystemExit(f"missing raw sheet {p}; run tools/extract_raw.py")
        out[s] = con.execute(f"SELECT count(*) FROM read_parquet({lit(str(p))})").fetchone()[0]
    log(f"raw sheet rows: {out}")
    return out


# ---------------------------------------------------------------------------
# 2. The joined, mapped layer: one row per asset, geometry borrowed from the host
# ---------------------------------------------------------------------------
JOIN_SQL = f"""
WITH edges AS (
  SELECT a."Asset Type" AS asset_type,
         CASE WHEN a."Asset Type" IN {UNIT_TYPES!r} THEN a."Asset Unit ID" ELSE a."Asset ID" END AS grain_key,
         a."Asset ID" AS asset_id, a."Asset Unit ID" AS asset_unit_id, a."Asset Name" AS asset_name,
         a."Immediate Owner Entity ID" AS owner_entity_id, a."Immediate Owner Entity Name" AS owner_name,
         a."% Share of Ownership" AS share_pct, a."Share Imputed?" AS share_imputed,
         e."Entity Type" AS owner_entity_type,
         coalesce(e."Headquarters Country", e."Registration Country") AS owner_country
  FROM read_parquet({lit(str(RAW_DIR / "Asset_Ownership.parquet"))}) a
  LEFT JOIN read_parquet({lit(str(RAW_DIR / "All_Entities.parquet"))}) e
    ON a."Immediate Owner Entity ID" = e."Entity ID"
),
host AS (
  SELECT 'Coal Plant' AS asset_type, gem_unit_phase_id AS grain_key, 'power-plants' AS host_collection,
         country_area, geometry FROM read_parquet({lit(str(PP))})
  UNION ALL
  SELECT 'Oil & Gas Plant', gem_unit_phase_id, 'power-plants', country_area, geometry
  FROM read_parquet({lit(str(PP))})
  UNION ALL
  SELECT 'Bioenergy Plant', gem_unit_phase_id, 'power-plants', country_area, geometry
  FROM read_parquet({lit(str(PP))})
  UNION ALL
  SELECT 'Coal Mine', gem_mine_id, 'coal-mines', country_area, geometry FROM read_parquet({lit(str(CM))})
  UNION ALL
  SELECT 'Natural Gas Transmission Pipeline', project_id, 'gas-pipelines', countries_or_areas, geometry
  FROM read_parquet({lit(str(GP))})
  UNION ALL
  SELECT 'LNG Terminals', unitid, 'lng-terminals', country_area, geometry FROM read_parquet({lit(str(LT))})
  UNION ALL
  SELECT 'Cement or Concrete Plant', gem_plant_id, 'cement-plants', country_area, geometry
  FROM read_parquet({lit(str(CP))})
  UNION ALL
  SELECT 'Chemicals', gem_plant_id, 'chemical-plants', country_area, geometry
  FROM read_parquet({lit(str(CHEM))})
  UNION ALL
  SELECT 'Iron & Steel Plant', gem_plant_id, 'iron-steel-plants', country_area, geometry
  FROM read_parquet({lit(str(ISP))})
  UNION ALL
  SELECT 'Iron Ore Mine', gem_asset_id, 'iron-ore-mines', country_area, geometry
  FROM read_parquet({lit(str(IOM))})
  UNION ALL
  SELECT 'Oil or NGL Pipeline', project_id, 'oil-ngl-pipelines', countries_or_areas, geometry
  FROM read_parquet({lit(str(ONP))})
),
agg AS (
  SELECT asset_type, grain_key, any_value(asset_id) AS asset_id, any_value(asset_unit_id) AS asset_unit_id,
    any_value(asset_name) AS asset_name, count(*) AS owner_count,
    max(share_pct) AS max_share_pct, sum(share_pct) AS total_share_reported_pct,
    sum(CASE WHEN owner_entity_type IN {STATE_TYPES!r} THEN share_pct ELSE 0 END) AS state_owned_share_pct,
    bool_or(share_imputed = 'imputed value') AS any_imputed_share
  FROM edges GROUP BY 1, 2
),
majority AS (
  SELECT asset_type, grain_key, owner_entity_id, owner_name, owner_entity_type, owner_country, share_pct,
    row_number() OVER (PARTITION BY asset_type, grain_key ORDER BY share_pct DESC, owner_entity_id ASC) AS rn
  FROM edges
),
tied AS (
  SELECT e.asset_type, e.grain_key, count(*) AS n_tied
  FROM edges e JOIN agg g ON e.asset_type = g.asset_type AND e.grain_key = g.grain_key
    AND e.share_pct = g.max_share_pct
  GROUP BY 1, 2
)
SELECT
  h.asset_type, a.asset_id, a.asset_unit_id, a.asset_name, h.host_collection, h.country_area,
  a.owner_count,
  m.owner_entity_id AS majority_owner_entity_id, m.owner_name AS majority_owner_name,
  m.owner_entity_type AS majority_owner_entity_type, m.owner_country AS majority_owner_country,
  m.share_pct AS majority_owner_share_pct, (t.n_tied > 1) AS majority_owner_tied,
  CASE WHEN h.country_area IS NULL OR m.owner_country IS NULL THEN 'unknown'
       WHEN h.country_area = m.owner_country THEN 'domestic' ELSE 'foreign' END AS ownership_origin,
  a.state_owned_share_pct,
  CASE WHEN a.state_owned_share_pct = 0 THEN 'none' WHEN a.state_owned_share_pct >= 100 THEN 'full'
       ELSE 'partial' END AS state_ownership_class,
  a.total_share_reported_pct, a.any_imputed_share,
  h.geometry, h.grain_key AS _grain_key
FROM host h
JOIN agg a ON h.asset_type = a.asset_type AND h.grain_key = a.grain_key
LEFT JOIN majority m ON h.asset_type = m.asset_type AND h.grain_key = m.grain_key AND m.rn = 1
LEFT JOIN tied t ON h.asset_type = t.asset_type AND h.grain_key = t.grain_key
"""

COLUMN_DESC = {
    "asset_type": (
        "Which kind of asset this row is, from the Asset_Ownership sheet's \"Asset Type\". All 11 of the "
        "tracker's asset types join to a geo collection already in this catalog: Coal Plant, "
        "Oil & Gas Plant and Bioenergy Plant (joined to power-plants), Coal Mine (coal-mines), Natural Gas "
        "Transmission Pipeline (gas-pipelines), LNG Terminals (lng-terminals), Cement or Concrete Plant "
        "(cement-plants), Chemicals (chemical-plants), Iron & Steel Plant (iron-steel-plants), Iron Ore "
        "Mine (iron-ore-mines) and Oil or NGL Pipeline (oil-ngl-pipelines). Ten of the eleven match 100%; "
        "Oil or NGL Pipeline does not (see AGENTS.md for the measured rate and why). Source column: "
        '"Asset Type".'
    ),
    "asset_id": (
        "GEM's own ID for the asset, in whichever scheme its host collection publishes: \"GEM location ID\" "
        "for power plant units, \"GEM Mine ID\" for coal mines, \"ProjectID\" for pipelines and terminals, "
        "\"GEM plant ID\" for cement, chemical and iron and steel plants, \"GEM asset ID\" for iron ore "
        "mines. Shared by every unit or phase of the same plant, mine or terminal. Source column: "
        '"Asset ID".'
    ),
    "asset_unit_id": (
        "GEM's unit, phase or terminal-unit ID, null for Coal Mine and Natural Gas Transmission Pipeline "
        "rows, which Asset_Ownership tracks at the asset_id grain only. This is the join key to "
        "power-plants.gem_unit_phase_id and lng-terminals.unitid. Source column: \"Asset Unit ID\"."
    ),
    "asset_name": (
        "The asset's name as Asset_Ownership names it. One value per asset_type plus asset_id/asset_unit_id "
        "group; any_value() picked one copy of an identical name repeated across that asset's ownership "
        'edges. Source column: "Asset Name".'
    ),
    "host_collection": (
        "Derived. Which collection in this catalog supplied this row's geometry and country: "
        "power-plants, coal-mines, gas-pipelines, lng-terminals, cement-plants, chemical-plants, "
        "iron-steel-plants, iron-ore-mines or oil-ngl-pipelines. Join back to that collection on "
        "asset_unit_id (power-plants.gem_unit_phase_id, lng-terminals.unitid) or asset_id (gem_mine_id, "
        "project_id, gem_plant_id or gem_asset_id, by host) for status, capacity and every other host "
        "attribute. Not a GEM column. Source column: none."
    ),
    "country_area": (
        "Country or area, borrowed unchanged from the host collection's own country field (most hosts "
        "call it \"Country/Area\"; gas-pipelines and oil-ngl-pipelines call it \"Countries/Areas\" and can "
        "hold more than one country for a pipeline that crosses a border). Not from the ownership "
        'tracker. Source column: none (borrowed from the host collection).'
    ),
    "owner_count": (
        "Derived. Number of Asset_Ownership rows (immediate-owner edges) for this asset: one row per "
        "distinct owner. An asset with several owners has several edges rolled into this one row; see "
        "AGENTS.md before you sum anything across assets. Not a GEM column. Source column: none."
    ),
    "majority_owner_entity_id": (
        "Derived. The GEM Entity ID of the immediate owner with the largest \"% Share of Ownership\" among "
        "this asset's edges. Ties (more than one owner at the same largest share) are broken by the lowest "
        "Entity ID, flagged in majority_owner_tied; see AGENTS.md. Not a GEM column. Source column: "
        '"Immediate Owner Entity ID".'
    ),
    "majority_owner_name": (
        "Derived. The majority (or tie-broken) immediate owner's name. Not a GEM column. Source column: "
        '"Immediate Owner Entity Name".'
    ),
    "majority_owner_entity_type": (
        "Derived. The majority owner's Entity Type, resolved through entities.parquet (All_Entities): "
        "legal entity, state, state body, arrangement, unknown entity or person. GEM's definition: "
        "\"The options follow the definitions in the Beneficial Ownership Data Standard\". Not a GEM "
        'column. Source column: "Entity Type" of entities.parquet.'
    ),
    "majority_owner_country": (
        "Derived. The majority owner's Headquarters Country, or Registration Country where Headquarters "
        "Country is null, from entities.parquet. Compared to country_area to derive ownership_origin; the "
        "comparison is an exact string match, not a geocoded one, so a spelling difference between the two "
        "country fields can read as 'foreign' when the country is really the same. See AGENTS.md. Not a "
        'GEM column. Source column: "Headquarters Country", "Registration Country" of entities.parquet.'
    ),
    "majority_owner_share_pct": (
        "Derived. The majority owner's \"% Share of Ownership\", 0 to 100. Not a GEM column. Source "
        'column: "% Share of Ownership".'
    ),
    "majority_owner_tied": (
        "Derived. True when two or more owners of this asset share the largest reported ownership share; "
        "majority_owner_entity_id then names only the one with the lowest Entity ID, not a true majority. "
        "Not a GEM column. Source column: none."
    ),
    "ownership_origin": (
        "Derived. 'domestic' when majority_owner_country equals country_area (exact text match), 'foreign' "
        "when both are known and differ, 'unknown' when either is null. A coarse cross-border signal only; "
        "see its caveat under majority_owner_country. Not a GEM column. Source column: none."
    ),
    "state_owned_share_pct": (
        "Derived. Sum of \"% Share of Ownership\" across every owner of this asset whose Entity Type is "
        "state or state body. 0 when no owner is state or state body. Not a GEM column. Source column: "
        '"% Share of Ownership", "Entity Type" of entities.parquet.'
    ),
    "state_ownership_class": (
        "Derived. 'none' when state_owned_share_pct is 0, 'full' when it is 100 or more (imputed shares "
        "can push the sum slightly over 100), 'partial' otherwise. Not a GEM column. Source column: none."
    ),
    "total_share_reported_pct": (
        "Derived. Sum of \"% Share of Ownership\" across every owner of this asset. Often not 100: shares "
        "can be imputed, rounded or simply not add to a full accounting in GEM's source documents. Do not "
        "read a value under 100 as 'the rest is unowned'. Not a GEM column. Source column: "
        '"% Share of Ownership".'
    ),
    "any_imputed_share": (
        "Derived. True when at least one of this asset's ownership edges has \"Share Imputed?\" = "
        "'imputed value', meaning GEM estimated rather than sourced that share. Not a GEM column. Source "
        'column: "Share Imputed?".'
    ),
    "geometry": (
        "Derived. Point geometry for every asset type except Natural Gas Transmission Pipeline and Oil or "
        "NGL Pipeline, whose host collections (gas-pipelines, oil-ngl-pipelines) carry line geometry "
        "instead, null where that host has no drawn route for the asset. Borrowed unchanged from "
        "host_collection's own geometry column, in OGC:CRS84. This file mixes Point and MultiLineString "
        "geometry; filter on host_collection (or whether it is in ('gas-pipelines', 'oil-ngl-pipelines')) "
        "to separate them. Source column: none (borrowed from the host collection)."
    ),
    "bbox": (
        "Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax); null for the rows "
        "whose geometry is null. Source column: none."
    ),
}


def build_joined(con) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    con.execute(f"CREATE TEMP TABLE joined AS {JOIN_SQL}")
    total = con.execute("SELECT count(*) FROM joined").fetchone()[0]
    with_geom = con.execute("SELECT count(*) FROM joined WHERE geometry IS NOT NULL").fetchone()[0]

    # Sanity: every mapped-type grain key must be unique per (asset_type, grain_key) on the OWNERSHIP
    # side; a host can still carry the same grain_key twice (coal-mines keeps a separate point per
    # project phase under one gem_mine_id), which legitimately duplicates this asset's rollup across
    # both phase points. Measure that, do not hide it.
    by_type = dict(con.execute(
        "SELECT asset_type, count(*) FROM joined GROUP BY 1 ORDER BY 2 DESC").fetchall())
    distinct_assets = dict(con.execute(
        "SELECT asset_type, count(DISTINCT _grain_key) FROM joined GROUP BY 1").fetchall())
    dup = {t: rows - distinct_assets[t] for t, rows in by_type.items() if rows != distinct_assets[t]}

    unsorted = TMP / "joined_unsorted.parquet"
    con.execute(
        f"COPY (SELECT * EXCLUDE (_grain_key) FROM joined) "
        f"TO {lit(str(unsorted))} (FORMAT parquet, COMPRESSION zstd)"
    )
    run([BIN / "gpio", "sort", "hilbert", "--add-bbox", "--geoparquet-version", "1.1", "--overwrite",
         unsorted, DATA])
    verify_geoparquet(DATA)
    n = con.execute(f"SELECT count(*) FROM read_parquet({lit(str(DATA))})").fetchone()[0]
    assert n == total
    bbox = list(con.execute(
        f"SELECT min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) FROM read_parquet({lit(str(DATA))}) "
        "WHERE bbox IS NOT NULL"
    ).fetchone())
    log(f"joined: {total} rows, {with_geom} with geometry, by type {by_type}, host-side duplicate rows: {dup}")
    cols = describe_parquet(con, DATA)
    for c in cols:
        if c["name"] not in COLUMN_DESC:
            raise SystemExit(f"no description written for joined column {c['name']!r}")
        c["description"] = COLUMN_DESC[c["name"]]
    return {"total": total, "with_geom": with_geom, "by_type": by_type, "dup": dup, "bbox": bbox,
            "columns": cols}


# ---------------------------------------------------------------------------
# 3. Full edge-level tables, plain Parquet, every row of every asset type kept
# ---------------------------------------------------------------------------
# Headers GEM's About sheet defines, quoted (trimmed) under "Entity Information",
# "Organization Identifiers" and "Company Ownership". Columns not listed here are not
# defined by GEM; their description says so.
ENTITY_DEFS = {
    "Entity ID": "Unique identifier assigned by the Global Energy Monitor ownership team.",
    "Entity Type": ("The options follow the definitions in the Beneficial Ownership Data Standard, with "
                     "the most common types being legal entity, state, state body or arrangement."),
    "Name Local": ("Local names also used to refer to the entity that are not the name in the Name "
                    "column, typically the non-English version of the entity name."),
    "Abbreviation": "Any entity name abbreviations known for the entity.",
    "Name Other": "Any other names known to be used, or formerly used, for the entity.",
    "PubliclyListed": "True (1) when the company is publicly listed on a stock exchange.",
    "Home Page": "Link to the entity's webpage.",
    "Registration Country": ("Country of legal registration. If registration is at a subnational level, "
                              "as in the United States, the subdivision is in Registration Subdivision."),
    "Registration Subdivision": "Subnational registration division, where registration is not national.",
    "Headquarters Country": "Country of the entity's headquarters, by country and, where available, subdivision.",
    "Headquarters Subdivision": "Subnational headquarters division, where available.",
    "Gem parents": ("GEM's own computed ultimate parent name(s) for this entity, following the rule GEM "
                     "states: the lowest-level publicly listed company if any; else the highest-level "
                     "state-owned enterprise if any; else the highest-level privately owned company. "
                     "`; `-separated when there is more than one parent branch, each with a `[share%]` "
                     "suffix. See AGENTS.md for the full quoted rule and a tested recipe."),
    "Gem parents IDs": "Entity IDs matching Gem parents, in the same order and format.",
    "Joint Venture": "True when the company is a joint venture.",
    "Entity Status": "Whether an entity is no longer active: dissolved, inactive, or amalgamated into another entity.",
    "Merged Into": "The Entity ID of the entity this one was amalgamated into, where Entity Status says so.",
    "Entity Status Data Source URL": "Link to the source documenting the entity's dissolution or amalgamation.",
}
ORG_ID_NOTE = (
    "An identifier for this entity in an external registry, populated mostly for legal entities. GEM's "
    "About sheet: \"This indicates an ID for an entity and are most commonly available only for legal "
    "entities.\""
)
ORG_ID_COLS = {
    "Global Legal Entity Identifier Index": "Global Legal Entity Identifier Index (GLEIF). " + ORG_ID_NOTE,
    "PermID: Refinitiv Permanent Identifier": "Refinitiv PermID. " + ORG_ID_NOTE,
    "US SEC Central Index Key": "US Securities and Exchange Commission Central Index Key. " + ORG_ID_NOTE,
    "US-EIA": ("IDs assigned by the US Energy Information Administration, as published in Form EIA-860, "
               "for entities that own power-generating projects. " + ORG_ID_NOTE),
    "India - Corporate Identification Number (Ministry of Corporate Affairs)": "Indian corporate registry number. " + ORG_ID_NOTE,
    "Russia - Uniform State Register of Legal Entities of Russian Federation": "Russian tax ID. " + ORG_ID_NOTE,
    "UK Companies House": "British corporate registry number. " + ORG_ID_NOTE,
    "S&P Capital IQ": "Identifier for the entity as used by S&P Capital IQ. " + ORG_ID_NOTE,
    "Brazil - National Registry of Legal Entities (Federal Revenue Service)": "Brazilian corporate registry number. " + ORG_ID_NOTE,
}
OWNERSHIP_DEFS = {
    "Subject Entity ID": "Entity ID of the entity owned by the interested party.",
    "Subject Entity Name": "Name of the entity owned by the interested party.",
    "Interested Party ID": "Entity ID of the entity holding an ownership share of the subject entity.",
    "Interested Party Name": "Name of the entity holding an ownership share of the subject entity.",
    "% Share of Ownership": ("Percent of ownership the interested party holds in the subject entity, 0 to "
                              "100. GEM's note: \"If the percent value is missing it's because it couldn't "
                              "be identified.\""),
    "Data Source URL": "Weblink to the data source documenting this ownership relationship.",
    "Share Imputed?": "Whether GEM sourced this share directly ('known value, not imputed') or estimated it ('imputed value').",
}
ASSET_OWNERSHIP_DEFS = {
    "Asset Type": "Which kind of energy asset this row's owner edge belongs to; 11 values in this release.",
    "Asset ID": "GEM's own ID for the asset's plant, mine, project or terminal (shared across its units).",
    "Asset Unit ID": "GEM's own ID for the asset's unit or phase, where the asset type is tracked at that grain.",
    "Asset Name": "The asset's name, as GEM's asset-level tracker for that asset type names it.",
    "Immediate Owner Entity ID": "Entity ID of the immediate owner of this asset (not walked up to an ultimate parent).",
    "Immediate Owner Entity Name": "Name of the immediate owner of this asset.",
    "% Share of Ownership": "Percent of this asset the immediate owner holds, 0 to 100.",
    "Share Imputed?": "Whether GEM sourced this share directly ('known value, not imputed') or estimated it ('imputed value').",
}


def snake_export(con, sheet: str, path: Path, defs: dict[str, str], not_defined_note: str) -> list[dict]:
    src = RAW_DIR / f"{sheet}.parquet"
    raw_cols = con.execute(f"DESCRIBE SELECT * FROM read_parquet({lit(str(src))})").fetchall()
    names = {}
    for header, *_ in raw_cols:
        s = snake(header)
        if s in names.values():
            raise SystemExit(f"snake() collision on {header!r} building {sheet}")
        names[header] = s
    select = ", ".join(f'"{h}" AS "{names[h]}"' for h, *_ in raw_cols)
    con.execute(
        f"COPY (SELECT {select} FROM read_parquet({lit(str(src))})) "
        f"TO {lit(str(path))} (FORMAT parquet, COMPRESSION zstd)"
    )
    n = con.execute(f"SELECT count(*) FROM read_parquet({lit(str(path))})").fetchone()[0]
    cols = []
    for header, typ, *_ in raw_cols:
        name = names[header]
        kind = {"VARCHAR": "string", "DOUBLE": "float64", "BOOLEAN": "bool", "BIGINT": "int64"}.get(typ, typ.lower())
        if header in defs:
            desc = defs[header].rstrip(".") + "."
        else:
            desc = not_defined_note
        desc += f' Source column: "{header}".'
        cols.append({"name": name, "type": kind, "description": desc})
    log(f"{sheet}: {n} rows, {len(cols)} columns -> {path.name}")
    return cols


def build_full_tables(con) -> dict:
    cols_ao = snake_export(
        con, "Asset_Ownership", ASSET_OWNERSHIP, ASSET_OWNERSHIP_DEFS,
        "GEM's About sheet does not define this column for Asset_Ownership.")
    cols_eo = snake_export(
        con, "Entity_Ownership", ENTITY_OWNERSHIP, OWNERSHIP_DEFS,
        "GEM's About sheet does not define this column.")
    all_defs = {**ENTITY_DEFS, **ORG_ID_COLS}
    cols_e = snake_export(
        con, "All_Entities", ENTITIES, all_defs,
        "GEM's About sheet does not define this column; it is an external-registry identifier column.")
    n_ao = con.execute(f"SELECT count(*) FROM read_parquet({lit(str(ASSET_OWNERSHIP))})").fetchone()[0]
    n_eo = con.execute(f"SELECT count(*) FROM read_parquet({lit(str(ENTITY_OWNERSHIP))})").fetchone()[0]
    n_e = con.execute(f"SELECT count(*) FROM read_parquet({lit(str(ENTITIES))})").fetchone()[0]
    return {
        "asset_ownership": {"path": ASSET_OWNERSHIP, "rows": n_ao, "columns": cols_ao},
        "entity_ownership": {"path": ENTITY_OWNERSHIP, "rows": n_eo, "columns": cols_eo},
        "entities": {"path": ENTITIES, "rows": n_e, "columns": cols_e},
    }


# ---------------------------------------------------------------------------
# 4. PMTiles: one layer, mixed Point and MultiLineString geometry
# ---------------------------------------------------------------------------
TILE_PROPS = [
    "asset_type", "asset_id", "asset_unit_id", "asset_name", "host_collection", "country_area",
    "owner_count", "majority_owner_name", "majority_owner_entity_type", "majority_owner_country",
    "majority_owner_share_pct", "ownership_origin", "state_owned_share_pct", "state_ownership_class",
]
MAX_ZOOM = 10


def build_tiles(con) -> dict:
    tiles_in_unsorted = TMP / "tiles_input_unsorted.parquet"
    con.execute(
        f"COPY (SELECT * FROM read_parquet({lit(str(DATA))}) WHERE geometry IS NOT NULL) "
        f"TO {lit(str(tiles_in_unsorted))} (FORMAT parquet, COMPRESSION zstd)"
    )
    tiles_in = TMP / "tiles_input.parquet"
    run([BIN / "gpio", "sort", "hilbert", "--add-bbox", "--geoparquet-version", "1.1", "--overwrite",
         tiles_in_unsorted, tiles_in])
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        BIN / "tylertoo", "tiles", tiles_in, TILES,
        "--layer-name", ID, "--min-zoom", 0, "--max-zoom", MAX_ZOOM,
        "--no-density-drop",
        "--name", "Global Energy Ownership Tracker: mapped assets",
        "--description", f"{T['tracker_name']}, {T['release']} release, rolled up to one row per mapped asset",
        "--attribution", ATTRIBUTION, "--spill-dir", spill, "--memory-limit", "700MB", "-f",
    ]
    for p in TILE_PROPS:
        cmd += ["--include-property", p]
    run(cmd)
    st = json.loads(run([BIN / "tylertoo", "stats", TILES, "--json"]).stdout)
    shown = " ".join(str(c) for c in cmd)
    shown = shown.replace(str(tiles_in), f"{ID}.parquet (filtered to non-null geometry)")
    shown = shown.replace(str(TILES), f"{ID}.pmtiles").replace(str(BIN) + "/", "").replace(str(spill), "<tmp dir>")
    return {"stats": st, "command": shown}


# ---------------------------------------------------------------------------
# 5. Styles: a full spectral categorical set, since this collection spans every
#    mapped asset type. Checked against every sibling collection's styles before
#    use (see the report); none of these hex values are reused elsewhere.
# ---------------------------------------------------------------------------
SPECTRAL = ["#5e4fa2", "#3288bd", "#66c2a5", "#abdda4", "#fee08b", "#fdae61", "#f46d43", "#d53e4f", "#9e0142"]
# The full 11-class ColorBrewer Spectral ramp (adds #ffffbf, #e6f598 to the 9 anchors above),
# one colour per asset_type now that all 11 tracker asset types reach a host collection.
SPECTRAL11 = ["#9e0142", "#d53e4f", "#f46d43", "#fdae61", "#fee08b", "#ffffbf", "#e6f598",
              "#abdda4", "#66c2a5", "#3288bd", "#5e4fa2"]
STROKE = "#20142e"
NODATA = "#c9c9c9"
ASSET_TYPE_COLORS = [
    ("Coal Plant", SPECTRAL11[0]), ("Oil & Gas Plant", SPECTRAL11[1]),
    ("Natural Gas Transmission Pipeline", SPECTRAL11[2]), ("Bioenergy Plant", SPECTRAL11[3]),
    ("Cement or Concrete Plant", SPECTRAL11[4]), ("Coal Mine", SPECTRAL11[5]),
    ("Oil or NGL Pipeline", SPECTRAL11[6]), ("LNG Terminals", SPECTRAL11[7]),
    ("Chemicals", SPECTRAL11[8]), ("Iron & Steel Plant", SPECTRAL11[9]),
    ("Iron Ore Mine", SPECTRAL11[10]),
]
ENTITY_TYPE_COLORS = [
    ("legal entity", NODATA), ("state", SPECTRAL[8]), ("state body", SPECTRAL[7]),
    ("arrangement", SPECTRAL[5]), ("unknown entity", SPECTRAL[1]), ("person", SPECTRAL[2]),
]
STATE_CLASS_COLORS = [("none", "#e3e3e3"), ("partial", SPECTRAL[5]), ("full", SPECTRAL[8])]
ORIGIN_COLORS = [("domestic", SPECTRAL[1]), ("foreign", SPECTRAL[8]), ("unknown", "#bdbdbd")]

SRC = {ID: {"type": "vector", "url": f"pmtiles://../{TILES.name}", "attribution": ATTRIBUTION}}
LAYER = ID
# Written as all/any of "!=" / "==", not a top-level "match": tests/test_styles.py special-cases a
# layer filter that starts with "match" as if its listed values were an inclusion list for the WHOLE
# layer (it is not, here; True/False differ by branch), which would mis-restrict the legend-population
# check. all/any avoids that and is checked against the full table, as intended.
POINT_FILTER = ["all"] + [["!=", ["get", "host_collection"], h] for h in LINE_HOSTS]
LINE_FILTER = ["any"] + [["==", ["get", "host_collection"], h] for h in LINE_HOSTS]
RADIUS = ["interpolate", ["linear"], ["zoom"], 0, 0.8, 3, 1.3, 6, 2.4, 10, 4.5]
LINE_WIDTH = ["interpolate", ["linear"], ["zoom"], 0, 0.5, 6, 1.0, 10, 2.2]


def match_expr(field, pairs, fallback):
    e = ["match", ["get", field]]
    for v, c in pairs:
        e += [v, c]
    return e + [fallback]


def style_doc(name, layers, description):
    return {"version": 8, "name": name, "metadata": {"description": description}, "sources": SRC,
            "layers": layers}


def circle_and_line(field, pairs, fallback, id_prefix):
    color = match_expr(field, pairs, fallback)
    return [
        {"id": f"{id_prefix}-points", "type": "circle", "source": ID, "source-layer": LAYER,
         "filter": POINT_FILTER,
         "paint": {"circle-color": color, "circle-radius": RADIUS, "circle-opacity": 0.85,
                   "circle-stroke-color": STROKE, "circle-stroke-width": 0.5, "circle-stroke-opacity": 0.6}},
        {"id": f"{id_prefix}-lines", "type": "line", "source": ID, "source-layer": LAYER,
         "filter": LINE_FILTER,
         "paint": {"line-color": color, "line-width": LINE_WIDTH, "line-opacity": 0.85}},
    ]


def check_match(con, field, pairs):
    have = {r[0]: r[1] for r in con.execute(
        f'SELECT "{field}", count(*) FROM read_parquet({lit(str(DATA))}) GROUP BY 1').fetchall()}
    missing = [v for v, _ in pairs if v not in have]
    if missing:
        raise SystemExit(f"style match on {field}: values {missing} absent from the data")
    return have


def build_styles(con) -> list[dict]:
    sdir = COLL / "styles"
    sdir.mkdir(parents=True, exist_ok=True)
    for old in sdir.glob("*.json"):
        old.unlink()
    out = []

    def emit(file, title, description, layers, default=False):
        doc = style_doc(title, layers, description)
        (sdir / file).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        out.append({"file": file, "title": title, "description": description, "default": default})

    check_match(con, "asset_type", ASSET_TYPE_COLORS)
    emit("asset-type.json", "Asset type",
         "Which kind of energy or industrial asset: coal and gas/oil power units, bioenergy units, coal "
         "mines, gas and oil/NGL transmission pipelines (drawn as lines), LNG terminal units, cement, "
         "chemical and iron and steel plants, and iron ore mines.",
         circle_and_line("asset_type", ASSET_TYPE_COLORS, NODATA, "asset-type"), default=True)

    check_match(con, "majority_owner_entity_type", ENTITY_TYPE_COLORS)
    emit("owner-entity-type.json", "Majority owner's entity type",
         "The kind of entity (legal entity, state, state body, arrangement, unknown entity or person) "
         "that holds the largest reported ownership share of each asset.",
         circle_and_line("majority_owner_entity_type", ENTITY_TYPE_COLORS, NODATA, "entity-type"))

    check_match(con, "state_ownership_class", STATE_CLASS_COLORS)
    emit("state-ownership.json", "State ownership",
         "Whether any owner of the asset is a state or state body: none, a partial state share, or fully "
         "state-owned (state_owned_share_pct 100 or more).",
         circle_and_line("state_ownership_class", STATE_CLASS_COLORS, "#e3e3e3", "state"))

    check_match(con, "ownership_origin", ORIGIN_COLORS)
    emit("ownership-origin.json", "Domestic or foreign majority owner",
         "Whether the asset's majority owner's country matches the asset's own country (domestic), "
         "differs (foreign), or either is unknown. A coarse text match; see AGENTS.md.",
         circle_and_line("ownership_origin", ORIGIN_COLORS, "#bdbdbd", "origin"))

    return out


# ---------------------------------------------------------------------------
# 6. Measurements quoted in the prose
# ---------------------------------------------------------------------------
def fmt(n) -> str:
    return f"{n:,}" if isinstance(n, (int, float)) else str(n)


def measure(con, raw: dict, jb: dict, tables: dict) -> dict:
    m: dict = {}
    P = f"read_parquet({lit(str(DATA))})"
    AO = f"read_parquet({lit(str(tables['asset_ownership']['path']))})"
    one = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    allr = lambda sql: con.execute(sql).fetchall()    # noqa: E731

    m["raw"] = raw
    m["total"] = jb["total"]
    m["with_geom"] = jb["with_geom"]
    m["no_geom"] = jb["total"] - jb["with_geom"]
    m["by_type"] = jb["by_type"]
    m["dup"] = jb["dup"]
    m["dup_rows"] = sum(jb["dup"].values())
    m["bbox"] = jb["bbox"]
    m["distinct_assets"] = jb["total"] - m["dup_rows"]

    m["ao_rows"] = tables["asset_ownership"]["rows"]
    m["eo_rows"] = tables["entity_ownership"]["rows"]
    m["ent_rows"] = tables["entities"]["rows"]

    m["by_asset_type_all"] = dict(allr(f'SELECT "asset_type", count(*) FROM {AO} GROUP BY 1 ORDER BY 2 DESC'))

    # Per-type join rate: distinct assets referenced by Asset_Ownership for that type versus how many
    # matched a host collection (the "joined" temp table from build_joined, still live on this connection).
    aop = lit(str(RAW_DIR / "Asset_Ownership.parquet"))
    m["join_rates"] = {}
    for t, _ in ASSET_TYPE_COLORS:
        total = one(
            f'SELECT count(DISTINCT CASE WHEN "Asset Type" IN {UNIT_TYPES!r} THEN "Asset Unit ID" '
            f'ELSE "Asset ID" END) FROM read_parquet({aop}) WHERE "Asset Type" = {lit(t)}')
        matched = one(f'SELECT count(DISTINCT _grain_key) FROM joined WHERE asset_type = {lit(t)}')
        m["join_rates"][t] = (matched, total)
    m["no_geom_by_type"] = dict(allr(f'SELECT asset_type, count(*) FROM {P} WHERE geometry IS NULL GROUP BY 1'))
    m["unmatched_assets"] = {t: tot - mat for t, (mat, tot) in m["join_rates"].items() if tot != mat}
    m["stranded_edge_rows"] = one(f"""
        SELECT count(*) FROM read_parquet({aop}) a
        WHERE NOT EXISTS (
          SELECT 1 FROM joined j WHERE j.asset_type = a."Asset Type"
            AND j._grain_key = CASE WHEN a."Asset Type" IN {UNIT_TYPES!r} THEN a."Asset Unit ID"
                                     ELSE a."Asset ID" END
        )""")

    m["by_entity_type"] = dict(allr(
        f'SELECT majority_owner_entity_type, count(*) FROM {P} GROUP BY 1 ORDER BY 2 DESC'))
    m["by_state_class"] = dict(allr(f'SELECT state_ownership_class, count(*) FROM {P} GROUP BY 1'))
    m["by_origin"] = dict(allr(f'SELECT ownership_origin, count(*) FROM {P} GROUP BY 1 ORDER BY 2 DESC'))
    m["tied"] = one(f'SELECT count(*) FROM {P} WHERE majority_owner_tied')
    m["imputed"] = one(f'SELECT count(*) FROM {P} WHERE any_imputed_share')
    m["multi_owner"] = one(f'SELECT count(*) FROM {P} WHERE owner_count > 1')
    m["owner_count_max"] = one(f'SELECT max(owner_count) FROM {P}')
    m["countries"] = one(f'SELECT count(DISTINCT country_area) FROM {P} WHERE country_area IS NOT NULL')
    m["total_share_not_100"] = one(
        f'SELECT count(*) FROM {P} WHERE total_share_reported_pct IS NOT NULL AND round(total_share_reported_pct) <> 100')
    return m


# ---------------------------------------------------------------------------
# 7. collection.json, README, AGENTS.md
# ---------------------------------------------------------------------------
KEYWORDS = ["ownership", "corporate ownership", "beneficial ownership", "energy ownership",
            "parent company", "state-owned enterprise", "asset ownership", "Global Energy Monitor",
            "Global Energy Ownership Tracker", "energy infrastructure"]

RECIPES = [
    ("Owners with the most coal plant units",
     "Count distinct coal plant units each owner holds any share of, from the joined layer.",
     """SELECT majority_owner_name, majority_owner_entity_id, count(*) AS units
FROM read_parquet('{main}')
WHERE asset_type = 'Coal Plant'
GROUP BY 1, 2
ORDER BY units DESC
LIMIT 10;"""),
    ("Fully state-owned assets by country",
     "Assets whose owners are entirely state or state body, by country.",
     """SELECT country_area, asset_type, count(*) AS assets
FROM read_parquet('{main}')
WHERE state_ownership_class = 'full'
GROUP BY 1, 2
ORDER BY assets DESC
LIMIT 10;"""),
    ("Join back to the host collection for status and capacity",
     "The joined layer deliberately carries no status or capacity; join back to power-plants on "
     "asset_unit_id = gem_unit_phase_id for those.",
     """SELECT o.asset_type, o.majority_owner_name, p.status, p.capacity_mw
FROM read_parquet('{main}') o
JOIN read_parquet('{pp}') p ON o.asset_unit_id = p.gem_unit_phase_id
WHERE o.asset_type = 'Coal Plant' AND o.state_ownership_class = 'full'
ORDER BY p.capacity_mw DESC NULLS LAST
LIMIT 10;"""),
    ("An owner's GEM-computed ultimate parent",
     "entities.parquet carries GEM's own precomputed ultimate parent per entity (see AGENTS.md for the "
     "rule); unnest it rather than walking the chain yourself for the common case.",
     """SELECT entity_id, name, unnest(string_split(gem_parents, '; ')) AS parent,
       unnest(string_split(gem_parents_ids, '; ')) AS parent_id_with_share
FROM read_parquet('{ent}')
WHERE gem_parents IS NOT NULL
LIMIT 10;"""),
    ("Walk the full entity-to-entity ownership chain",
     "entity-ownership.parquet is the raw chain GEM's own parent computation is built from; a recursive "
     "query walks it one link at a time from a sample subject entity.",
     """WITH RECURSIVE chain(subject_entity_id, interested_party_id, depth) AS (
  SELECT subject_entity_id, interested_party_id, 1
  FROM read_parquet('{eo}')
  WHERE subject_entity_id = (SELECT subject_entity_id FROM read_parquet('{eo}') LIMIT 1)
  UNION ALL
  SELECT c.subject_entity_id, e.interested_party_id, c.depth + 1
  FROM chain c JOIN read_parquet('{eo}') e ON c.interested_party_id = e.subject_entity_id
  WHERE c.depth < 10
)
SELECT * FROM chain ORDER BY depth;"""),
    ("Owners tied for the largest reported share",
     "majority_owner_tied flags assets where picking a single majority owner needed a tie-break; inspect "
     "them before trusting majority_owner_name as a true majority.",
     """SELECT asset_type, asset_name, majority_owner_name, majority_owner_share_pct
FROM read_parquet('{main}')
WHERE majority_owner_tied
ORDER BY asset_type
LIMIT 10;"""),
    ("Ownership edges stranded off the map",
     "Edges whose asset_id or asset_unit_id is not in the joined layer at all: GEM's ownership tracker "
     "references the asset, but no host collection has that ID in this release (a release-skew gap for "
     "Oil or NGL Pipeline; see AGENTS.md). They stay in asset-ownership.parquet at full detail.",
     """SELECT a.asset_type, count(*) AS ownership_rows, count(DISTINCT coalesce(a.asset_unit_id, a.asset_id)) AS assets
FROM read_parquet('{ao}') a
WHERE NOT EXISTS (
  SELECT 1 FROM read_parquet('{main}') m
  WHERE m.asset_type = a.asset_type AND m.asset_id = a.asset_id
    AND (m.asset_unit_id = a.asset_unit_id OR (m.asset_unit_id IS NULL AND a.asset_unit_id IS NULL))
)
GROUP BY 1
ORDER BY ownership_rows DESC;"""),
]


def quote(text: str) -> str:
    return "\n".join("> " + ln for ln in text.splitlines() if ln.strip())


GEM_PARENT_RULE = (
    'To aggregate data at a high level, GEM has created a particular definition for the ultimate parent '
    'entities, referred to below as simply the "parent(s)." Within each ownership chain (or branch), GEM '
    "defines a parent following the rules described below:\n\n"
    "- The lowest-level publicly listed company, if any.\n"
    "- If there are no listed companies, then the highest-level state-owned enterprise, if any. That is, "
    "the parent is not assigned to a state or state body if there is a lower-level legal entity.\n"
    "- If there are no listed companies or state-owned enterprises, then the parent is assigned to the "
    "highest-level privately owned company. Natural persons are not assigned as parents, as long as there "
    "is available data on lower-level entities. In certain cases, in which the highest-level owners are "
    "general investors, such as major banks, then we define the parent as the highest-level energy company "
    "in that chain or branch."
)
LICENSE_LINE = (
    "Copyright © Global Energy Monitor. Global Energy Ownership Tracker, November 2026 release. "
    "Distributed under a Creative Commons Attribution 4.0 International Public License."
)


def write_docs(m: dict, tiles: dict, tables: dict, columns: list[dict], styles: list[dict]) -> None:
    rel = T["release"]
    url_main = f"{coll_url(ID)}/{DATA.name}"
    url_ao = f"{coll_url(ID)}/{ASSET_OWNERSHIP.name}"
    url_eo = f"{coll_url(ID)}/{ENTITY_OWNERSHIP.name}"
    url_ent = f"{coll_url(ID)}/{ENTITIES.name}"
    url_pp = f"{coll_url('power-plants')}/power-plants.parquet"
    by_type_txt = ", ".join(f"{t} {fmt(n)}" for t, n in m["by_type"].items())
    unmatched_txt = ", ".join(f"{t} ({fmt(n)} assets)" for t, n in m["unmatched_assets"].items())

    desc = (
        f"The Global Energy Ownership Tracker, {rel} release, has no coordinates of its own: it names "
        "assets by the ID scheme GEM's other trackers use, and owners by a GEM entity ID. GEM's "
        f"[tracker page]({T['tracker_page']}) states that an ownership stake is reported for every "
        "controlling interest, and for a non-controlling interest only once it clears a 5% ownership "
        "threshold; a smaller stake is not recorded. This "
        "collection borrows point or line geometry from the nine collections already in this catalog "
        "that cover its 11 asset types (power-plants, coal-mines, gas-pipelines, lng-terminals, "
        "cement-plants, chemical-plants, iron-steel-plants, iron-ore-mines, oil-ngl-pipelines) and rolls "
        f"GEM's edge-level ownership rows up to {fmt(m['distinct_assets'])} mapped assets "
        f"({fmt(m['total'])} rows; {by_type_txt}), with owner count, majority owner, majority owner "
        "entity type, a state-owned share and a domestic/foreign majority-owner signal per asset. Ten of "
        "the 11 asset types join at 100%; Oil or NGL Pipeline joins at a measured rate below 100% because "
        "this tracker's snapshot is newer than the asset ID renumbering in some of its referenced "
        "pipeline projects. The complete edge-level tables (asset-ownership.parquet, "
        "entity-ownership.parquet, entities.parquet) are republished unchanged, so no ownership row is "
        "lost, including the handful of edges whose asset cannot be found in any host collection. Read "
        "[AGENTS.md](AGENTS.md) before querying: it explains what one row means, the duplicate-row quirk "
        "from coal-mines, and how to trace an owner's ultimate parent."
    )
    write_collection(
        collection_id=ID,
        title=f"Global Energy Ownership Tracker: mapped assets and full ownership tables ({rel})",
        description=desc,
        keywords=KEYWORDS,
        bbox=m["bbox"],
        release_date=T["release_date"],
        row_count=m["total"],
        columns=columns,
        data_path=DATA, data_title=f"Mapped assets with rolled-up ownership, GeoParquet ({rel})",
        pmtiles_path=TILES, pmtiles_title=f"Mapped assets with rolled-up ownership, PMTiles ({rel})",
        styles=styles,
        extra_assets={
            "asset-ownership": {
                "href": f"./{ASSET_OWNERSHIP.name}", "type": "application/vnd.apache.parquet",
                "title": f"Full Asset_Ownership sheet, every asset type, edge level ({rel})",
                "description": ("Every asset-to-immediate-owner ownership edge GEM reports, all 11 asset "
                                 "types, unchanged. One row per edge, not per asset."),
                "roles": ["data"], "file:size": ASSET_OWNERSHIP.stat().st_size,
                "file:checksum": checksum(ASSET_OWNERSHIP), "table:row_count": tables["asset_ownership"]["rows"],
                "table:columns": tables["asset_ownership"]["columns"],
            },
            "entity-ownership": {
                "href": f"./{ENTITY_OWNERSHIP.name}", "type": "application/vnd.apache.parquet",
                "title": f"Full Entity_Ownership sheet, entity-to-entity chain, edge level ({rel})",
                "description": ("Every entity-to-entity ownership edge GEM reports (a subject entity's "
                                 "interested parties), the raw chain behind GEM's own parent computation."),
                "roles": ["data"], "file:size": ENTITY_OWNERSHIP.stat().st_size,
                "file:checksum": checksum(ENTITY_OWNERSHIP), "table:row_count": tables["entity_ownership"]["rows"],
                "table:columns": tables["entity_ownership"]["columns"],
            },
            "entities": {
                "href": f"./{ENTITIES.name}", "type": "application/vnd.apache.parquet",
                "title": f"Full All_Entities sheet, entity master ({rel})",
                "description": ("Every entity GEM's ownership team tracks: name, entity type, country, "
                                 "registry identifiers and GEM's own computed ultimate parent."),
                "roles": ["data"], "file:size": ENTITIES.stat().st_size,
                "file:checksum": checksum(ENTITIES), "table:row_count": tables["entities"]["rows"],
                "table:columns": tables["entities"]["columns"],
            },
        },
    )
    log("wrote collection.json")
    write_agents(m, tiles, tables, url_main, url_ao, url_eo, url_ent, url_pp, unmatched_txt)
    write_readme_file(m, url_main, unmatched_txt)


def write_readme_file(m: dict, url_main: str, unmatched_txt: str) -> None:
    rel = T["release"]
    body = f"""
The Global Energy Ownership Tracker has no coordinates. It names assets by the same ID scheme GEM's other
trackers use, and owners by a GEM entity ID.

GEM's [Global Energy Ownership Tracker]({T['tracker_page']}) maps the ownership chain of an energy asset
from its direct owner up to its ultimate parent: a corporation, an investment firm, or a government. GEM
reports an ownership stake for every controlling interest, and for a non-controlling, minority interest
only once it clears a 5% ownership threshold; a smaller stake goes unrecorded. GEM's tracker page does not
state a geographic scope for this tracker, and it does not say whether its entity IDs are shared with
GEM.Wiki page IDs or with any other ID scheme used elsewhere on GEM's site; treat that as unconfirmed
rather than assume it.

This collection does two things with that:

1. Borrows point or line geometry from the nine collections already in this catalog that cover its 11
   asset types (power-plants, coal-mines, gas-pipelines, lng-terminals, cement-plants, chemical-plants,
   iron-steel-plants, iron-ore-mines, oil-ngl-pipelines), rolls GEM's edge-level ownership rows up to one
   row per asset, and publishes that as a map layer: {fmt(m['total'])} rows ({fmt(m['distinct_assets'])}
   distinct assets; see the duplicate-row note below), {fmt(m['with_geom'])} with geometry.
2. Republishes the tracker's own tables at full edge-level detail and unchanged, so no ownership row is
   lost, including {fmt(m['stranded_edge_rows'])} edge rows whose asset is not in any host collection
   ({unmatched_txt}).

**Collections you can join to.** This tracker's own coverage statement names eleven GEM asset trackers;
every one of them is already published in this catalog, as nine collections (power-plants covers three of
the eleven asset types). This is the join hub of the catalog: join on `asset_unit_id` or `asset_id` (see
Join keys in [AGENTS.md](AGENTS.md)), and `host_collection` on each row names which collection to join to.

| Asset type(s) | Collection |
|---|---|
| Coal Plant, Oil & Gas Plant, Bioenergy Plant | [power-plants](../../energy-transition/power-plants/README.md) |
| Coal Mine | [coal-mines](../../coal/coal-mines/README.md) |
| Natural Gas Transmission Pipeline | [gas-pipelines](../../oil-and-gas/gas-pipelines/README.md) |
| LNG Terminals | [lng-terminals](../../oil-and-gas/lng-terminals/README.md) |
| Cement or Concrete Plant | [cement-plants](../../heavy-industry/cement-plants/README.md) |
| Chemicals | [chemical-plants](../../heavy-industry/chemical-plants/README.md) |
| Iron & Steel Plant | [iron-steel-plants](../../heavy-industry/iron-steel-plants/README.md) |
| Iron Ore Mine | [iron-ore-mines](../../heavy-industry/iron-ore-mines/README.md) |
| Oil or NGL Pipeline | [oil-ngl-pipelines](../../oil-and-gas/oil-ngl-pipelines/README.md) |

The [coal-finance](../coal-finance/README.md) and [gas-finance](../gas-finance/README.md) collections carry
the same GEM entity ID scheme in their owner and parent columns, so they join to this tracker's `entity_id`
too, even though neither one joins to it on an asset ID.

**Ten of the 11 asset types join at 100%.** `Oil or NGL Pipeline` does not: see the join-rate table and the
release-skew note in [AGENTS.md](AGENTS.md).

**A row in the main file is one mapped asset, not one ownership edge.** An asset with several owners has
several rows in `asset-ownership.parquet` but one row here, with `owner_count` and a majority owner rolled
up. Never read `owner_count` or the majority owner fields as if they were per-edge; see
[AGENTS.md](AGENTS.md) for what each rollup column means and its limits.

**coal-mines keeps a separate point per mine project phase under one mine ID.** {fmt(m['dup_rows'])} rows
here repeat one mine's ownership rollup across two phase points, because GEM's ownership tracker has no
phase-level ID for coal mines, only a mine-level one. See AGENTS.md before counting rows as counting assets.

**Two host collections carry line, not point, geometry**: gas-pipelines and oil-ngl-pipelines. Filter on
`host_collection` to tell them apart from the point-geometry hosts.

Style fields: `asset_type` (all 11 tracker types), the majority owner's `majority_owner_entity_type`
({", ".join(f"{t} {fmt(n)}" for t, n in m['by_entity_type'].items())}),
`state_ownership_class` (none {fmt(m['by_state_class'].get('none', 0))}, partial
{fmt(m['by_state_class'].get('partial', 0))}, full {fmt(m['by_state_class'].get('full', 0))}), and
`ownership_origin`, a coarse domestic/foreign signal comparing the majority owner's country to the asset's
own country as plain text (domestic {fmt(m['by_origin'].get('domestic', 0))}, foreign
{fmt(m['by_origin'].get('foreign', 0))}, unknown {fmt(m['by_origin'].get('unknown', 0))}).

The full tables (`asset-ownership.parquet`, `entity-ownership.parquet`, `entities.parquet`) let you trace
an owner's ultimate parent, including for an asset this map does not show. See the "tested queries" in
[AGENTS.md](AGENTS.md).

Tiles carry only the attributes the map styles and popups need; the GeoParquet files have every column.

## More from GEM

- [Global Energy Ownership Tracker]({T['tracker_page']}), GEM's project page for this tracker
- [Finance and Corporates](https://globalenergymonitor.org/finance-and-corporates), GEM's theme page for
  this and the other finance and ownership trackers
- [GEM.Wiki](https://www.gem.wiki/), GEM's per-asset and per-entity wiki pages
- Related GEM trackers: [Private Equity Tracker](https://globalenergymonitor.org/projects/private-equity-tracker),
  [Global Coal Project Finance Tracker](https://globalenergymonitor.org/projects/global-coal-project-finance-tracker),
  [Global Gas Finance Tracker](https://globalenergymonitor.org/projects/global-gas-finance-tracker)
"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(m: dict, tiles: dict, tables: dict, url_main: str, url_ao: str, url_eo: str, url_ent: str,
                  url_pp: str, unmatched_txt: str) -> None:
    rel = T["release"]
    recipe_md = "\n\n".join(
        f"### {i}. {t}\n\n{d}\n\n```sql\n{sql.format(main=url_main, ao=url_ao, eo=url_eo, ent=url_ent, pp=url_pp)}\n```"
        for i, (t, d, sql) in enumerate(RECIPES, 1)
    )
    join_rate_rows = "\n".join(
        f"| {t} | {fmt(mat)} / {fmt(tot)} | {mat / tot:.1%} | {HOST_OF[t]} |"
        for t, (mat, tot) in m["join_rates"].items()
    )
    text = f"""# AGENTS.md: Global Energy Ownership Tracker ({rel})

Guidance for agents and scripts using the `{ID}` collection. Every number is measured from this release's
data at build time. Source: [{T['tracker_name']}]({T['tracker_page']}).

## What this collection is

The Ownership Tracker has no coordinates. It has two parts here:

- **{Path(url_main).name}**, a GeoParquet of **{fmt(m['total'])} mapped assets**, one row per asset, with
  point or line geometry **borrowed** from whichever of this catalog's nine asset collections hosts it
  (`host_collection` says which) and ownership rolled up from GEM's edge-level sheet.
- **{Path(url_ao).name}**, **{Path(url_eo).name}** and **{Path(url_ent).name}**: the tracker's
  `Asset_Ownership`, `Entity_Ownership` and `All_Entities` sheets, republished unchanged, column names in
  snake_case, every row kept. These three are plain Parquet, no geometry.

All 11 of the Asset_Ownership sheet's `Asset Type` values now reach a host collection in this catalog.
Measured join rate per type (distinct assets Asset_Ownership references for that type, versus how many
matched their host's own ID column):

| Asset Type | matched / referenced | rate | host collection |
|---|---|---|---|
{join_rate_rows}

**`Oil or NGL Pipeline` is the one type that does not join at 100%.** This tracker's snapshot of the Global
Oil Infrastructure Tracker is the March 2025 release (GEM's own About sheet says so); the oil-ngl-pipelines
collection here is built from the June 2026 release. In the 14 months between those two releases GEM
renumbered or retired some pipeline projects, so {fmt(m['unmatched_assets'].get('Oil or NGL Pipeline', 0))}
of the {fmt(m['join_rates']['Oil or NGL Pipeline'][1])} project IDs this tracker references no longer exist
in oil-ngl-pipelines. This is a release-skew gap, not a missing collection; recipe 7 finds the stranded
edges. Of the {fmt(m['join_rates']['Oil or NGL Pipeline'][0])} that did match,
{fmt(m['no_geom_by_type'].get('Oil or NGL Pipeline', 0))} have null geometry in oil-ngl-pipelines itself
(no drawn route), the same gap gas-pipelines has for
{fmt(m['no_geom_by_type'].get('Natural Gas Transmission Pipeline', 0))} of its matched pipelines.

{fmt(m['stranded_edge_rows'])} ownership edge rows total ({unmatched_txt}) belong to an asset ID this
catalog cannot find in any host collection. They are **not lost**: they stay in `asset-ownership.parquet`
at full detail, simply absent from the map and from the joined file.

## What one row in the main file means

One row is **one mapped asset**: for Coal Plant, Oil & Gas Plant, Bioenergy Plant and LNG Terminals this is
one GEM unit or terminal unit (`asset_unit_id`); for every other asset type (Coal Mine, Natural Gas
Transmission Pipeline, Cement or Concrete Plant, Chemicals, Iron & Steel Plant, Iron Ore Mine, Oil or NGL
Pipeline), GEM's ownership tracker has no unit-level ID, so it is one GEM mine, plant or pipeline project
(`asset_id`). Ownership columns (`owner_count`, every `majority_owner_*` column, `state_owned_share_pct`, `state_ownership_class`,
`total_share_reported_pct`, `any_imputed_share`) are **rolled up across every immediate-owner edge for that
asset**. Never read them as if they described one owner's edge; join `asset-ownership.parquet` for the
edge-level rows.

**Duplicate-row quirk: coal-mines keeps a separate point per mine project phase under one `GEM Mine ID`.**
GEM's ownership tracker has no phase-level ID for coal mines, only a mine-level `Asset ID`. Where
coal-mines carries more than one point for that mine ID (a separate project phase, each with its own
status), this file repeats the **same** ownership rollup at each of those points, because that rollup is
genuinely the mine's ownership, not any one phase's. This affects {fmt(m['dup_rows'])} of {fmt(m['total'])}
rows (measured at build time, {fmt(m['distinct_assets'])} distinct assets). Count assets with
`count(DISTINCT asset_id)` or `count(DISTINCT asset_unit_id)` filtered to the right asset_type, never
`count(*)`.

{fmt(m['tied'])} rows have `majority_owner_tied = true`: two or more owners tied at the largest reported
share, so `majority_owner_entity_id` only breaks the tie by the lowest Entity ID. {fmt(m['imputed'])} rows
have at least one owner whose share GEM imputed rather than sourced (`any_imputed_share`).
{fmt(m['total_share_not_100'])} rows have `total_share_reported_pct` not equal to 100: do not read a sum
under 100 as "the remaining share is unowned".

## Join keys

| Key | Where | Joins to |
|---|---|---|
| `asset_unit_id` | this file, asset-ownership.parquet | `power-plants.gem_unit_phase_id`, `lng-terminals.unitid` |
| `asset_id` | this file, asset-ownership.parquet | `coal-mines.gem_mine_id`, `gas-pipelines.project_id`, `oil-ngl-pipelines.project_id`, `cement-plants.gem_plant_id`, `chemical-plants.gem_plant_id`, `iron-steel-plants.gem_plant_id`, `iron-ore-mines.gem_asset_id` |
| `majority_owner_entity_id`, `immediate_owner_entity_id`, `interested_party_id`, `subject_entity_id`, `entity_id` | this file, the three full tables | `entities.entity_id` |

## Tracing an owner's ultimate parent

GEM computes an ultimate parent per entity. Quoted verbatim from this release's About sheet:

{quote(GEM_PARENT_RULE)}

That computed answer is already in `entities.parquet` as `gem_parents` / `gem_parents_ids`, populated for
most entities and null for the rest (GEM found no resolvable parent under the rule above). For the raw
chain behind it, or to trace an entity GEM's own computation does not cover, use
`entity-ownership.parquet` (`subject_entity_id` is owned by `interested_party_id`) with a recursive query
(recipe 5).

## Licensing

{T['tracker_name']} is licensed CC BY 4.0 by Global Energy Monitor, quoted verbatim from this release's
About sheet:

{quote(LICENSE_LINE)}

GEM's About sheet also notes: "*Chinese ownership has not been updated since early 2023*."

## Columns

All columns of every file here, with types and descriptions, are in `table:columns` of
[collection.json](collection.json): one block per asset (under `assets.data`), one for each full table
(`assets.asset-ownership`, `assets.entity-ownership`, `assets.entities`). Columns whose description begins
with `Derived.` are not GEM's own: every `majority_owner_*` column, `host_collection`, `owner_count`,
`ownership_origin`, `state_owned_share_pct`, `state_ownership_class`, `total_share_reported_pct`,
`any_imputed_share`, `geometry` and `bbox`.

## Tested DuckDB queries
{recipe_md}

## Map styles

See `catalog/{ID}/styles/`: asset type (default), the majority owner's entity type, state ownership and
domestic/foreign majority owner. Each style has a circle layer (`host_collection` not in
`('gas-pipelines', 'oil-ngl-pipelines')`) and a line layer (`host_collection` in that pair), both coloured
by the same expression, since this file mixes point and line geometry. Tiles carry only:
{', '.join(f'`{p}`' for p in TILE_PROPS)}.

## How this was built

`tools/collections/build_{ID}.py` joins the `Asset_Ownership` sheet of `{T['file']}` to power-plants,
coal-mines, gas-pipelines, lng-terminals, cement-plants, chemical-plants, iron-steel-plants,
iron-ore-mines and oil-ngl-pipelines by `asset_unit_id` or `asset_id` (measured join rate per type is the
table above), rolls ownership up per asset with DuckDB window functions, sorts by Hilbert curve with
`gpio sort hilbert --add-bbox --geoparquet-version 1.1` (zstd), and tiles the rows with non-null geometry
with:

```
{tiles['command']}
```

Release mirrored: {rel} (GEM file created {T['release_date']}). Build order: power-plants, coal-mines,
gas-pipelines, lng-terminals, cement-plants, chemical-plants, iron-steel-plants, iron-ore-mines and
oil-ngl-pipelines must already be built; this builder reads their published GeoParquet.
"""
    (COLL / "AGENTS.md").write_text(text)
    log("wrote AGENTS.md")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def thumbnail() -> None:
    subprocess.run([sys.executable, str(ROOT / "tools" / "thumbnail.py"), ID,
                    "--window=-160,-55,178,72", "--size", "2.2"], check=True)


def patch_collection_json(m: dict, styles: list[dict]) -> None:
    """What write_collection cannot express: descriptions for the primary data, pmtiles and thumbnail
    assets (rashid PTL-AST-010). The secondary tables already get a description via extra_assets."""
    path = COLL / "collection.json"
    c = json.loads(path.read_text())
    a = c["assets"]
    default_title = next(s["title"] for s in styles if s["default"])
    a["data"]["description"] = (
        f"GeoParquet 1.1, one row per mapped asset ({fmt(m['total'])} rows, {fmt(m['distinct_assets'])} "
        f"distinct assets: {fmt(m['dup_rows'])} rows repeat a coal-mines asset's ownership rollup across "
        "that mine's separate project-phase points, so count assets with count(DISTINCT ...), never "
        f"count(*); see AGENTS.md), {fmt(m['with_geom'])} with geometry. Geometry is borrowed, unchanged, "
        "from whichever host collection the asset belongs to (`host_collection` says which); this file "
        "mixes Point and MultiLineString geometry. Ownership (owner count, majority owner, state-owned "
        "share) is rolled up here from the tracker's edge-level Asset_Ownership sheet, republished in "
        "full, unrolled, as asset-ownership.parquet."
    )
    a["pmtiles"]["description"] = (
        f"Vector tiles, one layer `{ID}`, zoom 0 to {MAX_ZOOM}, holding only the "
        f"{fmt(m['with_geom'])} mapped assets that have geometry ({fmt(m['no_geom'])} rows of the "
        f"{fmt(m['total'])} in the GeoParquet have none and are absent from the tiles). Carries a subset "
        "of columns for styling and popups; query the GeoParquet for the rest."
    )
    if "thumbnail" in a:
        a["thumbnail"]["description"] = f'Preview image rendered from the default style, "{default_title}".'
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def main() -> int:
    require_dependencies()
    for d in (TMP, OUT, COLL):
        d.mkdir(parents=True, exist_ok=True)
    con = connect()

    raw = sheet_counts(con)
    jb = build_joined(con)
    tables = build_full_tables(con)
    tiles = build_tiles(con)
    styles = build_styles(con)
    m = measure(con, raw, jb, tables)

    (COLL / "thumbnail.png").unlink(missing_ok=True)
    write_docs(m, tiles, tables, jb["columns"], styles)
    thumbnail()
    write_docs(m, tiles, tables, jb["columns"], styles)
    patch_collection_json(m, styles)
    shutil.rmtree(TMP, ignore_errors=True)

    print("\n=== energy-ownership report ===")
    print(f"raw sheets: {raw}")
    print(f"joined rows: {jb['total']} ({jb['by_type']}); with geometry: {jb['with_geom']}; "
          f"host-side duplicate rows: {jb['dup']}")
    print(f"parquet {DATA.stat().st_size:,} B")
    print(f"asset-ownership {ASSET_OWNERSHIP.stat().st_size:,} B ({tables['asset_ownership']['rows']} rows)")
    print(f"entity-ownership {ENTITY_OWNERSHIP.stat().st_size:,} B ({tables['entity_ownership']['rows']} rows)")
    print(f"entities {ENTITIES.stat().st_size:,} B ({tables['entities']['rows']} rows)")
    print(f"pmtiles {TILES.stat().st_size:,} B")
    print("styles:", [s["file"] for s in styles])
    return 0


if __name__ == "__main__":
    sys.exit(main())
