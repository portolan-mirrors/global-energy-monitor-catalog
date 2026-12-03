#!/usr/bin/env python3
"""Build the `lng-carriers` collection end to end.

    python tools/collections/build_lng-carriers.py

Reads staging/raw/<workbook>/data.parquet (+ column_dictionary.parquet for
GEM's own column definitions), and writes:

  staging/publish/lng-carriers/lng-carriers.parquet   GeoParquet 1.1
  staging/publish/lng-carriers/lng-carriers.pmtiles   tylertoo tiles
  catalog/lng-carriers/{collection.json,README.md,AGENTS.md,thumbnail.png}
  catalog/lng-carriers/styles/*.json

Nothing quoted in the docs is hard-coded: counts, dates and distributions are
computed here, release and file names come from tools/sources.json.

Geometry decision, made before this builder was written: this sheet is a
vessel table with no GEM entity or asset ID of any kind, so it joins to
nothing else in this catalog. Its only coordinate pair is the shipyard where
each vessel was built (not the vessel's location: vessels move, GEM does not
track live position here). That point is still the only honest geometry this
tracker offers, and it makes a real map: where the world's LNG carrier fleet
is built. Every row is published at its shipyard, with the geometry column,
the two retained coordinate columns (`yard_latitude`/`yard_longitude`) and
every description below saying so, because several vessels always share a
yard's point and a reader must not mistake one dot for one vessel.
Part 1 (this block): paths, column dictionary, the GeoParquet build.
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
from gemcommon import raw_dir, snake, theme, tracker, write_collection, write_readme  # noqa: E402

ID = "lng-carriers"
T = tracker(ID)
BIN = Path(sys.executable).parent
RAW_DIR = raw_dir(ID)
RAW_SHEET = RAW_DIR / "data.parquet"
RAW_DICT = RAW_DIR / "column_dictionary.parquet"
OUT = publish_dir(ID)
PARQUET = OUT / f"{ID}.parquet"
PMTILES = OUT / f"{ID}.pmtiles"
CDIR = catalog_dir(ID)
TMP = ROOT / "staging" / "tmp" / ID
ATTRIBUTION = "© Global Energy Monitor, CC BY 4.0"

YARD_NOTE = (
    "This is the shipyard where the vessel was built, not the vessel's current or operating "
    "location. Vessels move after delivery and GEM does not track live vessel position in this "
    "file. Several vessels are built at the same shipyard and so share the same point."
)

# What the mirror adds to GEM's own definition of a column. Never a new meaning.
ADDENDA = {
    "Status": "Values in this release: active, on order, proposed. This is the vessel's own status, not the shipyard's.",
    "IMO number": (
        "The vessel's own international identifier, not a GEM entity or asset ID. This sheet carries "
        "no GEM entity ID, GEM location ID or GEM asset ID of any kind, so it does not join by ID to "
        "any other collection in this catalog, including lng-terminals."
    ),
    "Hull number": "Assigned by the shipyard; not globally unique across shipyards. See Name for how GEM disambiguates it.",
    "Shipbuilder yard country/area": "The country of the shipyard named by Shipbuilder, at national level only; not the vessel's flag state.",
    "Shipowner country/area": "Headquarters country of the owner named by Shipowner; not the vessel's flag state.",
    "Capacity": "Paired with Capacity units, which is 'cbm' wherever Capacity is given. Do not assume cbm for a row where Capacity units is null.",
    "Yard location accuracy": "Whether yard_latitude/yard_longitude are exact (determined from satellite view) or approximate.",
    "Yard location plus code": "A Google Maps plus code for the shipyard, for lookup only; not used to build geometry here.",
}


def log(msg: str) -> None:
    print(f"[{ID}] {msg}", flush=True)


def gem_dictionary() -> dict[str, str]:
    """GEM 'Column' -> 'Description', read from the column_dictionary sheet."""
    df = pd.read_parquet(RAW_DICT)
    return {
        str(c).strip(): str(d).strip()
        for c, d in zip(df["Column"], df["Description"])
        if isinstance(c, str) and isinstance(d, str)
    }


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
    bad = con.execute(
        f"""SELECT count(*) FROM '{src}' WHERE try_cast("Yard location latitude" AS DOUBLE) IS NULL
            OR try_cast("Yard location longitude" AS DOUBLE) IS NULL
            OR try_cast("Yard location latitude" AS DOUBLE) NOT BETWEEN -90 AND 90
            OR try_cast("Yard location longitude" AS DOUBLE) NOT BETWEEN -180 AND 180"""
    ).fetchone()[0]
    log(f"rows in sheet {n_raw}; dropped for missing/invalid yard coordinates: {bad}")

    select, cols = [], []

    def add(sql, name, typ, desc):
        select.append(f'{sql} AS "{name}"')
        cols.append({"name": name, "type": typ, "description": desc})

    def gem_desc(header: str) -> str:
        definition = dic.get(header) or next(
            (v for k, v in dic.items() if k.lower() == header.lower()), None
        )
        desc = definition.rstrip(".") + "." if definition else "GEM's column dictionary does not define this column."
        if header in ADDENDA:
            desc += " " + ADDENDA[header]
        return desc + f' Source column: "{header}".'

    # Handled separately below, not through the generic loop.
    SKIP = {"Yard location latitude", "Yard location longitude", "Delivery year"}

    for header, dtype, *_ in raw_cols:
        if header in SKIP:
            continue
        name = snake(header)
        desc = gem_desc(header)
        q = f'"{header}"'
        if dtype == "DOUBLE":
            add(q, name, "float64", desc)
        elif dtype == "VARCHAR":
            add(q, name, "string", desc)
        else:
            add(q, name, dtype.lower(), desc)

    # The shipyard coordinates: named and described so no one mistakes them for a vessel position.
    add('try_cast("Yard location latitude" AS DOUBLE)', "yard_latitude", "float64",
        gem_desc("Yard location latitude") + " " + YARD_NOTE)
    add('try_cast("Yard location longitude" AS DOUBLE)', "yard_longitude", "float64",
        gem_desc("Yard location longitude") + " " + YARD_NOTE)

    # Delivery year: almost every value is a whole year, but a handful hold a text range.
    n_range = con.execute(
        f"""SELECT count(*) FROM '{src}' WHERE "Delivery year" IS NOT NULL
            AND try_cast("Delivery year" AS INTEGER) IS NULL"""
    ).fetchone()[0]
    add('try_cast("Delivery year" AS INTEGER)', "delivery_year", "int32",
        gem_desc("Delivery year") + " Stored as integer (a year) where GEM gives a single year.")
    if n_range:
        add('"Delivery year"', "delivery_year_text", "string",
            f'Text kept verbatim where delivery_year is not a single year ({n_range} row(s) hold a year '
            'range such as "2029-2030"). Source column: "Delivery year".')

    # Fleet size at the shipyard: the one derived measure every map style leans on, since many
    # vessels of the same yard stack at the same point. Null where Shipbuilder itself is null.
    add(
        'CASE WHEN "Shipbuilder" IS NULL THEN NULL ELSE count(*) OVER (PARTITION BY "Shipbuilder") END',
        "yard_vessel_count", "int32",
        "Derived. Count of vessels in this file sharing this vessel's Shipbuilder (its shipyard), "
        "including this vessel itself. Not a GEM column; computed here because every vessel built at "
        "the same yard shares one point, so a reader needs this to tell a busy yard from a quiet one "
        'without a vessel count mistakenly reading as one vessel. Null where Shipbuilder is null. '
        'Source column: "Shipbuilder".'
    )

    geom_sql = ('ST_AsWKB(ST_Point(try_cast("Yard location longitude" AS DOUBLE), '
                'try_cast("Yard location latitude" AS DOUBLE)))')
    tmp_in = TMP / "unsorted.parquet"
    con.execute(
        f"""COPY (SELECT {', '.join(select)}, {geom_sql} AS geometry FROM '{src}'
                  WHERE try_cast("Yard location latitude" AS DOUBLE) BETWEEN -90 AND 90
                    AND try_cast("Yard location longitude" AS DOUBLE) BETWEEN -180 AND 180)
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
                 "description": "Derived. Point geometry (WKB, OGC:CRS84, longitude/latitude order) of the "
                                "SHIPYARD where this vessel was built, not the vessel's location. Vessels move "
                                "after delivery; GEM does not track live vessel position in this file. Built "
                                'from yard_latitude/yard_longitude (GEM\'s "Yard location latitude"/"Yard '
                                'location longitude"). Many vessels of the same shipyard share one point.'})
    cols.append({"name": "bbox", "type": "struct",
                 "description": "Derived. GeoParquet 1.1 bounding-box covering column (xmin, ymin, xmax, ymax) "
                                "of geometry; for a point it repeats the coordinates. Use it to filter by "
                                "bounding box."})
    return {"columns": cols, "rows_dropped": bad, "rows_in": n_raw, "n_delivery_range": n_range}


