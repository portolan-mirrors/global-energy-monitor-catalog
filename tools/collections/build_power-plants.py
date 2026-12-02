#!/usr/bin/env python3
"""Build the `power-plants` collection (GEM Global Integrated Power Tracker).

One rerunnable script. From staging/raw/ (made by tools/extract_raw.py) it
regenerates everything this collection publishes:

  staging/publish/power-plants/power-plants.parquet   GeoParquet 1.1
  staging/publish/power-plants/power-plants.pmtiles   tylertoo tiles
  catalog/power-plants/{collection.json,README.md,AGENTS.md,thumbnail.png}
  catalog/power-plants/styles/*.json

Run from anywhere with the project venv on PATH (needs gpio, tylertoo, duckdb):

    python tools/collections/build_power-plants.py

Temp files go to staging/tmp/power-plants/ and are deleted at the end.
Every number written into prose is computed here from the built data.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gemcommon import catalog_dir, coll_url, publish_dir  # noqa: E402
from gemcommon import (ownership_dir, CATALOG, GEM_LICENSE_PAGE, LICENSE_URL, PUBLIC_BASE,  # noqa: E402
                       PUBLISH, RAW, ROOT, citation, snake, theme, tracker,
                       write_collection, write_readme)

CID = "power-plants"
TRK = tracker(CID)
RAWDIR = RAW / Path(TRK["file"]).stem.replace(" ", "_")
SRC = RAWDIR / "Power_facilities.parquet"
ABOUT = RAWDIR / "About.parquet"
TMP = ROOT / "staging" / "tmp" / CID
OUT = publish_dir(CID)
CDIR = catalog_dir(CID)
PARQUET = OUT / "power-plants.parquet"
PMTILES = OUT / "power-plants.pmtiles"
BIN = Path(sys.executable).parent
URL = f"{coll_url(CID)}/power-plants.parquet"
YEAR_COLS = ("Start year", "Retired year", "Unit conversion year")
TYPES = ["coal", "oil/gas", "utility-scale solar", "wind", "hydropower", "nuclear",
         "bioenergy", "geothermal"]


def exe(name: str) -> str:
    return str(BIN / name) if (BIN / name).exists() else (shutil.which(name) or name)


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, text=True, capture_output=True)


def q1(con, sql):
    return con.sql(sql).fetchone()[0]


# --------------------------------------------------------------------------
# 1. GeoParquet
# --------------------------------------------------------------------------
def build_parquet(con) -> None:
    headers = [r[0] for r in con.sql(f"describe select * from '{SRC}'").fetchall()]
    for c in YEAR_COLS:  # whole-number years stored as float; cast must not round
        assert q1(con, f'select count(*) from \'{SRC}\' where "{c}" % 1 <> 0') == 0, c
    cols = []
    for h in headers:
        if h in ("Latitude", "Longitude"):
            continue
        cols.append(f'cast("{h}" as integer) as {snake(h)}' if h in YEAR_COLS
                    else f'"{h}" as {snake(h)}')
    ids = "coalesce(\"Other IDs (location)\", '') || ',' || coalesce(\"Other IDs (unit/phase)\", '')"
    cols += [
        f"regexp_matches({ids}, '(^|,)\\s*TZ:') as transitionzero_sourced",
        f"regexp_matches({ids}, '(^|,)\\s*WKSL:') as wikisolar_sourced",
    ]
    con.sql("install spatial; load spatial")
    OUT.mkdir(parents=True, exist_ok=True)
    for name, extra in (("pub", ""),
                        ("tile", ", case when \"Data Center PPA\" = 'yes' then 1 else 0 end as tile_dc_ppa")):
        raw = TMP / f"{name}_raw.parquet"
        con.sql(f"""copy (select {', '.join(cols)}{extra},
                    st_point("Longitude", "Latitude") as geometry from '{SRC}')
                    to '{raw}' (format parquet, compression zstd)""")
        run([exe("gpio"), "sort", "hilbert", "--add-bbox", "--geoparquet-version", "1.1",
             "--overwrite", raw, TMP / f"{name}.parquet"])
        raw.unlink()
    shutil.copy(TMP / "pub.parquet", PARQUET)


# --------------------------------------------------------------------------
# 2. PMTiles (tylertoo)
# --------------------------------------------------------------------------
TILE_PROPS = ["type", "status", "capacity_mw", "start_year", "technology",
              "plant_project_name", "unit_phase_name", "country_area",
              "location_accuracy", "data_center_ppa", "gem_location_id",
              "gem_unit_phase_id", "tile_dc_ppa"]
MAX_ZOOM = 10
DROP_RATE = "1.3"  # lower keeps more points at z0-z5 (1.9 left a few hundred at z0)
TYLERTOO_ARGS = ["--layer-name", CID, "--max-zoom", MAX_ZOOM, "--drop-rate", DROP_RATE,
                 "--memory-limit", "700MB", "--sort-key", "capacity_mw",
                 "--sort-direction", "desc", "--entry-zoom", "tile_dc_ppa:1=2"]


def tylertoo_cmd() -> list:
    (TMP / "spill").mkdir(parents=True, exist_ok=True)
    cmd = [exe("tylertoo"), "tiles", TMP / "tile.parquet", PMTILES, *TYLERTOO_ARGS,
           "--spill-dir", TMP / "spill"]
    for p in TILE_PROPS:
        cmd += ["--include-property", p]
    cmd += ["--name", "Global Integrated Power Tracker, " + TRK["release"],
            "--description", "Power plant units and phases of eight fuel types, one point each.",
            "--attribution", "Global Energy Monitor, CC BY 4.0", "-f"]
    return cmd


def build_pmtiles() -> dict:
    run(tylertoo_cmd())
    stats = json.loads(run([exe("tylertoo"), "stats", PMTILES, "--json"]).stdout)
    return {z["z"]: z for z in stats["per_zoom"]}


def tylertoo_doc_command() -> str:
    parts = ["tylertoo tiles tile-input.parquet power-plants.pmtiles"]
    parts += [f"--layer-name {CID}", f"--max-zoom {MAX_ZOOM}", f"--drop-rate {DROP_RATE}",
              "--memory-limit 700MB", "--sort-key capacity_mw", "--sort-direction desc",
              "--entry-zoom tile_dc_ppa:1=2", "--spill-dir ./spill"]
    parts += [f"--include-property {p}" for p in TILE_PROPS]
    return " \\\n  ".join(parts) + " -f"


# --------------------------------------------------------------------------
# 3. Column dictionary (GEM's own About sheet) -> table:columns
# --------------------------------------------------------------------------
def gem_dictionary() -> dict[str, tuple[str, str]]:
    """GEM header -> (units, definition), from the About sheet's Columns block."""
    rows = duckdb.connect().sql(f"select * from '{ABOUT}'").fetchall()
    start = next(i for i, r in enumerate(rows) if r[0] == "Columns")
    out = {}
    for r in rows[start + 2:]:
        if r[0] is None:
            break
        out[r[0].strip()] = ((r[1] or "").strip(), (r[2] or "").strip())
    return out


