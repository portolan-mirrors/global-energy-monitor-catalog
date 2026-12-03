#!/usr/bin/env python3
"""Build the `lng-terminals` collection end to end.

    python tools/collections/build_lng-terminals.py

Reads staging/raw/<workbook>/LNG_Terminals.parquet (+ About_GGIT_LNG.parquet
for GEM's own variable definitions), and writes:

  staging/publish/lng-terminals/lng-terminals.parquet   GeoParquet 1.1
  staging/publish/lng-terminals/lng-terminals.pmtiles   tylertoo tiles
  catalog/lng-terminals/{collection.json,README.md,AGENTS.md,thumbnail.png}
  catalog/lng-terminals/styles/*.json

Nothing quoted in the docs is hard-coded: counts, dates and distributions are
computed here, release and file names come from tools/sources.json.
Part 1 (this block): paths, column dictionary, the GeoParquet build.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from gemcommon import browser_url, catalog_dir, coll_path, coll_url, publish_dir, raw_dir  # noqa: E402
from gemcommon import snake, tracker, write_collection, write_readme  # noqa: E402

ID = "lng-terminals"
T = tracker(ID)
BIN = Path(sys.executable).parent
# raw_dir() sanitizes the workbook stem the same way tools/extract_raw.py names the
# output directory (spaces -> "_"), e.g. "...2026-10 v2.xlsx" -> ".../2026-10_v2/".
# A plain Path(T["file"]).stem would keep the literal space and miss the directory.
RAW_DIR = raw_dir(ID)
RAW_SHEET = RAW_DIR / "LNG_Terminals.parquet"
RAW_ABOUT = RAW_DIR / "About_GGIT_LNG.parquet"
OUT = publish_dir(ID)
PARQUET = OUT / f"{ID}.parquet"
PMTILES = OUT / f"{ID}.pmtiles"
CDIR = catalog_dir(ID)
TMP = ROOT / "staging" / "tmp" / ID
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"

YEAR_RE = re.compile(r"Year[23]?$")
FLAGS = ["Offshore", "Floating", "CCS", "ImportExportOnly",
         "LH2", "NH3", "SyntheticLNG", "RetrofitProposed",
         "AltFuelPrelimAgreement", "AltFuelCallMarketInterest"]

# What the mirror adds to GEM's own definition of a column. Never a new meaning.
ADDENDA = {
    "Capacity": "Mixed units: read together with CapacityUnits (mtpa, bcm/y, MMcf/d, bcf/d and others). Do not sum or map this column across rows; use capacityinmtpa.",
    "CapacityUnits": "Null where GEM reports no capacity.",
    "CapacityinMtpa": "GEM's normalized capacity, comparable across rows. Null where GEM reports no capacity. Zero is stored for a handful of units whose reported capacity rounds to 0.00 mtpa.",
    "Offshore": "Stored as integer 1 where GEM flags the unit; null means GEM did not flag it (the source sheet is blank), not that GEM verified it is onshore.",
    "Floating": "Stored as integer 1 where GEM flags the unit; null means not flagged.",
    "CCS": "Stored as integer 1 where GEM flags an associated CCS project; null means not flagged.",
    "ImportExportOnly": "Stored as integer 1 where GEM flags the unit; null means not flagged.",
    "LH2": "Stored as integer 1 where GEM flags an associated liquid hydrogen project at the terminal; null means not flagged.",
    "NH3": "Stored as integer 1 where GEM flags an associated ammonia project at the terminal; null means not flagged.",
    "SyntheticLNG": "Stored as integer 1 where GEM flags an associated synthetic LNG project (also called e-methane or eLNG) at the terminal; null means not flagged.",
    "RetrofitProposed": "Stored as integer 1 where a retrofit to an alternative fuel such as hydrogen has been proposed for the project; null means not flagged.",
    "AltFuelPrelimAgreement": "Stored as integer 1 where the sponsors of an alternative-fuel project have signed a preliminary agreement; null means not flagged.",
    "AltFuelCallMarketInterest": "Stored as integer 1 where the sponsors of an alternative-fuel project have issued a call for market interest; null means not flagged.",
    "Wiki": "A URL on GEM.wiki.",
    "Owner GEM Entity ID": "Entity IDs are separated by semicolons, with the ownership percentage in square brackets where GEM gives one. Join key to the Global Energy Ownership Tracker 'Entity ID'.",
    "Parent GEM Entity ID": "Entity IDs are separated by semicolons, with the ownership percentage in square brackets where GEM gives one. Join key to the Global Energy Ownership Tracker 'Entity ID'.",
    "ProjectID": "Identifies the terminal; every unit row of the same terminal repeats it. Also the project key in the Global Energy Ownership Tracker's LNG terminal ownership sheet.",
    "UnitID": "Unique per row of this collection.",
    "LastUpdated": "Stored as text in ISO date form (YYYY-MM-DD).",
    "ProposalMonth": "Text: a month name, or a quarter or half such as Q4 or H2, as GEM gives it.",
    "ConstructionMonth": "Text: a month name, or a quarter or half such as Q3 or H2, as GEM gives it.",
    "ActualStartMonth": "Text: a month name, or a quarter or half such as Q2 or H1, as GEM gives it.",
    "TempFacility": "Values in this release: 'interim facility' and 'permanent replacement'; null otherwise.",
    "Accuracy": "Applies to the coordinates in this file. GEM's methodology: a terminal in development is located from its proposed site or project maps; an expansion shares the original terminal's location; for terminals under construction or operating GEM looks for the exact position in satellite imagery or documentation.",
    "FacilityType": "Values: import, export.",
    "Status": "Values in this release: operating, cancelled, proposed, construction, shelved, retired, mothballed, idled (lower case).",
}
YEAR_NOTE = "Stored as integer (a year)."

DERIVED = [
    ("installation_type", "string",
     "Derived. Where the terminal sits, from GEM's Offshore and Floating flags: 'floating' if Floating is flagged "
     "(FSRU or FLNG), else 'offshore fixed' if Offshore is flagged, else 'onshore' (neither flag set; GEM leaves "
     "unflagged units blank rather than stating onshore). Source columns: \"Offshore\", \"Floating\"."),
    ("start_year", "int32",
     "Derived. The actual start year if GEM gives one, otherwise the most recent planned start year; null if GEM "
     "gives neither. Source columns: \"ActualStartYear\", \"LatestPlannedStartYear\"."),
    ("start_era", "string",
     "Derived. start_year grouped into: before 1990, 1990-1999, 2000-2009, 2010-2019, 2020-2026, 2027 or later, "
     "and 'no start year' where start_year is null. Mixes realised and planned starts; check status. Source "
     "columns: \"ActualStartYear\", \"LatestPlannedStartYear\"."),
]


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


def gem_definitions() -> dict[str, str]:
    """Variable Name -> Definition, read from GEM's About sheet."""
    df = pd.read_parquet(RAW_ABOUT)
    a, b = df.columns[0], df.columns[1]
    start = df.index[df[a] == "Variable Name"][0]
    out = {}
    for _, row in df.iloc[start + 1:].iterrows():
        if isinstance(row[a], str) and isinstance(row[b], str):
            out[row[a].strip()] = row[b].strip()
    return out