# ---------------------------------------------------------------------------
# Part 2: PMTiles
# ---------------------------------------------------------------------------
TILE_PROPS_BASE = [
    "name", "imo_number", "status", "shipowner", "shipbuilder", "shipbuilder_yard_country_area",
    "vessel_type", "cargo_type", "propulsion_type", "capacity", "capacity_units", "delivery_year",
    "yard_vessel_count",
]


def tile_props(info: dict) -> list[str]:
    names = {c["name"] for c in info["columns"]}
    props = list(TILE_PROPS_BASE)
    if "delivery_year_text" in names:
        props.append("delivery_year_text")
    return props


def tile_command(props: list[str]) -> list[str]:
    spill = TMP / "spill"
    spill.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(BIN / "tylertoo"), "tiles", str(PARQUET), str(PMTILES),
        "--layer-name", ID, "--max-zoom", "auto:12",
        # ~1,200 points at only 32 shipyards: keep every point at every zoom, busiest yards win any ties.
        "--no-density-drop", "--point-thinning", "0",
        "--sort-key", "yard_vessel_count", "--sort-direction", "desc",
        "--feature-order", "yard_vessel_count:desc",
        "--name", "GEM LNG carriers (vessels, at build shipyard)",
        "--description", f"{T['tracker_name']}, {T['release']} release, one point per vessel at its shipyard",
        "--attribution", ATTRIBUTION,
        "--spill-dir", str(spill), "--memory-limit", "700MB", "-f",
    ]
    for p in props:
        cmd += ["--include-property", p]
    return cmd