DERIVED = {
    "transitionzero_sourced": (
        "Derived. True when the record's Other IDs (location) or Other IDs (unit/phase) "
        "holds a TransitionZero ID (the text TZ:). GEM states that such records were "
        "partially or fully sourced from the TransitionZero Solar Asset Mapper, August 2025, "
        "distributed under CC BY-NC 4.0. Not a GEM column. Source columns: "
        '"Other IDs (location)", "Other IDs (unit/phase)".'),
    "wikisolar_sourced": (
        "Derived. True when the record's Other IDs (location) or Other IDs (unit/phase) "
        "holds a wiki-solar ID (the text WKSL:). GEM states that such records were partially "
        "or fully sourced from the wiki-solar.org April 2023 proprietary dataset. Not a GEM "
        'column. Source columns: "Other IDs (location)", "Other IDs (unit/phase)".'),
    "geometry": (
        "Derived. Point geometry in WGS84 longitude/latitude (OGC:CRS84), WKB encoded, built "
        'from GEM\'s coordinates without change or rounding. Source columns: "Longitude", '
        '"Latitude".'),
    "bbox": (
        "Derived. Bounding box covering column of the point geometry (xmin, ymin, xmax, ymax), "
        "for spatial filter pushdown. Not a GEM column."),
}


def column_docs(con) -> tuple[list[dict], list[str]]:
    dic = gem_dictionary()
    schema = pq.read_schema(PARQUET)
    by_snake = {snake(h): h for h in dic}
    cols, undocumented = [], []
    for f in schema:
        if f.name in DERIVED:
            desc = DERIVED[f.name]
        else:
            h = by_snake.get(f.name)
            if h is None:
                raise SystemExit(f"column {f.name} has no GEM dictionary entry")
            units, definition = dic[h]
            definition = " ".join(definition.split())
            # GEM's sheet points at its own row numbers ("see rows 117-126");
            # those rows are not in this catalog, so list the values instead.
            if re.search(r"\b[Ss]ee rows? \d", definition):
                definition = re.sub(r";?\s*[Ss]ee rows? [\d\u2013-]+( below)?( for description( of \w+)?)?\.?", "", definition).strip()
                top = con.execute(
                    f'SELECT "{f.name}", count(*) FROM read_parquet(?) WHERE "{f.name}" IS NOT NULL '
                    "GROUP BY 1 ORDER BY 2 DESC LIMIT 25", [str(PARQUET)]).fetchall()
                vals = ", ".join(f"`{v}`" for v, _ in top)
                more = q1(con, f'select count(distinct "{f.name}") from \'{PARQUET}\'') > len(top)
                definition = (definition.rstrip(".") + ". " if definition else "") + \
                    f"Values in this release{' (most common first, top 25)' if more else ''}: {vals}"
            desc = definition.rstrip(".") + "."
            if units:
                desc += f" Units: {units}."
            if f.name in ("start_year", "retired_year", "unit_conversion_year"):
                desc += " Stored as an integer; GEM stores whole-number years."
            desc += f' Source column: "{h}".'
        if f.name != "geometry" and q1(con, f'select count("{f.name}") from \'{PARQUET}\'') == 0:
            undocumented.append(f.name)
            desc += " Empty in this release: every value is null."
        cols.append({"name": f.name, "description": desc, "type": str(f.type)})
    return cols, undocumented


# --------------------------------------------------------------------------
# 4. Styles
# --------------------------------------------------------------------------
FUEL_COLOURS = {
    "coal": "#3d3d3d", "oil/gas": "#e8743b", "utility-scale solar": "#f2c230",
    "wind": "#4aa3df", "hydropower": "#1f5fbf", "nuclear": "#9b59b6",
    "bioenergy": "#4caf50", "geothermal": "#c0392b",
}
STATUS_COLOURS = {
    "operating": "#2e9e5b", "construction": "#1f77b4", "pre-construction": "#6baed6",
    "announced": "#9ecae1", "mothballed": "#b08a3e", "shelved": "#d98e2b",
    "shelved - inferred 2 y": "#e8b878", "retired": "#7f7f7f", "cancelled": "#c0392b",
    "cancelled - inferred 4 y": "#e39a92",
}
CAP_STEPS = [(10, "#fdd49e"), (50, "#fdbb84"), (200, "#fc8d59"), (1000, "#d7301f")]
CAP_BASE = "#fef0d9"
ERA_STEPS = [(1960, "#9ecae1"), (1980, "#6baed6"), (2000, "#4292c6"),
             (2010, "#2171b5"), (2020, "#08306b"), (2027, "#f2a900")]