def build_parquet() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy = true;")
    src = RAW_SHEET.as_posix()
    raw_cols = con.execute(f"DESCRIBE SELECT * FROM '{src}'").fetchall()
    defs = gem_definitions()
    log(f"raw sheet: {len(raw_cols)} columns")

    n_raw = con.execute(f"SELECT count(*) FROM '{src}'").fetchone()[0]
    bad = con.execute(
        f"""SELECT count(*) FROM '{src}' WHERE try_cast("Latitude" AS DOUBLE) IS NULL
            OR try_cast("Longitude" AS DOUBLE) IS NULL
            OR try_cast("Latitude" AS DOUBLE) NOT BETWEEN -90 AND 90
            OR try_cast("Longitude" AS DOUBLE) NOT BETWEEN -180 AND 180"""
    ).fetchone()[0]
    log(f"rows in sheet {n_raw}; dropped for missing/invalid coordinates: {bad}")

    select, cols = [], []

    def add(sql, name, typ, desc):
        select.append(f'{sql} AS "{name}"')
        cols.append({"name": name, "type": typ, "description": desc})

    for header, dtype, *_ in raw_cols:
        if header in ("Latitude", "Longitude"):
            continue
        name = snake(header)
        gem = defs.get(header)
        desc = gem if gem else "GEM's About sheet does not define this column."
        if header in ADDENDA:
            desc += " " + ADDENDA[header]
        q = f'"{header}"'
        if YEAR_RE.search(header) or header in FLAGS:
            is_text = dtype == "VARCHAR"
            n_frac = con.execute(
                f"SELECT count(*) FROM '{src}' WHERE try_cast({q} AS DOUBLE) IS NOT NULL "
                f"AND try_cast({q} AS DOUBLE) <> floor(try_cast({q} AS DOUBLE))"
            ).fetchone()[0]
            if n_frac == 0:
                nonnum = con.execute(
                    f"SELECT count(*) FROM '{src}' WHERE {q} IS NOT NULL AND try_cast({q} AS INTEGER) IS NULL"
                ).fetchone()[0] if is_text else 0
                if header in FLAGS or True:
                    note = YEAR_NOTE if YEAR_RE.search(header) else ""
                    add(f"try_cast({q} AS INTEGER)", name, "int32", f"{desc} {note}".strip() + f' Source column: "{header}".')
                if nonnum:
                    add(q, f"{name}_text", "string",
                        f'Text kept verbatim where {name} is not numeric. Source column: "{header}".')
                continue
        if dtype == "DOUBLE":
            add(q, name, "float64", f'{desc} Source column: "{header}".')
        elif dtype == "VARCHAR":
            add(q, name, "string", f'{desc} Source column: "{header}".')
        else:
            add(q, name, dtype.lower(), f'{desc} Source column: "{header}".')

    # Derived columns (marked "Derived." in their descriptions).
    sy = 'coalesce(try_cast("ActualStartYear" AS INTEGER), try_cast("LatestPlannedStartYear" AS INTEGER))'
    flt = 'try_cast("Floating" AS INTEGER)'
    off = 'try_cast("Offshore" AS INTEGER)'
    derived_sql = {
        "installation_type": f"CASE WHEN {flt} = 1 THEN 'floating' WHEN {off} = 1 THEN 'offshore fixed' ELSE 'onshore' END",
        "start_year": sy,
        "start_era": (
            f"CASE WHEN {sy} IS NULL THEN 'no start year' WHEN {sy} < 1990 THEN 'before 1990' "
            f"WHEN {sy} < 2000 THEN '1990-1999' WHEN {sy} < 2010 THEN '2000-2009' "
            f"WHEN {sy} < 2020 THEN '2010-2019' WHEN {sy} < 2027 THEN '2020-2026' ELSE '2027 or later' END"
        ),
    }
    for name, typ, desc in DERIVED:
        add(derived_sql[name], name, typ, desc)

    geom_sql = 'ST_AsWKB(ST_Point(try_cast("Longitude" AS DOUBLE), try_cast("Latitude" AS DOUBLE)))'
    tmp_in = TMP / "unsorted.parquet"
    con.execute(
        f"""COPY (SELECT {', '.join(select)}, {geom_sql} AS geometry FROM '{src}'
                  WHERE try_cast("Latitude" AS DOUBLE) BETWEEN -90 AND 90
                    AND try_cast("Longitude" AS DOUBLE) BETWEEN -180 AND 180)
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
                 "description": "Derived. Point geometry (WKB, OGC:CRS84, longitude/latitude order) built from GEM's own "
                                'coordinates. Source columns: "Longitude", "Latitude" (both dropped from this file).'})
    cols.append({"name": "bbox", "type": "struct",
                 "description": "Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax) of "
                                "geometry; for a point it repeats the coordinates. Use it to filter by bounding box."})
    return {"columns": cols, "rows_dropped": bad, "rows_in": n_raw}


# ---------------------------------------------------------------------------
# Part 2: PMTiles
# ---------------------------------------------------------------------------
TILE_PROPS = [
    "terminalname", "unitname", "projectid", "unitid", "country_area", "facilitytype", "status",
    "capacityinmtpa", "installation_type", "start_year", "start_era", "fidstatus",
    "shelvedcancelledstatustype", "accuracy", "wiki",
]


def tile_command() -> list[str]:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN / "tylertoo"), "tiles", str(PARQUET), str(PMTILES),
        "--layer-name", ID, "--max-zoom", "auto:12",
        # ~1,300 points: keep every point at every zoom, big terminals win any ties
        "--no-density-drop", "--point-thinning", "0",
        "--sort-key", "capacityinmtpa", "--sort-direction", "desc",
        "--feature-order", "capacityinmtpa:desc",
        "--name", "GEM LNG terminals (units)",
        "--description", f"{T['tracker_name']}, {T['release']} release, one point per terminal unit",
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
CAP = ["coalesce", ["get", "capacityinmtpa"], 2]


def cap_radius(z_small_mid_big):
    """Radius in px that grows with zoom and, within each zoom, with capacity (mtpa)."""
    out = ["interpolate", ["linear"], ["zoom"]]
    for z, (lo, mid, hi) in z_small_mid_big:
        out += [z, ["interpolate", ["linear"], CAP, 0, lo, 5, mid, 20, hi]]
    return out


RADIUS_CAP = cap_radius([(1, (1.5, 2.5, 4)), (5, (3, 5, 9)), (9, (5, 9, 16))])
RADIUS_FLAT = ["interpolate", ["linear"], ["zoom"], 1, 2.2, 5, 4.5, 9, 7, 12, 9]
SORT_SMALL_ON_TOP = ["-", 0, CAP]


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


def circle(layer_id, color, radius=None, opacity=0.85, sort=None, flt=None, stroke_w=0.7,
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
             "layout": {"circle-sort-key": sort if sort is not None else SORT_SMALL_ON_TOP}}
    if flt:
        layer["filter"] = flt
    return layer


def context_layer(flt):
    """Small faint grey dots for the units outside the highlighted subset."""
    return circle("context", "#b8b3c4", radius=["interpolate", ["linear"], ["zoom"], 1, 1.2, 5, 2.5, 9, 4],
                  opacity=0.5, stroke_w=0, stroke_op=0, flt=flt)


def rank_sort(order: list[str]):
    """circle-sort-key from a list of values, first = drawn on top."""
    expr = ["match", ["get", "status"]]
    for i, v in enumerate(order):
        expr += [v, len(order) - i]
    return expr + [0]


STATUS_ORDER = ["operating", "construction", "proposed", "shelved", "cancelled", "retired", "mothballed", "idled"]
STATUS_COLORS = {
    "operating": "#6a1b9a", "construction": "#e0218a", "proposed": "#00acc1", "shelved": "#9fa8da",
    "cancelled": "#b0b0b8", "retired": "#5f5a66", "mothballed": "#a0527c", "idled": "#d4a5e8",
}
IMPORT_C, EXPORT_C = "#00a5c4", "#c2188a"
ERA_COLORS = [("before 1990", "#1b1147"), ("1990-1999", "#5a1a7e"), ("2000-2009", "#982b80"),
              ("2010-2019", "#d34a6e"), ("2020-2026", "#f77f5e"), ("2027 or later", "#fdbf84"),
              ("no start year", "#d9d6e0")]
CAP_BANDS = [(0, "#fde0dd"), (1, "#fcc5c0"), (2.5, "#fa9fb5"), (5, "#f768a1"), (8, "#c51b8a"), (12, "#7a0177")]
INSTALL_COLORS = {"floating": "#00b4d8", "offshore fixed": "#7b2cbf", "onshore": "#d6249f"}

STYLES = [
    {"file": "import-export.json", "default": True,
     "title": "LNG import and export terminals",
     "description": "Cyan dots import LNG (regasification) and magenta dots export it (liquefaction); strong dots are operating or under construction, faint dots are proposed, shelved, cancelled or retired, and size follows capacity in mtpa."},
    {"file": "status.json", "default": False,
     "title": "Development status",
     "description": "Colour is GEM's status for each unit: operating, construction, proposed, shelved, cancelled, retired, mothballed or idled."},
    {"file": "capacity.json", "default": False,
     "title": "Capacity (million tonnes per year)",
     "description": "Darker, larger pink-to-plum dots are bigger units on GEM's normalized CapacityinMtpa scale; grey dots have no capacity reported."},
    {"file": "installation.json", "default": False,
     "title": "Floating, offshore fixed or onshore",
     "description": "Derived from GEM's Offshore and Floating flags: cyan floating units (FSRU or FLNG), violet fixed offshore units, magenta units GEM does not flag as offshore."},
    {"file": "start-era.json", "default": False,
     "title": "Start year (actual or planned)",
     "description": "Dark-to-light colour runs from units that started before 1990 to those planned for 2027 or later, using the actual start year where GEM has one and the latest planned year otherwise."},
    {"file": "fid.json", "default": False,
     "title": "Final investment decision (FID)",
     "description": "Magenta units have reached final investment decision and cyan units are planning to; grey dots are units where GEM records no FID information."},
    {"file": "shelved-cancelled-evidence.json", "default": False,
     "title": "Shelved or cancelled: confirmed or inferred",
     "description": "Violet units were confirmed shelved or cancelled by an announcement or source, and orange-pink units were inferred from 2+ years (shelved) or 4+ years (cancelled) of inactivity; grey dots are everything else."},
    {"file": "status-labels.json", "default": False,
     "title": "Operating and planned terminals with names",
     "description": "Operating, construction and proposed terminals coloured by status and labelled with the terminal name from zoom 5; shelved, cancelled and retired units are left out."},
]


def match(field, pairs, fallback="#ece8f2"):
    expr = ["match", ["get", field]]
    for k, v in pairs:
        expr += [k, v]
    return expr + [fallback]


def write_styles() -> None:
    sd = CDIR / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    strong = ["match", ["get", "status"], ["operating", "construction"], 0.92, "proposed", 0.7, 0.3]
    out = {}
    out["import-export.json"] = style("LNG import and export terminals", [circle(
        "terminals", match("facilitytype", [("import", IMPORT_C), ("export", EXPORT_C)]),
        opacity=strong, stroke_op=["match", ["get", "status"], ["operating", "construction"], 0.85, 0.35])])
    out["status.json"] = style("LNG terminals by development status", [circle(
        "terminals", match("status", [(s, STATUS_COLORS[s]) for s in STATUS_ORDER]),
        opacity=0.85, sort=rank_sort(STATUS_ORDER))])
    # Units with no capacity get their own small grey layer (plain colour, so it adds no legend row);
    # the step layer then covers only units that have a capacity, with <1 mtpa as its base band.
    has_cap = ["has", "capacityinmtpa"]
    cap_expr = ["step", ["get", "capacityinmtpa"], CAP_BANDS[0][1]]
    for edge, col in CAP_BANDS[1:]:
        cap_expr += [edge, col]
    out["capacity.json"] = style("LNG terminal capacity (mtpa)", [
        circle("no-capacity", "#bdbdc6", radius=["interpolate", ["linear"], ["zoom"], 1, 1.5, 5, 3, 9, 5],
               opacity=0.6, stroke_w=0.4, stroke_op=0.5, flt=["!", has_cap]),
        circle("terminals", cap_expr, opacity=0.88, flt=has_cap)])
    out["installation.json"] = style("LNG terminals: floating, offshore or onshore", [circle(
        "terminals", match("installation_type", list(INSTALL_COLORS.items())), opacity=0.82)])
    out["start-era.json"] = style("LNG terminals by start year", [circle(
        "terminals", match("start_era", ERA_COLORS), opacity=0.85)])
    # The coloured match layer goes first so the browser derives its legend from it; the grey
    # context layer takes the complementary rows, so the two never overlap.
    def with_context(layer_id, field, pairs):
        vals = [k for k, _ in pairs]
        return [
            circle(layer_id, match(field, pairs), opacity=0.92,
                   flt=["match", ["get", field], vals, True, False]),
            context_layer(flt=["match", ["get", field], vals, False, True]),
        ]

    out["fid.json"] = style("LNG terminals by FID status", with_context(
        "fid", "fidstatus", [("FID", EXPORT_C), ("Pre-FID", IMPORT_C)]))
    out["shelved-cancelled-evidence.json"] = style(
        "Shelved or cancelled LNG units: confirmed vs inferred", with_context(
            "evidence", "shelvedcancelledstatustype", [("confirmed", "#5a189a"), ("inferred", "#ff6392")]))
    live = ["operating", "construction", "proposed"]
    labels = {
        "id": "names", "type": "symbol", "source": ID, "source-layer": ID, "minzoom": 5,
        "filter": ["match", ["get", "status"], live, True, False],
        "layout": {
            "text-field": ["get", "terminalname"], "text-font": ["Noto Sans Regular"],
            "text-size": ["interpolate", ["linear"], ["zoom"], 5, 10, 9, 12],
            "text-offset": [0, 0.9], "text-anchor": "top", "text-optional": True,
            "symbol-sort-key": ["-", 0, CAP],
        },
        "paint": {"text-color": "#2a0a3a", "text-halo-color": "rgba(255,255,255,0.9)", "text-halo-width": 1.4},
    }
    out["status-labels.json"] = style("LNG terminals with names", [
        circle("terminals", match("status", [(s, STATUS_COLORS[s]) for s in live]), opacity=0.9,
               flt=["match", ["get", "status"], live, True, False], sort=rank_sort(live)),
        labels], labels=True)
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
    f["terminals"] = q(con, f"SELECT count(DISTINCT projectid) FROM '{p}'")[0][0]
    f["countries"] = q(con, f"SELECT count(DISTINCT country_area) FROM '{p}'")[0][0]
    f["by_type"] = dict(q(con, f"SELECT facilitytype, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_status"] = dict(q(con, f"SELECT status, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["bbox"] = list(q(con, f"SELECT min(bbox.xmin),min(bbox.ymin),max(bbox.xmax),max(bbox.ymax) FROM '{p}'")[0])
    f["no_cap"] = q(con, f"SELECT count(*) FROM '{p}' WHERE capacityinmtpa IS NULL")[0][0]
    f["cap_median"], f["cap_max"] = q(con, f"SELECT median(capacityinmtpa), max(capacityinmtpa) FROM '{p}'")[0]
    f["n_units_text_caps"] = q(con, f"SELECT count(DISTINCT capacityunits) FROM '{p}'")[0][0]
    f["not_mtpa"] = q(con, f"SELECT count(*) FROM '{p}' WHERE capacityunits IS NOT NULL AND capacityunits <> 'mtpa'")[0][0]
    f["approx"] = q(con, f"SELECT count(*) FROM '{p}' WHERE accuracy <> 'exact'")[0][0]
    f["accuracy_values"] = [r[0] for r in q(con, f"SELECT DISTINCT accuracy FROM '{p}' WHERE accuracy IS NOT NULL ORDER BY 1")]
    f["floating"] = q(con, f"SELECT count(*) FROM '{p}' WHERE installation_type='floating'")[0][0]
    f["stacked"] = q(con, f"SELECT coalesce(sum(c),0) FROM (SELECT count(*) c FROM '{p}' GROUP BY bbox.xmin, bbox.ymin HAVING count(*)>1)")[0][0]
    f["zero_cap"] = q(con, f"SELECT count(*) FROM '{p}' WHERE capacityinmtpa = 0")[0][0]
    f["op_import"] = q(con, f"SELECT round(sum(capacityinmtpa),1) FROM '{p}' WHERE status='operating' AND facilitytype='import'")[0][0]
    f["op_export"] = q(con, f"SELECT round(sum(capacityinmtpa),1) FROM '{p}' WHERE status='operating' AND facilitytype='export'")[0][0]
    f["sc_conf"] = dict(q(con, f"SELECT shelvedcancelledstatustype, count(*) FROM '{p}' WHERE shelvedcancelledstatustype IS NOT NULL GROUP BY 1"))
    f["fid"] = dict(q(con, f"SELECT fidstatus, count(*) FROM '{p}' WHERE fidstatus IS NOT NULL GROUP BY 1"))
    f["top_countries"] = q(con, f"SELECT country_area, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3")
    f["null_country"] = q(con, f"SELECT count(*) FROM '{p}' WHERE country_area IS NULL OR region IS NULL")[0][0]
    f["with_owner_ids"] = q(con, f"SELECT count(*) FROM '{p}' WHERE owner_gem_entity_id IS NOT NULL")[0][0]
    f["multi_unit_terminals"] = q(con, f"SELECT count(*) FROM (SELECT projectid FROM '{p}' GROUP BY 1 HAVING count(*)>1)")[0][0]
    f["last_updated"] = q(con, f"SELECT min(lastupdated), max(lastupdated) FROM '{p}'")[0]
    alt_fuel_cols = ["lh2", "nh3", "syntheticlng", "retrofitproposed",
                     "altfuelprelimagreement", "altfuelcallmarketinterest"]
    f["alt_fuel"] = {c: q(con, f"SELECT count(*) FROM '{p}' WHERE {c} = 1")[0][0] for c in alt_fuel_cols}
    f["alt_fuel_any"] = q(
        con, f"SELECT count(*) FROM '{p}' WHERE {' OR '.join(f'{c} = 1' for c in alt_fuel_cols)}"
    )[0][0]
    return f


def crosscheck_gpkg() -> list[str]:
    """Compare sheet vs GEM's own GeoPackage (read via /vsizip/); report differences.

    The member's path inside the zip has moved between releases (top level, then under
    a "...-gis/" subfolder alongside a "shapefile/" directory), so this looks up the
    .gpkg member by extension instead of assuming a fixed path. Filtering on the ".gpkg"
    suffix also rules out ever picking a shapefile component (.shp/.dbf/.shx/...) by
    mistake, since none of those end in ".gpkg".
    """
    import geopandas as gpd
    import numpy as np
    zpath = ROOT / "sources" / T["file"]
    if not zpath.exists():
        return ["GeoPackage cross-check skipped: source zip not present."]
    with zipfile.ZipFile(zpath) as zf:
        members = [n for n in zf.namelist() if n.lower().endswith(".gpkg")]
    if len(members) != 1:
        return [f"GeoPackage cross-check skipped: expected exactly one .gpkg member in "
                f"{T['file']}, found {len(members)}: {members}"]
    gpkg = f"/vsizip/{zpath.as_posix()}/{members[0]}"
    g = gpd.read_file(gpkg).set_index("UnitID")
    d = pd.read_parquet(RAW_SHEET).set_index("UnitID")
    notes = [f"GeoPackage rows {len(g)}, sheet rows {len(d)}, same UnitID set: {set(g.index) == set(d.index)}"]
    g = g.loc[d.index]
    dx = float(np.abs(g.geometry.x.values - d["Longitude"].values).max())
    dy = float(np.abs(g.geometry.y.values - d["Latitude"].values).max())
    notes.append(f"max coordinate difference (degrees): lon {dx:.2e}, lat {dy:.2e}")
    for c in d.columns:
        if c in ("Latitude", "Longitude"):
            continue
        a, b = d[c], g[c]
        if a.dtype == float and b.dtype == float:
            diff = ~((a == b) | (a.isna() & b.isna()) | np.isclose(a.fillna(0), b.fillna(0), rtol=1e-9))
        else:
            norm = lambda s: s.map(lambda v: None if pd.isna(v) else ("1" if v in (1.0, "True") else str(v)))
            diff = norm(a) != norm(b)
            diff &= ~(a.isna() & b.isna())
        if int(diff.sum()):
            notes.append(f"{c}: {int(diff.sum())} row(s) differ, e.g. sheet {a[diff].iloc[0]!r} vs gpkg {b[diff].iloc[0]!r}")
    return notes


def pct(n, d):
    return f"{100 * n / d:.0f}%"


def fmt_counts(d: dict) -> str:
    return ", ".join(f"{k} {v:,}" for k, v in d.items())


# ---------------------------------------------------------------------------
# Part 5: collection.json, README, AGENTS
# ---------------------------------------------------------------------------
KEYWORDS = ["LNG", "liquefied natural gas", "LNG terminal", "regasification", "liquefaction",
            "FSRU", "FLNG", "import terminal", "export terminal", "natural gas", "fossil fuel",
            "energy infrastructure", "Global Energy Monitor", "Global Gas Infrastructure Tracker", "GGIT"]


def write_docs(info: dict, tiles: dict, f: dict, cross: list[str]) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    status_txt = fmt_counts(f["by_status"])
    desc = (
        f"{f['rows']:,} liquefied natural gas (LNG) terminal units from the [Global Gas Infrastructure Tracker]({tpage}) "
        f"of [Global Energy Monitor]({'https://globalenergymonitor.org/'}), {rel} release: import (regasification) and "
        f"export (liquefaction) terminals in {f['countries']} countries and areas, grouped into {f['terminals']:,} terminals. "
        f"GEM's tracker also covers gas transmission pipelines and a separate LNG carrier fleet under the same Global Gas "
        f"Infrastructure Tracker; this catalog mirrors each as its own collection because each has a different geometry and "
        f"row unit. Each row is one unit of a terminal (a train, phase or expansion) with GEM's status ({status_txt}), capacity "
        f"normalized to mtpa, owners and parents with their GEM entity IDs, start, shelving and cancellation years, FID "
        f"status, cost and offshore or floating flags, at GEM's own coordinates. "
        f"Open it in the [data browser]({browser_url(f'{coll_path(ID)}/collection.json')}); "
        f"read [AGENTS.md](AGENTS.md) before querying, especially the notes on mixed capacity units and flag columns. "
        f"Licensed CC BY 4.0; cite Global Energy Monitor."
    )
    write_collection(
        collection_id=ID,
        title=f"LNG terminals (units): Global Gas Infrastructure Tracker, {rel}",
        description=desc, keywords=KEYWORDS, bbox=f["bbox"], release_date=T["release_date"],
        row_count=f["rows"], columns=info["columns"],
        data_path=PARQUET, data_title=f"LNG terminal units, GeoParquet ({rel})",
        pmtiles_path=PMTILES, pmtiles_title=f"LNG terminal units, PMTiles ({rel})",
        styles=[{k: s[k] for k in ("file", "title", "description", "default")} for s in STYLES],
        extra_links=[
            {"rel": "related", "href": "https://globalenergymonitor.org/oil-and-gas",
             "type": "text/html", "title": "Oil and gas theme, Global Energy Monitor"},
            {"rel": "related", "href": "https://www.gem.wiki/",
             "type": "text/html", "title": "GEM.Wiki"},
        ],
    )
    patch_collection()
    log("wrote collection.json")
    write_agents(info, tiles, f, cross)
    write_readme_file(f)


def patch_collection() -> None:
    """Post-process what write_collection cannot take: the web-map-links extension that the
    rel:'pmtiles' link needs (rashid PTL-VIZ-003) and descriptions for the data, tiles and thumbnail assets."""
    path = CDIR / "collection.json"
    c = json.loads(path.read_text())
    ext = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"
    if ext not in c["stac_extensions"]:
        c["stac_extensions"].append(ext)
    a = c["assets"]
    a["data"]["description"] = ("GeoParquet 1.1, one point per LNG terminal unit with every GEM column, snake_case names, "
                                "a bbox covering column, zstd compression, Hilbert order.")
    a["pmtiles"]["description"] = ("Vector tiles of the same points, layer 'lng-terminals', with only the attributes the "
                                   "styles and popups need; the GeoParquet holds all columns.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "World map of the default style: import (cyan) and export (magenta) LNG terminal units."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(f: dict) -> None:
    rel = T["release"]
    tpage = T["tracker_page"]
    t1, t2, t3 = f["top_countries"]
    af = f["alt_fuel"]
    rowword = lambda n: f"{n} row" + ("" if n == 1 else "s")  # noqa: E731
    body = f"""