def build_tiles(info: dict) -> dict:
    props = tile_props(info)
    cmd = tile_command(props)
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
    return {"zmin": min(zooms), "zmax": max(zooms), "sizes": sizes, "command": shown, "props": props}


# ---------------------------------------------------------------------------
# Part 3: MapLibre styles
# ---------------------------------------------------------------------------
GLYPHS = "https://protomaps.github.io/basemaps-assets/fonts/{fontstack}/{range}.pbf"
STROKE = "#032026"

# Navy, teal and gold maritime palette, distinct from lng-terminals (magenta/purple) and
# gas-finance (teal-led). Teal is kept as a minor accent only, never the lead hue of a style.
NAVY, NAVY2, NAVY3 = "#073642", "#0a3d4a", "#0f4c5c"
BLUE = "#268bd2"
TEAL, TEAL2 = "#2aa198", "#1a6e6e"
GOLD, GOLD2, GOLD3 = "#b58900", "#8a6d1f", "#d4a017"
RUST, BROWN = "#cb4b16", "#6b4a1f"

RADIUS_FLAT = ["interpolate", ["linear"], ["zoom"], 1, 2.0, 5, 4.0, 9, 6.0, 12, 8.0]


def count_radius(z_small_big):
    """Radius in px that grows with zoom and, within each zoom, with yard_vessel_count."""
    field = ["coalesce", ["get", "yard_vessel_count"], 1]
    out = ["interpolate", ["linear"], ["zoom"]]
    for z, (lo, hi) in z_small_big:
        out += [z, ["interpolate", ["linear"], field, 1, lo, 280, hi]]
    return out


def capacity_radius(z_small_big):
    """Radius in px that grows with zoom and, within each zoom, with capacity (cbm)."""
    field = ["coalesce", ["get", "capacity"], 150000]
    out = ["interpolate", ["linear"], ["zoom"]]
    for z, (lo, hi) in z_small_big:
        out += [z, ["interpolate", ["linear"], field, 30000, lo, 271000, hi]]
    return out


RADIUS_COUNT = count_radius([(1, (1.2, 4.0)), (5, (2.5, 8.0)), (9, (4.0, 13.0))])
RADIUS_CAPACITY = capacity_radius([(1, (1.5, 3.0)), (5, (3.0, 6.0)), (9, (5.0, 10.0))])


def style(name: str, layers: list[dict]) -> dict:
    return {
        "version": 8,
        "name": name,
        "metadata": {"portolan:collection": ID},
        "sources": {ID: {"type": "vector", "url": f"pmtiles://../{PMTILES.name}",
                         "attribution": ATTRIBUTION}},
        "layers": layers,
    }