ERA_BASE = "#c6dbef"
ACCURACY_COLOURS = {"exact": "#2e9e5b", "approximate": "#e8743b", "Approximate": "#8e1b1b"}


def match_expr(field: str, colours: dict, fallback: str = "#e6e2da") -> list:
    out: list = ["match", ["get", field]]
    for k, c in colours.items():
        out += [k, c]
    return out + [fallback]


def step_expr(field: str, base: str, steps: list) -> list:
    out: list = ["step", ["get", field], base]
    for edge, c in steps:
        out += [edge, c]
    return out


def radius(scale: float = 1.0, lo: float = 1.0, hi: float = 5.0) -> list:
    """Zoom-interpolated radius that also grows with capacity."""
    def by_cap(k):
        return ["interpolate", ["linear"], ["get", "capacity_mw"],
                0, round(lo * k * scale, 2), 1000, round(hi * k * scale, 2)]
    return ["interpolate", ["linear"], ["zoom"],
            1, by_cap(0.45), 5, by_cap(0.8), 8, by_cap(1.3), 12, by_cap(2.2)]


def circle_layer(layer_id: str, colour, *, scale=1.0, opacity=0.85, flt=None,
                 stroke="#ffffff") -> dict:
    layer = {
        "id": layer_id, "type": "circle", "source": CID, "source-layer": CID,
        "layout": {"circle-sort-key": ["*", -1, ["coalesce", ["get", "capacity_mw"], 0]]},
        "paint": {
            "circle-color": colour,
            "circle-radius": radius(scale),
            "circle-opacity": opacity,
            "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 3, 0, 8, 0.4, 12, 0.8],
            "circle-stroke-color": stroke,
            "circle-stroke-opacity": 0.7,
        },
    }
    if flt:
        layer["filter"] = flt
    return layer


def style_doc(name: str, layers: list[dict]) -> dict:
    return {
        "version": 8, "name": name,
        "sources": {CID: {"type": "vector", "url": f"pmtiles://../{PMTILES.name}",
                          "attribution": "Global Energy Monitor, CC BY 4.0"}},
        "layers": layers,
    }


def build_styles() -> list[dict]:
    sdir = CDIR / "styles"
    shutil.rmtree(sdir, ignore_errors=True)
    sdir.mkdir(parents=True)
    specs = []

    def add(file, title, desc, layers, default=False):
        (sdir / file).write_text(json.dumps(style_doc(title, layers), indent=2) + "\n")
        specs.append({"file": file, "title": title, "description": desc, "default": default})

    add("fuel-type.json", "Power plants by fuel type",
        "Each unit or phase coloured by its GEM power technology group, from coal and "
        "gas to solar, wind, hydro, nuclear, bioenergy and geothermal.",
        [circle_layer("units-by-fuel", match_expr("type", FUEL_COLOURS))], default=True)
    add("status.json", "Power plants by project status",
        "Operating, under construction, planned, shelved, cancelled and retired units, "
        "using GEM's ten status values including the inferred shelved and cancelled ones.",
        [circle_layer("units-by-status", match_expr("status", STATUS_COLOURS))])
    add("capacity-class.json", "Power plants by capacity class",
        "Units shaded by nameplate capacity in megawatts, from under 10 MW to 1,000 MW "
        "and above, so the large stations stand out.",
        [circle_layer("units-by-capacity", step_expr("capacity_mw", CAP_BASE, CAP_STEPS))])
    add("commissioning-era.json", "Power plants by start year",
        "Units shaded by the year they were or will be commissioned, in bands from before "
        "1960 to 2027 and later; units with no start year are grey.",
        [circle_layer("units-no-start-year", "#b0b0b0", scale=0.8, opacity=0.5,
                      flt=["!", ["has", "start_year"]]),
         circle_layer("units-by-start-year",
                      step_expr("start_year", ERA_BASE, ERA_STEPS),
                      flt=["has", "start_year"])])
    add("data-center-ppa.json", "Plants with a data center power purchase agreement",
        "Nuclear and geothermal units that GEM flags as connected to a data center "
        "through a PPA, drawn large over all other units in pale grey.",
        [circle_layer("units-background", "#c8c8c8", scale=0.7, opacity=0.45,
                      stroke="#c8c8c8"),
         circle_layer("units-data-center-ppa",
                      match_expr("type", {"nuclear": "#9b59b6", "geothermal": "#c0392b"}),
                      scale=3.0, opacity=0.95, stroke="#222222",
                      flt=["match", ["get", "data_center_ppa"], ["yes"], True, False])])
    add("location-accuracy.json", "Power plants by location accuracy",
        "Whether GEM located each unit exactly on a map or only approximately by the "
        "nearest city, with GEM's capitalised \"Approximate\" spelling shown as its own class.",
        [circle_layer("units-by-accuracy", match_expr("location_accuracy", ACCURACY_COLOURS))])
    return specs