Where is LNG being imported, exported, built or abandoned? This collection holds every LNG terminal unit in Global
Energy Monitor's {rel} release of the Global Gas Infrastructure Tracker: {f['rows']:,} units at {f['terminals']:,}
terminals in {f['countries']} countries and areas. {f['by_type'].get('import', 0):,} units are import
(regasification) terminals and {f['by_type'].get('export', 0):,} are export (liquefaction) terminals. Countries with the
most units are {t1[0]} ({t1[1]}), {t2[0]} ({t2[1]}) and {t3[0]} ({t3[1]}).

GEM's [Global Gas Infrastructure Tracker]({tpage}) gathers asset-level data on gas transmission pipeline projects and
LNG import and export terminals, and GEM also publishes a separate LNG carrier fleet sheet under the same tracker.
This catalog splits that one tracker into three collections, because each has its own geometry and row unit: a
terminal unit here is a point, a pipeline in [gas pipelines](../gas-pipelines/README.md) is a line, and a vessel in
[LNG carriers](../lng-carriers/README.md) is a point at its build shipyard. GEM tracks both import and export
terminals worldwide and states no minimum capacity cutoff for inclusion in this sheet.

**A row is one unit of a terminal**: a train, a phase, an expansion or a revival, not a whole terminal. Units of the
same terminal share `projectid`; `unitid` is unique per row. Status is by unit, so one terminal can have operating and
cancelled rows. Status counts: {fmt_counts(f['by_status'])}.