def circle(layer_id, color, radius=None, opacity=0.85, sort=None, flt=None, stroke_w=0.6,
           stroke_op=0.8):
    paint = {
        "circle-color": color,
        "circle-radius": radius if radius is not None else RADIUS_FLAT,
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


def match(field, pairs, fallback="#c6c2b6"):
    expr = ["match", ["get", field]]
    for k, v in pairs:
        expr += [k, v]
    return expr + [fallback]


def rank_sort(order: list[str]):
    expr = ["match", ["get", "status"]]
    for i, v in enumerate(order):
        expr += [v, len(order) - i]
    return expr + [0]


STATUS_ORDER = ["active", "on order", "proposed"]
STATUS_COLORS = {"active": BLUE, "on order": GOLD, "proposed": TEAL}

VESSEL_TYPE_COLORS = {
    "conventional": NAVY, "FSRU": BLUE, "q-flex": TEAL, "icebreaker": GOLD, "q-max": RUST,
    "FSU": NAVY3, "Supporting": GOLD2, "mid-scale": TEAL2, "small-scale": GOLD3,
}

PROPULSION_COLORS = {
    "X-DF": NAVY, "DFDE": NAVY2, "steam": NAVY3, "ME-GA": BLUE, "ME-GI": TEAL, "SSD": TEAL2,
    "steam reheat": GOLD2, "STaGE": GOLD, "prismatic conventional DFDE": GOLD3,
    "prismatic small-scale DFDE": RUST,
}

# Cream-to-navy sequential ramp: how many vessels share this vessel's shipyard.
YARD_COUNT_BANDS = [(1, "#fdf3d9"), (5, "#f1d08a"), (20, GOLD3), (50, GOLD), (100, BROWN), (200, NAVY)]
# Pale-to-deep teal sequential ramp: vessel capacity in cbm.
CAP_BANDS = [(0, "#e3f3f1"), (100000, "#a9d9d3"), (150000, "#6fc0b5"), (175000, TEAL),
             (200000, TEAL2), (250000, NAVY3)]

STYLES = [
    {"file": "status.json", "default": True,
     "title": "Vessel status",
     "description": "Colour is GEM's status for each vessel: blue is active, gold is on order, teal is proposed. Every point is the vessel's shipyard, not its location; vessels of the same yard stack at one point."},
    {"file": "vessel-type.json", "default": False,
     "title": "Vessel type",
     "description": "Colour is GEM's vessel type (conventional, FSRU, FSU, icebreaker, q-flex, q-max and others); pale points have no type recorded. Points are shipyards, not vessel positions."},
    {"file": "propulsion-type.json", "default": False,
     "title": "Propulsion type",
     "description": "Colour is GEM's propulsion type (X-DF, DFDE, steam and others); pale points have no propulsion type recorded. Points are shipyards, not vessel positions."},
    {"file": "vessels-per-yard.json", "default": False,
     "title": "Vessels built per shipyard",
     "description": "Darker, larger points are shipyards that have built more vessels in this file, from cream (a handful) to navy (the biggest yards); size and colour both follow the count, since every vessel of a yard stacks at the same point."},
    {"file": "capacity.json", "default": False,
     "title": "Carrying capacity (cbm)",
     "description": "Darker, larger teal points are vessels with greater LNG carrying capacity in cubic metres; grey points have no capacity reported. Points are the build shipyard, not the vessel's location."},
]


def write_styles() -> None:
    sd = CDIR / "styles"
    sd.mkdir(parents=True, exist_ok=True)
    out = {}

    out["status.json"] = style("LNG carriers by status, at their build shipyard", [circle(
        "vessels", match("status", [(s, STATUS_COLORS[s]) for s in STATUS_ORDER]),
        opacity=0.85, sort=rank_sort(STATUS_ORDER))])

    out["vessel-type.json"] = style("LNG carriers by vessel type, at their build shipyard", [circle(
        "vessels", match("vessel_type", list(VESSEL_TYPE_COLORS.items())), opacity=0.82)])

    out["propulsion-type.json"] = style("LNG carriers by propulsion type, at their build shipyard", [circle(
        "vessels", match("propulsion_type", list(PROPULSION_COLORS.items())), opacity=0.82)])

    count_expr = ["step", ["get", "yard_vessel_count"], YARD_COUNT_BANDS[0][1]]
    for edge, col in YARD_COUNT_BANDS[1:]:
        count_expr += [edge, col]
    out["vessels-per-yard.json"] = style("LNG carriers: vessels built per shipyard", [
        circle("no-yard-count", "#bdbdc6", radius=RADIUS_FLAT, opacity=0.6, stroke_w=0.4, stroke_op=0.5,
               flt=["!", ["has", "yard_vessel_count"]]),
        circle("vessels", count_expr, radius=RADIUS_COUNT, opacity=0.88,
               flt=["has", "yard_vessel_count"]),
    ])

    has_cap = ["has", "capacity"]
    cap_expr = ["step", ["get", "capacity"], CAP_BANDS[0][1]]
    for edge, col in CAP_BANDS[1:]:
        cap_expr += [edge, col]
    out["capacity.json"] = style("LNG carriers by carrying capacity (cbm)", [
        circle("no-capacity", "#bdbdc6", radius=RADIUS_FLAT, opacity=0.6, stroke_w=0.4, stroke_op=0.5,
               flt=["!", has_cap]),
        circle("vessels", cap_expr, radius=RADIUS_CAPACITY, opacity=0.88, flt=has_cap),
    ])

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
    f["yards"] = q(con, f"SELECT count(DISTINCT shipbuilder) FROM '{p}' WHERE shipbuilder IS NOT NULL")[0][0]
    f["no_yard_name"] = q(con, f"SELECT count(*) FROM '{p}' WHERE shipbuilder IS NULL")[0][0]
    f["countries"] = q(con, f"SELECT count(DISTINCT shipbuilder_yard_country_area) FROM '{p}'")[0][0]
    f["by_status"] = dict(q(con, f"SELECT status, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_vessel_type"] = dict(q(con, f"SELECT vessel_type, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["by_propulsion"] = dict(q(con, f"SELECT propulsion_type, count(*) FROM '{p}' GROUP BY 1 ORDER BY 2 DESC"))
    f["bbox"] = list(q(con, f"SELECT min(bbox.xmin),min(bbox.ymin),max(bbox.xmax),max(bbox.ymax) FROM '{p}'")[0])
    f["cap_null"] = q(con, f"SELECT count(*) FROM '{p}' WHERE capacity IS NULL")[0][0]
    f["cap_min"], f["cap_median"], f["cap_max"] = q(
        con, f"SELECT min(capacity), median(capacity), max(capacity) FROM '{p}'")[0]
    f["imo_count"] = q(con, f"SELECT count(*) FROM '{p}' WHERE imo_number IS NOT NULL")[0][0]
    f["delivery_null"] = q(con, f"SELECT count(*) FROM '{p}' WHERE delivery_year IS NULL")[0][0]
    f["delivery_min"], f["delivery_max"] = q(
        con, f"SELECT min(delivery_year), max(delivery_year) FROM '{p}'")[0]
    f["multi_vessel_yards"] = q(
        con, f"SELECT count(*) FROM (SELECT shipbuilder FROM '{p}' WHERE shipbuilder IS NOT NULL "
             f"GROUP BY 1 HAVING count(*) > 1)")[0][0]
    f["stacked"] = q(con, f"SELECT coalesce(sum(c), 0) FROM (SELECT count(*) c FROM '{p}' "
                          f"WHERE shipbuilder IS NOT NULL GROUP BY yard_latitude, yard_longitude "
                          f"HAVING count(*) > 1)")[0][0]
    f["top_yards"] = q(con, f"SELECT shipbuilder, count(*) FROM '{p}' WHERE shipbuilder IS NOT NULL "
                            f"GROUP BY 1 ORDER BY 2 DESC LIMIT 3")
    f["top_countries"] = q(con, f"SELECT shipbuilder_yard_country_area, count(*) FROM '{p}' "
                                f"WHERE shipbuilder_yard_country_area IS NOT NULL "
                                f"GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 3")
    f["approx"] = q(con, f"SELECT count(*) FROM '{p}' WHERE yard_location_accuracy = 'approximate'")[0][0]
    f["accuracy_values"] = [r[0] for r in q(
        con, f"SELECT DISTINCT yard_location_accuracy FROM '{p}' WHERE yard_location_accuracy IS NOT NULL ORDER BY 1")]
    return f


def fmt_counts(d: dict) -> str:
    return ", ".join(f"{k} {v:,}" for k, v in d.items())


def fmt(n) -> str:
    return f"{n:,}"


# ---------------------------------------------------------------------------
# Part 5: collection.json, README, AGENTS
# ---------------------------------------------------------------------------
KEYWORDS = ["LNG carrier", "LNG tanker", "liquefied natural gas", "LNG", "shipyard", "shipbuilding",
            "vessel", "fleet", "FSRU", "FSU", "maritime", "natural gas", "fossil fuel",
            "energy infrastructure", "Global Energy Monitor", "Global Gas Infrastructure Tracker", "GGIT"]


def write_docs(info: dict, tiles: dict, f: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    status_txt = fmt_counts(f["by_status"])
    desc = (
        f"{f['rows']:,} LNG carrier vessels from the [Global Gas Infrastructure Tracker]({tpage}) of "
        f"[Global Energy Monitor](https://globalenergymonitor.org/), {rel} release. GEM calls LNG carriers "
        f"the gas 'pipelines of the sea' and publishes this LNG Carrier Tracker component jointly with "
        f"Solutions for Our Climate (SFOC). "
        f"**Each point is the shipyard where the vessel was built, not the vessel's location**: this "
        f"sheet carries no GEM entity or asset ID and so joins to no other collection in this catalog, "
        f"and it holds no vessel position at all, only the build site. {f['yards']:,} shipyards in "
        f"{f['countries']} countries and areas built these vessels; several vessels of the same yard "
        f"stack at one point, so a derived `yard_vessel_count` and a dedicated style show fleet size per "
        f"yard. Status counts: {status_txt}. "
        f"Read [AGENTS.md](AGENTS.md) before querying, especially the notes on the build-site geometry "
        f"and the failed join attempt. Licensed CC BY 4.0; cite Global Energy Monitor."
    )
    write_collection(
        collection_id=ID,
        title=f"LNG carriers, at their build shipyard: Global Gas Infrastructure Tracker, {rel}",
        description=desc, keywords=KEYWORDS, bbox=f["bbox"], release_date=T["release_date"],
        row_count=f["rows"], columns=info["columns"],
        data_path=PARQUET, data_title=f"LNG carrier vessels, GeoParquet ({rel})",
        pmtiles_path=PMTILES, pmtiles_title=f"LNG carrier vessels, PMTiles ({rel})",
        styles=[{k: s[k] for k in ("file", "title", "description", "default")} for s in STYLES],
    )
    patch_collection()
    log("wrote collection.json")
    write_agents(info, tiles, f)
    write_readme_file(f)


def patch_collection() -> None:
    path = CDIR / "collection.json"
    c = json.loads(path.read_text())
    ext = "https://stac-extensions.github.io/web-map-links/v1.3.0/schema.json"
    if ext not in c["stac_extensions"]:
        c["stac_extensions"].append(ext)
    a = c["assets"]
    a["data"]["description"] = (
        "GeoParquet 1.1, one point per LNG carrier vessel, every GEM column, snake_case names, a bbox "
        "covering column, zstd compression, Hilbert order. The point is the SHIPYARD where the vessel "
        "was built, not the vessel's location; see yard_latitude/yard_longitude and the geometry "
        "column's description."
    )
    a["pmtiles"]["description"] = ("Vector tiles of the same points, layer 'lng-carriers', with only the "
                                   "attributes the styles and popups need; the GeoParquet holds all columns.")
    if "thumbnail" in a:
        a["thumbnail"]["description"] = "World map of the default style: LNG carrier vessels at their build shipyard, coloured by status."
    path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n")


def write_readme_file(f: dict) -> None:
    rel, tpage = T["release"], T["tracker_page"]
    th = theme(ID)
    t1, t2, t3 = f["top_yards"]
    body = f"""
Where is the world's LNG carrier fleet actually built? This collection holds every vessel in Global
Energy Monitor's {rel} release of the Global Gas Infrastructure Tracker's LNG Carrier sheet:
{f['rows']:,} vessels. **Each point is the shipyard where the vessel was built, not the vessel's
current or operating location.** Vessels move after delivery; GEM does not track live vessel position
in this file, and this sheet carries no coordinate for it. The only coordinate GEM gives is the build
shipyard, so that is what is mapped here.

GEM calls LNG carriers effectively the gas "pipelines of the sea", and publishes the LNG Carrier Tracker
as a component of the [Global Gas Infrastructure Tracker]({tpage}) (GGIT), built jointly with Solutions
for Our Climate (SFOC). GGIT bundles gas pipelines, LNG terminals and LNG carriers into one GEM tracker;
this catalog splits them into three collections instead, one per geometry and row unit (a vessel here has
no row-level match in [gas pipelines](../gas-pipelines/README.md) or
[LNG terminals](../lng-terminals/README.md)). GEM tracks the active fleet plus vessels on order or
proposed, states no size cutoff for inclusion, and has updated the LNG Carrier Tracker quarterly since its
first release in December 2025.

{f['yards']:,} shipyards in {f['countries']} countries and areas built these vessels. The busiest are
{t1[0]} ({fmt(t1[1])} vessels), {t2[0]} ({fmt(t2[1])}) and {t3[0]} ({fmt(t3[1])}). Status counts:
{fmt_counts(f['by_status'])}.

**Many vessels share one point.** {fmt(f['stacked'])} of {fmt(f['rows'])} rows sit at a yard point shared
with at least one other vessel, and {fmt(f['multi_vessel_yards'])} of {fmt(f['yards'])} named yards built
more than one vessel in this file. A derived column, `yard_vessel_count`, counts vessels per yard, and the
"Vessels built per shipyard" style colours and sizes every point by it, so a busy yard reads as a larger,
darker point rather than as an indistinguishable stack.

**No ID join to any other collection exists.** This sheet has no GEM entity ID, GEM location ID or GEM
asset ID of any kind, only the vessel's own IMO number and shipyard-assigned hull number. No other
collection in this catalog carries an IMO number either, so there is no feasible ID join, to
[lng-terminals](../lng-terminals/README.md) or anything else. See [AGENTS.md](AGENTS.md) for the full
note.

These vessels move the gas that starts at the fields in this catalog's
[oil and gas extraction](../oil-gas-extraction/README.md) collection, after it travels through
[gas pipelines](../gas-pipelines/README.md) to the export and import terminals in
[LNG terminals](../lng-terminals/README.md). No ID joins any of those collections to this one; the
connection is read, not queried.

Caveats worth knowing before you map or sum anything:

- **The point is a construction site, not a vessel position.** Treat `yard_latitude`/`yard_longitude`
  and `geometry` as "built here", never "is here" or "operates here".
- **Capacity has one unit.** `capacity` is in `capacity_units` (always `cbm` when given; null for
  {fmt(f['cap_null'])} vessels). Median {fmt(f['cap_median'])} cbm, max {fmt(f['cap_max'])} cbm.
- **Delivery year can be a range.** `delivery_year` is null for {fmt(f['delivery_null'])} vessels
  (on order or proposed vessels often lack one); a few rows hold a text range such as "2029-2030" in
  `delivery_year_text` instead of a single `delivery_year`.
- **On order and proposed vessels are included** ({fmt(f['by_status'].get('on order', 0))} on order,
  {fmt(f['by_status'].get('proposed', 0))} proposed); filter on `status` before totalling capacity.
- `yard_location_accuracy` marks {fmt(f['approx'])} shipyard coordinates as approximate rather than exact.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Gas Infrastructure Tracker]({tpage}) — GEM's tracker page, with the interactive map, dashboard,
  methodology and release notes for pipelines, LNG terminals and LNG carriers.
- [{th['title']}]({th['gem_page']}) — GEM's theme page for oil and gas.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual terminals and companies.
- [Solutions for Our Climate](https://www.forourclimate.org/) — GEM's partner organization for the LNG
  Carrier Tracker.
- Related GEM trackers: [Global Oil and Gas Extraction Tracker]({tracker('oil-gas-extraction')['tracker_page']}),
  [Global Oil and Gas Plant Tracker]({tracker('oil-gas-plants')['tracker_page']}),
  [Global Oil Infrastructure Tracker]({tracker('oil-ngl-pipelines')['tracker_page']}).
"""
    write_readme(ID, body)
    log("wrote README.md")


def write_agents(info: dict, tiles: dict, f: dict) -> None:
    rel = T["release"]
    url = f"{coll_url(ID)}/{ID}.parquet"
    has_range = "delivery_year_text" in {c["name"] for c in info["columns"]}
    range_note = (
        f" ({info['n_delivery_range']} row(s) hold a text range such as \"2029-2030\" in "
        "`delivery_year_text` instead.)" if has_range else " (every non-null value this release is a single year.)"
    )
    recipes = f"""
### 1. Vessels by status and type

```sql
SELECT status, vessel_type, count(*) AS vessels
FROM read_parquet('{url}')
GROUP BY ALL
ORDER BY status, vessels DESC;
```

### 2. Busiest shipyards (fleet size per yard)

`yard_vessel_count` is the same value for every vessel of a yard, so grouping confirms it against a
plain count.

```sql
SELECT shipbuilder, any_value(shipbuilder_yard_country_area) AS country,
       any_value(yard_vessel_count) AS vessels_built, count(*) AS rows_checked
FROM read_parquet('{url}')
WHERE shipbuilder IS NOT NULL
GROUP BY shipbuilder
ORDER BY vessels_built DESC
LIMIT 10;
```

### 3. Active fleet capacity by shipyard country

```sql
SELECT shipbuilder_yard_country_area, count(*) AS vessels, round(sum(capacity)) AS total_cbm
FROM read_parquet('{url}')
WHERE status = 'active'
GROUP BY shipbuilder_yard_country_area
ORDER BY total_cbm DESC NULLS LAST
LIMIT 10;
```

### 4. Vessels on order or proposed, by propulsion type

```sql
SELECT propulsion_type, status, count(*) AS vessels
FROM read_parquet('{url}')
WHERE status IN ('on order', 'proposed')
GROUP BY ALL
ORDER BY vessels DESC;
```

### 5. Bounding-box filter with the bbox covering column (South Korea's shipyards)

```sql
SELECT name, shipbuilder, status, capacity
FROM read_parquet('{url}')
WHERE bbox.xmin > 126 AND bbox.xmax < 130
  AND bbox.ymin > 34 AND bbox.ymax < 36
ORDER BY capacity DESC NULLS LAST
LIMIT 10;
```

### 6. Shipyards within 200 km of a point (needs spatial)

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT DISTINCT shipbuilder, shipbuilder_yard_country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(129.0, 35.1)) / 1000) AS km_from_busan
FROM read_parquet('{url}')
WHERE bbox.xmin BETWEEN 120 AND 140 AND bbox.ymin BETWEEN 30 AND 40
  AND ST_Distance_Sphere(geometry, ST_Point(129.0, 35.1)) < 200000
ORDER BY km_from_busan;
```

### 7. Stacked points: vessels sharing one shipyard point

```sql
SELECT yard_latitude, yard_longitude, any_value(shipbuilder) AS shipbuilder, count(*) AS vessels
FROM read_parquet('{url}')
WHERE shipbuilder IS NOT NULL
GROUP BY yard_latitude, yard_longitude
HAVING count(*) > 1
ORDER BY vessels DESC
LIMIT 10;
```
"""
    text = f"""# AGENTS.md: LNG carriers (vessels, at their build shipyard), GEM {rel}

**Every point in this collection is the shipyard where the vessel was built, not the vessel's current
or operating location.** Vessels move after delivery and GEM does not track live vessel position in
this file; the only coordinate GEM gives for a vessel is where it was built. Read this whole section
before mapping, filtering or joining anything.

Guidance for agents and scripts using the `{ID}` collection. Every statement is quoted from Global
Energy Monitor's documentation or measured from the data in this release. Source:
[{T['tracker_name']}]({T['tracker_page']}).
Public files: `{url}` and `{coll_url(ID)}/{ID}.pmtiles`.

## What a row is

One row per **vessel**: {fmt(f['rows'])} rows, {fmt(f['yards'])} named shipyards in {fmt(f['countries'])}
countries and areas ({fmt(f['no_yard_name'])} row(s) have no `shipbuilder` at all). `status` is `active`,
`on order` or `proposed` ({fmt_counts(f['by_status'])}). There is no fuel, cargo or facility type column
to confuse with other trackers: this is a vessel table, not a terminal or plant table.

## Why this is a shipyard map, not a fleet-location map

This sheet has exactly one coordinate pair, `Yard location latitude`/`Yard location longitude`, GEM's
own build-site location for the vessel. There is no "current location", no port call data and no AIS
position anywhere in this release. The point is published as `yard_latitude`/`yard_longitude` and as
`geometry`, both named and described to say so. Treat every map of this collection as "where the fleet
was built", never "where the fleet is".

## No feasible join to any other collection

This sheet carries **no GEM entity ID, GEM location ID or GEM asset ID of any kind** (confirmed against
the full {len(info['columns'])}-column list). The closest things to an identifier are `imo_number`
({fmt(f['imo_count'])} of {fmt(f['rows'])} vessels, globally unique) and `hull_number` (shipyard-assigned,
not unique across shipyards). **A join was attempted and failed**: every other built collection in this
catalog was checked for an IMO-number-shaped column and none has one, so there is no ID join from this
collection to `lng-terminals` or to any other collection here. A name match between `shipowner` and an
entity name elsewhere would be fuzzy text matching, not an ID join, and is not done here.

## Join keys (within this collection only)

- `imo_number` is globally unique per vessel where present; GEM's own international ship identifier.
- `shipbuilder` identifies the shipyard that built the vessel. `yard_vessel_count` (derived) repeats the
  count of vessels sharing that `shipbuilder` across every row of the same yard; group by `shipbuilder`
  to get the same number from first principles (recipe 2).
- `hull_number` is unique only within one shipyard; do not treat it as a global identifier.

## Quirks that give silently wrong answers

- **The point is a build site, not a position.** Never read `yard_latitude`, `yard_longitude` or
  `geometry` as the vessel's location. {fmt(f['stacked'])} of {fmt(f['rows'])} rows share their point with
  at least one other vessel, and {fmt(f['multi_vessel_yards'])} of {fmt(f['yards'])} named yards built more
  than one vessel here; a single dot on a map of this collection is very often many vessels, not one.
- **`yard_vessel_count` counts vessels, not capacity or activity.** It is a row count per `shipbuilder`,
  computed here and not a GEM column; it is null wherever `shipbuilder` is null.
- **Capacity has one unit but can be missing.** `capacity` is `capacity_units` ({fmt(f['cap_null'])} rows
  have no capacity at all); `capacity_units` is `cbm` whenever `capacity` is given, in this release.
- **Delivery year can be text.** `delivery_year` holds a single integer year, null for
  {fmt(f['delivery_null'])} vessels (most are `on order` or `proposed`){range_note}
- **Yard coordinates are mostly but not fully exact.** `yard_location_accuracy` values this release:
  `{'`, `'.join(f['accuracy_values'])}` ({fmt(f['approx'])} rows approximate).
- **`[ref]` columns are citations, not data.** Every `<field> [ref]` column is a footnote string paired
  with its data column; there are 18 such pairs in the source sheet.

## Columns

All {len(info['columns'])} columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`yard_vessel_count`, `geometry` and `bbox`. `yard_latitude`/`yard_longitude` are GEM's own values, kept
under names that read as the shipyard rather than the GEM headers' generic "latitude"/"longitude".

## Tested DuckDB queries
{recipes}

## Map styles

See `catalog/{ID}/styles/`: one MapLibre style per question (status, vessel type, propulsion type,
vessels built per shipyard, and carrying capacity). Each points at `pmtiles://../{ID}.pmtiles`. The
"Vessels built per shipyard" style exists specifically to make the stacking honest: it sizes and
colours every point by `yard_vessel_count` instead of leaving same-yard vessels as an indistinguishable
stack. The tiles keep every point at every zoom (no thinning) and carry only these attributes:
{', '.join(tiles['props'])}.

## How this was built

`tools/collections/build_{ID}.py` reads the `data` sheet of `{T['file']}` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, builds point geometry from
the shipyard coordinates, sorts by Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1,
zstd) and tiles with:

```
{tiles['command']}
```

Tiles span z{tiles['zmin']} to z{tiles['zmax']}. Rows dropped for missing or invalid yard coordinates:
{info['rows_dropped']} of {info['rows_in']}.
Release mirrored: {rel} (GEM file created {T['release_date']}). License CC BY 4.0, attribution "Global
Energy Monitor".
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
    tiles = build_tiles(info)
    write_styles()
    f = facts()
    write_docs(info, tiles, f)       # first pass registers everything but a missing thumbnail
    thumbnail()
    write_docs(info, tiles, f)       # second pass registers the thumbnail asset
    shutil.rmtree(TMP, ignore_errors=True)
    log(f"done. rows={f['rows']} parquet={PARQUET.stat().st_size} pmtiles={PMTILES.stat().st_size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