# --------------------------------------------------------------------------
# 5. Facts measured from the built data (every number in the prose)
# --------------------------------------------------------------------------
def measure(con) -> dict:
    P = f"'{PARQUET}'"
    m = {}
    m["rows"] = q1(con, f"select count(*) from {P}")
    m["units"] = q1(con, f"select count(distinct gem_unit_phase_id) from {P}")
    m["locations"] = q1(con, f"select count(distinct gem_location_id) from {P}")
    m["countries"] = q1(con, f"select count(distinct country_area) from {P}")
    m["operating"] = q1(con, f"select count(*) from {P} where status = 'operating'")
    m["tz"] = q1(con, f"select count(*) from {P} where transitionzero_sourced")
    m["wk"] = q1(con, f"select count(*) from {P} where wikisolar_sourced")
    m["both"] = q1(con, f"select count(*) from {P} where transitionzero_sourced and wikisolar_sourced")
    m["either"] = q1(con, f"select count(*) from {P} where transitionzero_sourced or wikisolar_sourced")
    m["clean"] = m["rows"] - m["either"]
    m["tz_types"] = dict(con.sql(f"select type, count(*) from {P} where transitionzero_sourced group by 1").fetchall())
    m["dc"] = q1(con, f"select count(*) from {P} where data_center_ppa = 'yes'")
    m["dc_types"] = dict(con.sql(f"select type, count(*) from {P} where data_center_ppa = 'yes' group by 1").fetchall())
    m["approx"] = q1(con, f"select count(*) from {P} where lower(location_accuracy) = 'approximate'")
    m["approx_cap"] = q1(con, f"select count(*) from {P} where location_accuracy = 'Approximate'")
    m["exact"] = q1(con, f"select count(*) from {P} where location_accuracy = 'exact'")
    m["by_type"] = con.sql(f"select type, count(*) n from {P} group by 1 order by 2 desc").fetchall()
    m["null_start"] = q1(con, f"select count(*) from {P} where start_year is null")
    m["zero_cap"] = q1(con, f"select count(*) from {P} where capacity_mw = 0")
    m["owner_rows"] = q1(con, f"select count(*) from {P} where owner_s_gem_entity_id is not null")
    m["parent_rows"] = q1(con, f"select count(*) from {P} where parent_s_gem_entity_id is not null")
    m["dup_xy"] = q1(con, f"select count(*) from (select bbox.xmin, bbox.ymin from {P} group by 1, 2 having count(*) > 1)")
    m["bbox"] = [float(v) for v in con.sql(
        f"select min(bbox.xmin), min(bbox.ymin), max(bbox.xmax), max(bbox.ymax) from {P}").fetchone()]
    m["mw_operating"] = q1(con, f"select round(sum(capacity_mw)) from {P} where status = 'operating'")
    m["start_min"], m["start_max"] = con.sql(f"select min(start_year), max(start_year) from {P}").fetchone()
    # ownership-join facts
    ent = ownership_dir()
    ao, ae = ent / "Asset_Ownership.parquet", ent / "All_Entities.parquet"
    m["geot_units"] = q1(con, f"""select count(distinct p.gem_unit_phase_id) from {P} p
        join '{ao}' a on a."Asset Unit ID" = p.gem_unit_phase_id""")
    m["geot_by_type"] = dict(con.sql(f"""select p.type, count(distinct p.gem_unit_phase_id) from {P} p
        join '{ao}' a on a."Asset Unit ID" = p.gem_unit_phase_id group by 1""").fetchall())
    m["entities"] = q1(con, f"""select count(*) from (select distinct unnest(regexp_extract_all(
        coalesce(owner_s_gem_entity_id,'') || ';' || coalesce(parent_s_gem_entity_id,''), 'E[0-9]{{12}}')) i
        from {P})""")
    m["entities_found"] = q1(con, f"""select count(*) from (select distinct unnest(regexp_extract_all(
        coalesce(owner_s_gem_entity_id,'') || ';' || coalesce(parent_s_gem_entity_id,''), 'E[0-9]{{12}}')) i
        from {P}) where i in (select "Entity ID" from '{ae}')""")
    return m


def fmt(n) -> str:
    return f"{n:,}"


# --------------------------------------------------------------------------
# 6. Licensing wording, quoted from GEM's own workbooks
# --------------------------------------------------------------------------
def gem_notices() -> dict[str, str]:
    con = duckdb.connect()
    about = [r[0] for r in con.sql(f"select * from '{ABOUT}'").fetchall() if r[0]]
    tz = next(t for t in about if "TZ ID" in t)
    cc = next(t for t in about if t.startswith("Copyright") and "Creative Commons" in t)
    solar = RAW / "Global-Solar-Power-Tracker-February-2026" / "About.parquet"
    wk = next(r[0] for r in con.sql(f"select * from '{solar}'").fetchall()
              if r[0] and "WKSL" in r[0])
    return {"cc": cc.strip(), "tz": tz.strip(), "wk": wk.strip()}


def quote(text: str) -> str:
    return "\n".join("> " + ln for ln in text.splitlines() if ln.strip())