Caveats worth knowing before you map or sum anything:

- **Capacity is in mixed units** in `capacity`/`capacityunits` ({f['not_mtpa']} rows are not in mtpa). Use `capacityinmtpa`,
  GEM's normalized value (median {f['cap_median']:.1f}, max {f['cap_max']:.1f} mtpa; null for {f['no_cap']} units with no capacity reported).
- **Locations are partly approximate**: GEM marks {f['approx']:,} of {f['rows']:,} rows as not exact
  (`accuracy` values: `{'`, `'.join(f['accuracy_values'])}`), and units of the same terminal often share one point.
- **Cancelled and shelved units are included** ({f['by_status'].get('cancelled', 0):,} cancelled, {f['by_status'].get('shelved', 0):,} shelved); filter on `status` before totalling capacity.
- The `offshore`, `floating` and `ccs` flags hold 1 where GEM flags a unit and are null otherwise.

**Alternative-fuel columns are new subject matter in this release.** GEM added six flag columns for projects moving
toward hydrogen, ammonia or synthetic LNG: `lh2` ({rowword(af['lh2'])}), `nh3` ({rowword(af['nh3'])}), `syntheticlng`
({rowword(af['syntheticlng'])}), `retrofitproposed` ({rowword(af['retrofitproposed'])}), `altfuelprelimagreement`
({rowword(af['altfuelprelimagreement'])}) and `altfuelcallmarketinterest` ({rowword(af['altfuelcallmarketinterest'])}); in
total {f['alt_fuel_any']:,} of {f['rows']:,} rows carry at least one of these flags. Each holds 1 where GEM flags the
unit and is null otherwise, the same convention as `offshore` and `floating`.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