# --------------------------------------------------------------------------
# 7. SQL recipes (run locally by main() before the docs are written)
# --------------------------------------------------------------------------
RECIPES = [
    ("Operating capacity by fuel type",
     "Sum nameplate capacity of operating units by GEM technology group.",
     f"""SELECT type, count(*) AS units, round(sum(capacity_mw)) AS operating_mw
FROM read_parquet('{URL}')
WHERE status = 'operating'
GROUP BY type
ORDER BY operating_mw DESC;"""),
    ("Units inside a bounding box (Iberia)",
     "Filter on the `bbox` covering column so DuckDB can skip row groups, with no spatial extension needed.",
     f"""SELECT type, status, count(*) AS units, round(sum(capacity_mw)) AS mw
FROM read_parquet('{URL}')
WHERE bbox.xmin >= -10 AND bbox.xmax <= 4
  AND bbox.ymin >= 36 AND bbox.ymax <= 44
GROUP BY type, status
ORDER BY mw DESC
LIMIT 10;"""),
    ("Exclude TransitionZero and wiki-solar sourced rows",
     "Drop every row GEM flags as partly sourced from the two third-party datasets, "
     "using the derived boolean columns.",
     f"""SELECT type, count(*) AS units
FROM read_parquet('{URL}')
WHERE NOT transitionzero_sourced AND NOT wikisolar_sourced
GROUP BY type
ORDER BY units DESC;"""),
    ("Plants rather than units",
     "One row is a unit or phase. Roll up to the plant location with `gem_location_id`.",
     f"""SELECT gem_location_id,
       any_value(plant_project_name) AS plant,
       any_value(country_area) AS country,
       count(*) AS units,
       sum(capacity_mw) AS total_mw
FROM read_parquet('{URL}')
WHERE status = 'operating' AND type = 'nuclear'
GROUP BY gem_location_id
ORDER BY total_mw DESC
LIMIT 10;"""),
    ("Units with a data center PPA",
     "GEM's `Data Center PPA` flag is populated only for nuclear and geothermal units.",
     f"""SELECT type, country_area, plant_project_name, unit_phase_name, status, capacity_mw
FROM read_parquet('{URL}')
WHERE data_center_ppa = 'yes'
ORDER BY capacity_mw DESC
LIMIT 10;"""),
    ("Largest parent companies by operating capacity",
     "Parent names and IDs are `; `-separated lists in matching order, each with a `[share%]` suffix. "
     "Unnest both together and weight capacity by the ownership share.",
     f"""WITH p AS (
  SELECT capacity_mw,
         unnest(string_split(parent_s_gem_entity_id, '; ')) AS id_part,
         unnest(string_split(parent_s, '; ')) AS name_part
  FROM read_parquet('{URL}')
  WHERE status = 'operating' AND parent_s_gem_entity_id IS NOT NULL
)
SELECT regexp_extract(id_part, '(E[0-9]+)', 1) AS parent_entity_id,
       regexp_replace(name_part, '\\s*\\[[^]]*\\]$', '') AS parent,
       round(sum(capacity_mw * coalesce(try_cast(regexp_extract(id_part, '\\[([0-9.]+)%\\]', 1) AS DOUBLE), 100) / 100)) AS attributable_mw
FROM p
GROUP BY 1, 2
ORDER BY attributable_mw DESC
LIMIT 10;"""),
]


def test_recipes() -> list[tuple[str, int]]:
    con = duckdb.connect()
    results = []
    for title, _, sql in RECIPES:
        local = sql.replace(URL, (PARQUET).as_posix())
        rows = con.sql(local).fetchall()
        if not rows:
            raise SystemExit(f"recipe returned no rows: {title}")
        results.append((title, len(rows)))
        print(f"recipe ok ({len(rows)} rows): {title}")
    return results


# --------------------------------------------------------------------------
# 8. Prose: collection description, AGENTS.md, README body
# --------------------------------------------------------------------------
def collection_description(m: dict) -> str:
    return (
        f"Every power plant unit or phase in Global Energy Monitor's Global Integrated Power "
        f"Tracker, {TRK['release']} release: {fmt(m['rows'])} rows at {fmt(m['locations'])} "
        f"locations in {m['countries']} countries and areas, across coal, oil/gas, utility-scale "
        f"solar, wind, hydropower, nuclear, bioenergy and geothermal. Each row carries GEM's "
        f"status, nameplate capacity in MW, start year, technology, owners, parents and the GEM "
        f"location and unit IDs that join to GEM's other trackers and the Global Energy Ownership "
        f"Tracker. One point per row, in WGS84.\n\n"
        f"GEM's Global Integrated Power Tracker merges its single-fuel power trackers (coal, oil "
        f"and gas, utility-scale solar, wind, hydropower, nuclear, bioenergy and geothermal) into "
        f"one release on the same columns across fuels. GEM states no single capacity-inclusion "
        f"threshold for this combined release; each single-fuel tracker states its own threshold "
        f"on its own tracker page, and a row here carries whichever threshold applied to it there. "
        f"GEM's Global Coal Plant Tracker is not mirrored as its own collection in this catalog: "
        f"every coal unit it covers is already a row in this table.\n\n"
        f"License: CC BY 4.0 from GEM, with a caveat GEM states itself: solar rows with a "
        f"TransitionZero ID were partly sourced under CC BY-NC 4.0, and rows with a wiki-solar "
        f"ID from a proprietary dataset. They are flagged per row (`transitionzero_sourced`, "
        f"`wikisolar_sourced`) so commercial users can exclude them.\n\n"
        f"Read the [agent guide](AGENTS.md) before querying: it explains the unit-versus-plant "
        f"grain, the join keys and how to filter on those flags. Pick a map style in the data browser "
        f"to colour by fuel, status, capacity, start year, data center PPA or location accuracy."
    )


def agents_md(m: dict, recipes: list[tuple[str, int]], notices: dict, undecoded: list[str]) -> str:
    n = notices
    types = ", ".join(f"`{t}` ({fmt(c)})" for t, c in m["by_type"])
    geot = ", ".join(f"{t} {fmt(c)}" for t, c in sorted(m["geot_by_type"].items()))
    dc = ", ".join(f"{t} {c}" for t, c in m["dc_types"].items())
    tzt = ", ".join(f"{t} {fmt(c)}" for t, c in m["tz_types"].items())
    recipe_md = "\n\n".join(f"### {i}. {t}\n\n{d}\n\n```sql\n{sql}\n```"
                            for i, (t, d, sql) in enumerate(RECIPES, 1))
    return f"""# AGENTS.md: Global Integrated Power Tracker ({TRK['release']})

Guidance for AI agents and automated clients using the `power-plants` collection.
Every claim here is quoted from GEM or measured from the published file when this
page was built. Public root: {PUBLIC_BASE}/

## What a row is

One row is one **unit or phase** of a power plant or project, not one plant:
{fmt(m['rows'])} rows, {fmt(m['units'])} distinct `gem_unit_phase_id`, at
{fmt(m['locations'])} distinct `gem_location_id`. A plant with several units has
several rows at the same point. Count plants with `count(DISTINCT gem_location_id)`,
and never sum `capacity_mw` across rows and call it a plant total without grouping
(recipe 4). Rows by `type`: {types}.

Status values (GEM's definitions are in the `status` column description):
`operating` is {fmt(m['operating'])} rows, {fmt(int(m['mw_operating']))} MW in total.
Geometry is a point per row in WGS84 (OGC:CRS84, longitude then latitude), built from
GEM's "Latitude" and "Longitude" without change. {fmt(m['dup_xy'])} coordinates are shared
by more than one row, so points overlap.

## Files

- GeoParquet 1.1: `{URL}` (Hilbert-sorted, zstd, with a `bbox` covering column).
- PMTiles: `{coll_url(CID)}/power-plants.pmtiles`, layer `{CID}`, zoom 0 to {MAX_ZOOM}.
  Tiles carry only: {', '.join(f'`{p}`' for p in TILE_PROPS if p != 'tile_dc_ppa')}, and
  `tile_dc_ppa` (a tiling helper, 1 for Data Center PPA rows). Use the Parquet for
  everything else. Low zooms are thinned with capacity as the priority, so a small unit
  can be absent from a coarse tile; every row is present at zoom {MAX_ZOOM}.

## Join keys

| Key | Where | Format | Unique here |
|---|---|---|---|
| `gem_unit_phase_id` | this file | `G1` + 11 digits | yes, one row each |
| `gem_location_id` | this file | `L1` + 11 digits | no, one per plant location |
| `owner_s_gem_entity_id`, `parent_s_gem_entity_id` | this file | `E1` + 11 digits, `; `-separated, each with a `[share%]` suffix | no |
| `conversion_from_replacement_of_gem_unit_id`, `conversion_to_gem_unit_id` | this file | GEM unit IDs | no |

- Global Energy Ownership Tracker ({tracker('energy-ownership')['release']} release, a separate
  GEM workbook, mirrored here as
  [Energy ownership](../../finance-and-corporates/energy-ownership/README.md)):
  its `Asset_Ownership` sheet joins on `Asset Unit ID` = `gem_unit_phase_id` for coal,
  oil and gas and bioenergy units, and on `Asset ID` = `gem_location_id`. In this release
  {fmt(m['geot_units'])} units match by unit ID ({geot}); solar, wind, hydropower, nuclear
  and geothermal units do not appear there by unit ID. Entity IDs resolve through its
  `All_Entities` sheet (`Entity ID`): {fmt(m['entities_found'])} of {fmt(m['entities'])}
  distinct entity IDs used in this file are found there.
- GEM's other single-fuel trackers use the same `GEM location ID` and a unit or phase ID column
  (`GEM unit ID`, `GEM phase ID` or `GEM unit/phase ID`) with the same values, mirrored here as
  [utility-scale solar](../../renewables-and-other-power/solar/README.md),
  [wind](../../renewables-and-other-power/wind/README.md),
  [hydropower](../../renewables-and-other-power/hydropower/README.md),
  [nuclear](../../renewables-and-other-power/nuclear/README.md),
  [geothermal](../../renewables-and-other-power/geothermal/README.md),
  [bioenergy](../../renewables-and-other-power/bioenergy/README.md) and
  [oil and gas plants](../../oil-and-gas/oil-gas-plants/README.md). GEM's Global Coal Plant
  Tracker uses the same ID scheme too, but is not mirrored here as its own collection: every
  coal unit it covers is already a row in this file.
- `other_ids_location` and `other_ids_unit_phase` hold comma-separated `source: id` pairs
  from external datasets (for example `TZ`, `WKSL`, `OpenStreetMap`, `GVP`, `EIA`,
  `World Resources Institute`). They are free text, not a join key to another file here.

## Licensing: read before redistributing

All of GEM's data is CC BY 4.0 ([license]({LICENSE_URL}), [GEM's license page]({GEM_LICENSE_PAGE})).
GEM's own About sheet says:

{quote(n['cc'])}

GEM then flags rows that include third-party data under different terms:

{quote(n['tz'])}

And, in the Global Solar Power Tracker About sheet (the source of these rows):

{quote(n['wk'])}

Both kinds of row are kept here, unchanged. Two derived columns, computed by this
mirror, mark them:

- `transitionzero_sourced`: Other IDs contain `TZ:`. {fmt(m['tz'])} rows ({tzt}).
- `wikisolar_sourced`: Other IDs contain `WKSL:`. {fmt(m['wk'])} rows.
- {fmt(m['both'])} rows are both; {fmt(m['either'])} rows have at least one flag; {fmt(m['clean'])} have neither.

Whether the CC BY-NC 4.0 terms or the wiki-solar terms restrict your use is for you to
decide; this mirror does not interpret them. To drop the flagged rows, use recipe 3.

## Quirks that produce silently wrong answers

- Grain: unit or phase, see above. Capacity is per row.
- `start_year`, `retired_year` and `unit_conversion_year` are integers here (GEM stores
  whole-number years as floats); {fmt(m['null_start'])} rows have no start year, and
  {fmt(m['zero_cap'])} rows have `capacity_mw` = 0. Years run {int(m['start_min'])} to {int(m['start_max'])}.
- `location_accuracy` has three spellings: `exact` ({fmt(m['exact'])}), `approximate`
  ({fmt(m['approx'] - m['approx_cap'])}) and `Approximate` ({fmt(m['approx_cap'])}, capital A).
  Compare with `lower(location_accuracy)`. "Approximate" means placed by nearest city or
  other research information, per GEM.
- `data_center_ppa` is populated only for nuclear and geothermal ({dc}); every other row is null.
- Status includes inferred variants: `shelved - inferred 2 y` and `cancelled - inferred 4 y`.
  Filter with `status LIKE 'cancelled%'` to catch both.
- Owner, parent and entity-ID columns are `; `-separated lists. The name list and the ID list
  have the same length and order in every row, so unnest both together (recipe 6). Percent
  suffixes differ in format between owners (`[50%]`) and parents (`[50.0%]`).
- Entity IDs identify companies; the Ownership Tracker, not this file, holds the ownership
  chain between them.
- Columns that exist but are empty in this release: {', '.join(f'`{c}`' for c in undecoded) or 'none'}.
- Hydropower columns `country_area_1_hydropower_only` and similar are populated only for
  hydropower rows; `capacity_rating_solar_only` only for solar; `fuel_combustion_only` only
  for combustion plants. Null means not applicable or not recorded, not zero.
- Column names are GEM's headers in snake_case; each `table:columns` description ends with
  `Source column: "<GEM header>"`. Lat/lon columns are dropped (they are the geometry).
- Tile attributes are a subset of the file; counts from tiles are not counts of rows.

## Tested queries

Run in DuckDB with `INSTALL httpfs; LOAD httpfs;`. Each was also run against the local
build (all returned rows when this page was built).

{recipe_md}

## Map styles

Six styles under `styles/`; the default is fuel type. Each is MapLibre style v8 reading
`pmtiles://../power-plants.pmtiles`, layer `{CID}`, with no basemap.

## How this was built

Source: `{TRK['file']}`, sheet "{TRK['sheet']}", converted to Parquet and then rebuilt by one
script, `tools/collections/build_power-plants.py`. Steps: DuckDB reads the sheet, renames
columns to snake_case, casts whole-number year columns to integer, drops Latitude and
Longitude after building `ST_Point(Longitude, Latitude)`, adds the two derived booleans;
`gpio sort hilbert --add-bbox --geoparquet-version 1.1` writes the final file. No value is
changed, no row is dropped, and the workbook's report sheets are not included. Tiles:

```bash
{tylertoo_doc_command()}
```

where `tile-input.parquet` is the same file with one extra column,
`tile_dc_ppa` (1 where `data_center_ppa` = 'yes', else 0), which `--entry-zoom` needs so
those {m['dc']} rows become eligible from zoom 2 (the density budget can still omit some in a coarse tile).

Cite as: {citation(CID)}
"""