Gas delivered through these terminals is produced upstream in fields tracked by
[oil and gas extraction](../oil-gas-extraction/README.md) and, downstream, some of it is burned in plants tracked by
[oil and gas power plants](../oil-gas-plants/README.md). Terminal financing is covered in more depth, project by
project, by [gas finance](../../finance-and-corporates/gas-finance/README.md), and terminal ownership and parent
companies by [energy ownership](../../finance-and-corporates/energy-ownership/README.md).

## More from GEM

- [{T['tracker_name']}]({tpage}) — the tracker this collection mirrors, with GEM's methodology, interactive tracker
  map and LNG terminals dashboard.
- [Oil and gas theme](https://globalenergymonitor.org/oil-and-gas) — GEM's overview of oil and gas extraction, plants,
  pipelines and LNG terminals.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual terminals; each unit's `wiki` column
  links to its own page.
- Related GEM trackers in the same Global Gas Infrastructure Tracker release: gas pipelines, mirrored here as
  [gas pipelines](../gas-pipelines/README.md), and the LNG carrier fleet, mirrored here as
  [LNG carriers](../lng-carriers/README.md).
"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(info: dict, tiles: dict, f: dict, cross: list[str]) -> None:
    rel = T["release"]
    url = f"{coll_url(ID)}/{ID}.parquet"
    ops = (f"operating import capacity {f['op_import']:,} mtpa, operating export capacity {f['op_export']:,} mtpa, "
           f"summed from `capacityinmtpa` (units with no capacity contribute nothing)")
    recipes = f"""
### 1. Units by status and type

```sql
SELECT facilitytype, status, count(*) AS units,
       round(sum(capacityinmtpa), 1) AS mtpa
FROM read_parquet('{url}')
GROUP BY ALL
ORDER BY facilitytype, units DESC;
```

### 2. Operating export capacity by country

`capacityinmtpa` is per unit, so summing units gives the country total; `count(DISTINCT projectid)` counts terminals.

```sql
SELECT country_area, count(DISTINCT projectid) AS terminals,
       round(sum(capacityinmtpa), 1) AS operating_export_mtpa
FROM read_parquet('{url}')
WHERE facilitytype = 'export' AND status = 'operating'
GROUP BY country_area
ORDER BY operating_export_mtpa DESC
LIMIT 10;
```

### 3. Terminals as units rolled up (largest by summed unit capacity, not a GEM total)

```sql
SELECT projectid, any_value(terminalname) AS terminal, any_value(country_area) AS country,
       count(*) AS units, round(sum(capacityinmtpa), 1) AS mtpa_all_units,
       string_agg(DISTINCT status, ', ') AS statuses
FROM read_parquet('{url}')
GROUP BY projectid
ORDER BY mtpa_all_units DESC NULLS LAST
LIMIT 10;
```

### 4. Bounding-box filter with the bbox covering column (Gulf of Mexico coast)

```sql
SELECT terminalname, unitname, facilitytype, status, capacityinmtpa
FROM read_parquet('{url}')
WHERE bbox.xmin > -98 AND bbox.xmax < -88
  AND bbox.ymin > 26 AND bbox.ymax < 31
ORDER BY capacityinmtpa DESC NULLS LAST
LIMIT 10;
```

### 5. Floating terminals (FSRU, FLNG) that are operating, with vessel names

```sql
SELECT terminalname, floatingvesselname, vesselowner, country_area, start_year
FROM read_parquet('{url}')
WHERE floating = 1 AND status = 'operating' AND floatingvesselname IS NOT NULL
ORDER BY start_year DESC NULLS LAST
LIMIT 15;
```

### 6. Units within 100 km of a point (needs spatial)

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT terminalname, unitname, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(4.0, 51.9)) / 1000) AS km_from_rotterdam
FROM read_parquet('{url}')
WHERE bbox.xmin BETWEEN 2.5 AND 5.5 AND bbox.ymin BETWEEN 51 AND 53
  AND ST_Distance_Sphere(geometry, ST_Point(4.0, 51.9)) < 100000
ORDER BY km_from_rotterdam;
```

### 7. Join to the Global Energy Ownership Tracker (owner entity IDs)

`owner_gem_entity_id` can hold several IDs with percentages in brackets, so extract the `E...` IDs first. The
Ownership Tracker's `Entity ID` column lives in GEM's separate workbook; this query only splits the IDs.

```sql
SELECT unitid, terminalname,
       regexp_extract_all(owner_gem_entity_id, 'E[0-9]+') AS owner_entity_ids
FROM read_parquet('{url}')
WHERE owner_gem_entity_id IS NOT NULL AND status = 'operating'
LIMIT 10;
```
"""
    cross_txt = "\n".join(f"- {c}" for c in cross)
    text = f"""# AGENTS.md: LNG terminals (units), GEM {rel}

Guidance for agents and scripts using the `{ID}` collection. Every statement is quoted from Global Energy Monitor's
documentation or measured from the data in this release. Source: [{T['tracker_name']}]({T['tracker_page']}).
Public files: `{url}` and `{coll_url(ID)}/{ID}.pmtiles`.

## What a row is

One row per **unit** of an LNG terminal: GEM's `UnitName` covers trains (T1, T2), phases, expansions and project
revivals or recommissions. There are {f['rows']:,} rows and {f['terminals']:,} terminals; {f['multi_unit_terminals']:,} terminals have
more than one unit. `fuel` is always LNG. `facilitytype` is `import` ({f['by_type'].get('import', 0):,} rows) or `export` ({f['by_type'].get('export', 0):,}).
Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's Latitude and Longitude. Those two columns are
not kept in the file.

## Join keys

- `unitid` (GEM `UnitID`, e.g. `G100002116801`) is unique per row here.
- `projectid` (GEM `ProjectID`, e.g. `T100000131168`) identifies the whole terminal and repeats across its units.
  It is the same ID used in the Global Energy Ownership Tracker's `LNG Terminal Ownership` sheet (columns `ProjectID`, `UnitID`),
  mirrored in this catalog as [energy ownership](../../finance-and-corporates/energy-ownership/README.md).
- `owner_gem_entity_id` and `parent_gem_entity_id` hold company IDs of the form `E100002004103` in GEM's Global Energy
  Ownership Tracker (its `Entity ID`), mirrored here as [energy ownership](../../finance-and-corporates/energy-ownership/README.md).
  A cell can hold several IDs separated by `;`, with the share in brackets, so split
  before joining ({f['with_owner_ids']:,} rows have owner IDs).
- `wiki` is the unit's GEM.wiki page; `associatedterminals` and `powerplantssupplied` are free-text names (not IDs).
- `powerplantssupplied` names power plants as text only; it carries no power-plant ID.
- The Ownership Tracker's LNG sheet also carries `UnitID`; check coverage before relying on it, since not every terminal here has ownership rows there.
- The Gas Finance Tracker's `LNG_Terminals` sheet, mirrored here as [gas finance](../../finance-and-corporates/gas-finance/README.md),
  joins its `GEM Combo ID` to this collection's `unitid`, with a fallback to its `GEM Terminal ID` against `projectid`.
- `financing` is free text, not an ID; for a structured, project-by-project financing table use
  [gas finance](../../finance-and-corporates/gas-finance/README.md) instead.

## Quirks that give silently wrong answers

- **Mixed capacity units.** `capacity` is in the unit named by `capacityunits` (mtpa, bcm/y, MMcf/d, bcf/d, gal/day,
  MMSCMD, tpa, t/h and others; {f['not_mtpa']} rows are not mtpa). Never sum or style `capacity`. Use `capacityinmtpa`
  (or `capacityinbcm_y`), GEM's normalized values. {f['no_cap']} rows have no capacity; {f['zero_cap']} round to 0.
  Reference sums this release: {ops}.
- **Do not add up the `tot*` columns across rows.** `totimportlngterminalcapacityinmtpa` and its siblings are
  terminal totals that GEM repeats on every unit of a terminal, so summing them double counts.
- **Status vocabulary** (lower case): {fmt_counts(f['by_status'])}. GEM infers `shelved` after 2 years and `cancelled`
  after 4 years without development updates; `shelvedcancelledstatustype` says which were `confirmed` or `inferred`
  ({fmt_counts(f['sc_conf'])}). Cancelled and retired units are in the file, so filter before totalling.
- **Approximate coordinates.** `accuracy` is `exact` or `approximate` ({f['approx']:,} rows approximate). For units in
  development GEM estimates the site; expansions reuse the original terminal's location, so {f['stacked']:,} rows share a
  point with another row. Points for offshore terminals can sit in the sea.
- **Flags are 1 or null.** `offshore`, `floating`, `ccs`, `importexportonly`, and the six alternative-fuel flags
  (`lh2`, `nh3`, `syntheticlng`, `retrofitproposed`, `altfuelprelimagreement`, `altfuelcallmarketinterest`) all hold
  integer 1 where GEM flags the unit and null otherwise; null is "not flagged", not "no". `installation_type` is
  derived from `offshore` and `floating` (see its description).
- **Years are integers; months are text** (`proposalmonth` etc. hold month names, or quarters and halves such as `Q4`, `H2`).
- **Text for lists.** `owner`, `parent` and the entity-ID columns pack several values into one string.
- **Missing place fields.** {f['null_country']} row(s) lack `country_area` or `region` in GEM's data.
- **Release dates.** `lastupdated` (text, ISO date) runs {f['last_updated'][0]} to {f['last_updated'][1]}; units are researched at different times.

## Columns

All {len(info['columns'])} columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`installation_type`, `start_year`, `start_era`, `geometry` and `bbox`.

## Tested DuckDB queries
{recipes}

## Map styles

See `catalog/{ID}/styles/`: one MapLibre style per question (import vs export, status, capacity, installation type,
start era, FID, confirmed vs inferred shelving, and a labelled variant). Each points at `pmtiles://../{ID}.pmtiles`.
The tiles keep every point at every zoom (no thinning) and carry only these attributes: {', '.join(TILE_PROPS)}.

## Validation against GEM's GeoPackage

The build compared this sheet with the GeoPackage inside GEM's download:
{cross_txt}

## How this was built

`tools/collections/build_{ID}.py` reads the `LNG_Terminals` sheet of `{T['file']}` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, builds point geometry, sorts by Hilbert
curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
{tiles['command']}
```

Tiles span z{tiles['zmin']} to z{tiles['zmax']}. Rows dropped for missing or invalid coordinates: {info['rows_dropped']}.
Release mirrored: {rel} (GEM file created {T['release_date']}). License CC BY 4.0, attribution "Global Energy Monitor".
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
    cross = crosscheck_gpkg()
    for c in cross:
        log("gpkg: " + c)
    write_docs(info, tiles, f, cross)       # first pass registers everything but a missing thumbnail
    thumbnail()
    write_docs(info, tiles, f, cross)       # second pass registers the thumbnail asset
    shutil.rmtree(TMP, ignore_errors=True)
    subprocess.run([sys.executable, str(ROOT / "tools" / "make_catalog.py")], check=True)
    log(f"done. rows={f['rows']} parquet={PARQUET.stat().st_size} pmtiles={PMTILES.stat().st_size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