def readme_body(m: dict, notices: dict, zooms: dict) -> str:
    rows = "\n".join(f"| {t} | {fmt(c)} |" for t, c in m["by_type"])
    th = theme(CID)
    return f"""Where is the world generating electricity, from any fuel? This collection holds every
unit or phase of every power plant in GEM's Global Integrated Power Tracker,
{TRK['release']} release: **{fmt(m['rows'])} rows** at {fmt(m['locations'])} locations in
{m['countries']} countries and areas. {fmt(m['operating'])} rows are operating, totalling
{fmt(int(m['mw_operating']))} MW of nameplate capacity.

GEM's [Global Integrated Power Tracker]({TRK['tracker_page']}) merges its single-fuel power
trackers (coal, oil and gas, utility-scale solar, wind, hydropower, nuclear, bioenergy and
geothermal) into one release, with each unit's status, ownership, capacity, start year and
location on the same columns across every fuel. GEM states no single capacity-inclusion
threshold for this combined release; each single-fuel tracker states its own threshold on its
own tracker page, and a row here carries whichever threshold applied to it there. **GEM's
Global Coal Plant Tracker is not mirrored as its own collection in this catalog: every coal
unit it covers is already a row in this table.**

| Fuel type (`type`) | Rows |
|---|---|
{rows}

One row is a unit or phase, so a plant with three units is three rows at one point. Read
the [agent guide](AGENTS.md) for the grain, join keys to GEM's other trackers and the Global
Energy Ownership Tracker, quirks, and DuckDB queries tested against the public files.

## Licensing of some rows

GEM releases the tracker under CC BY 4.0 but flags rows built partly from third-party data.
GEM's wording:

{quote(notices['tz'])}

{quote(notices['wk'])}

Those rows are **kept**. {fmt(m['tz'])} rows are flagged `transitionzero_sourced` and
{fmt(m['wk'])} `wikisolar_sourced` ({fmt(m['either'])} rows in total, {fmt(m['clean'])}
without either flag). To exclude them:

```sql
SELECT * FROM read_parquet('{URL}')
WHERE NOT transitionzero_sourced AND NOT wikisolar_sourced;
```

## Tiles

`power-plants.pmtiles` holds layer `{CID}` at zoom 0 to {MAX_ZOOM} (tylertoo). Coarse zooms
are thinned with capacity as the priority; every row is present at zoom {MAX_ZOOM}. Largest tile at zoom 0:
{zooms[0]['max_bytes'] / 1024:.1f} KB; zoom 3: {zooms[3]['max_bytes'] / 1024:.1f} KB.

## Related collections in this catalog

GEM publishes most of these fuels as their own single-fuel tracker too, sharing the same GEM
location and unit/phase IDs. Come here for any question that crosses fuels; go to a single-fuel
collection when you need a column GEM only publishes for that technology.

- [Utility-scale solar](../../renewables-and-other-power/solar/README.md)
- [Wind](../../renewables-and-other-power/wind/README.md)
- [Hydropower](../../renewables-and-other-power/hydropower/README.md)
- [Nuclear](../../renewables-and-other-power/nuclear/README.md)
- [Geothermal](../../renewables-and-other-power/geothermal/README.md)
- [Bioenergy](../../renewables-and-other-power/bioenergy/README.md)
- [Oil and gas plants](../../oil-and-gas/oil-gas-plants/README.md)
- [Coal mines](../../coal/coal-mines/README.md): mine-level capacity and ownership. GEM's
  Global Coal Plant Tracker, which covers the coal units in this table, is not mirrored as
  its own collection here.
- [Energy ownership](../../finance-and-corporates/energy-ownership/README.md): the owner and
  parent entity IDs on rows here resolve through its `All_Entities` sheet.
- [Coal finance](../../finance-and-corporates/coal-finance/README.md): project-level financing
  deals for coal assets.

## More from GEM

- [Global Integrated Power Tracker]({TRK['tracker_page']}): GEM's tracker page for this release,
  with its methodology, FAQ and mailing list.
- [Energy transition]({th['gem_page']}): GEM's theme page, which groups this tracker with the
  Global Energy Transition Tracker, the Global Methane Emitters Tracker and the Latin America
  Energy Tracker.
- GEM's interactive tracker map and dashboard, linked from the tracker page above.
- Summary-table spreadsheets (Google Sheets), linked from the tracker page: [power capacity by
  technology and status, grouped by region](https://docs.google.com/spreadsheets/d/1tHwx9MRi7WhyzgqR9oZD78f2vMyFpLpZ0zcxcsmT-Io/edit?gid=169523969),
  [by country/area and status, grouped by technology](https://docs.google.com/spreadsheets/d/1XS9kjfssMYFqQ7uELf90YvDidUIYpHoCxuTVvCZZjZA/edit?gid=2082689497),
  [by country/area and technology, grouped by status](https://docs.google.com/spreadsheets/d/1a1s9hHB9bw-WX_RgUDseTwq6ALqu3M_4P7iMkKHxlEA/edit?gid=42360804),
  [by region and status, grouped by technology](https://docs.google.com/spreadsheets/d/1fHZ2h47iqyy3tywtajQXNfMH0lJ4J5znVG3OxLL2JK0/edit?gid=313654637),
  and [by Chinese province and technology, grouped by status](https://docs.google.com/spreadsheets/d/1JX7BymRT079M9Yp9racKxm2etoYp11iy5IPJDvd3X0U/edit?gid=1156264836).
- [GEM.Wiki](https://www.gem.wiki/): background and sourcing for individual plants and units.
- Related GEM trackers: [Global Energy Transition Tracker](https://globalenergymonitor.org/projects/global-energy-transition-tracker),
  [Global Energy Ownership Tracker](https://globalenergymonitor.org/projects/global-energy-ownership-tracker),
  [Latin America Energy Tracker](https://globalenergymonitor.org/projects/latin-america-energy-tracker).
"""


def run_thumbnail() -> None:
    cmd = [sys.executable, str(ROOT / "tools" / "thumbnail.py"), CID,
           "--window=-130,-45,170,70"]
    run(cmd)


WEB_MAP_LINKS = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"


def post_process(m: dict, zooms: dict) -> None:
    """What the shared writer cannot express: asset descriptions and the
    web-map-links extension that the `pmtiles` link requires (rashid PTL-VIZ-003)."""
    path = CDIR / "collection.json"
    c = json.loads(path.read_text())
    if WEB_MAP_LINKS not in c["stac_extensions"]:
        c["stac_extensions"].append(WEB_MAP_LINKS)
    a = c["assets"]
    a["data"]["description"] = (
        f"GeoParquet 1.1 table of all {fmt(m['rows'])} power plant units and phases, one WGS84 "
        "point each, Hilbert-sorted with a bbox covering column. Includes two derived "
        "columns that flag third-party-sourced rows.")
    a["pmtiles"]["description"] = (
        f"Vector tiles of every row at zoom 0 to {MAX_ZOOM}, layer {CID}, with thirteen "
        "attributes for styling and popups. Thinned at coarse zooms by capacity.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "Preview image rendered from the default fuel-type style."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def main() -> None:
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    build_parquet(con)
    zooms = build_pmtiles()
    m = measure(con)
    cols, undecoded = column_docs(con)
    specs = build_styles()
    recipes = test_recipes()
    notices = gem_notices()

    def write_all():
        write_collection(
            collection_id=CID,
            title=f"Global Integrated Power Tracker, {TRK['release']}: power plant units and phases worldwide",
            description=collection_description(m),
            keywords=["power plants", "electricity generation", "installed capacity",
                      "coal", "oil and gas", "solar", "wind", "hydropower", "nuclear",
                      "bioenergy", "geothermal", "energy transition", "Global Energy Monitor",
                      "GEM", "data center PPA", "asset-level"],
            bbox=m["bbox"],
            release_date=TRK["release_date"],
            row_count=m["rows"],
            columns=cols,
            data_path=PARQUET,
            data_title="Power plant units and phases (GeoParquet 1.1, WGS84 points)",
            pmtiles_path=PMTILES,
            pmtiles_title=f"Power plant units (PMTiles, zoom 0 to {MAX_ZOOM})",
            styles=specs,
        )

    write_all()                      # styles + assets exist, thumbnail may not yet
    run_thumbnail()
    write_all()                      # now registers the thumbnail asset
    post_process(m, zooms)
    (CDIR / "AGENTS.md").write_text(agents_md(m, recipes, notices, undecoded))
    write_readme(CID, readme_body(m, notices, zooms))
    print(json.dumps({"rows": m["rows"], "parquet_mb": round(PARQUET.stat().st_size / 1e6, 1),
                      "pmtiles_mb": round(PMTILES.stat().st_size / 1e6, 1),
                      "zooms": {z: zooms[z]["max_bytes"] for z in (0, 1, 2, 3)},
                      "tz": m["tz"], "wk": m["wk"], "either": m["either"],
                      "undecoded": undecoded}, indent=1))
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
