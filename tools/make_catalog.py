#!/usr/bin/env python3
"""Write the root catalog, the six thematic subcatalogs, and their docs.

GEM groups its own trackers into six themes on its website. This catalog uses
the same six, in GEM's order, so a reader who knows GEM's site finds the same
shape here. Each theme is a Portolan subcatalog at `catalog/<slug>/`, and every
collection lives under its theme at `catalog/<slug>/<id>/`.

Run after any collection build:

    python3 tools/make_catalog.py
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gemcommon import (  # noqa: E402
    CATALOG, GEM_HOME, GEM_LICENSE_PAGE, LICENSE_URL, PORTOLAN_SCHEMA, PUBLIC_BASE,
    REPO, ROOT_TITLE, browser_url, coll_path, icon_link, nav_markdown,
    navigation_links, registry,
)

TITLE = ROOT_TITLE
DESCRIPTION = (
    "Asset-level data on the world's energy infrastructure from "
    "[Global Energy Monitor](https://globalenergymonitor.org/) (GEM), mirrored as "
    "cloud-native GeoParquet and PMTiles with map styles. Every power plant of every "
    "fuel, the coal mines and oil and gas fields that supply them, the pipelines, "
    "terminals and carriers that move the fuel, the steel, cement, iron ore and "
    "chemical plants that burn it, the methane they leak, and the companies and banks "
    "behind them. One collection per GEM tracker release, grouped into the same six "
    "themes GEM uses on its own site. Each row carries status, capacity, owner, "
    "location and GEM's own IDs, which join across every tracker here. GEM researches "
    "each record from government filings, company reports, satellite imagery and news, "
    "and releases the data under CC BY 4.0. This is a mirror. GEM's tracker pages are "
    "the authoritative source and the place to download the original workbooks. Read "
    "the [agent guide](AGENTS.md) before you query."
)


def main() -> int:
    reg = registry()
    themes = reg["themes"]
    built = [t for t in reg["collections"]
             if (CATALOG / coll_path(t["id"]) / "collection.json").exists()]
    colls = {t["id"]: json.loads((CATALOG / coll_path(t["id"]) / "collection.json").read_text())
             for t in built}
    by_theme = {th["slug"]: [t for t in built if t["theme"] == th["slug"]] for th in themes}
    live = [th for th in themes if by_theme[th["slug"]]]
    updated = max((c["updated"] for c in colls.values()), default=None) or \
        dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    total_rows = sum(c["table:row_count"] for c in colls.values())

    # ---------------- the six thematic subcatalogs -------------------------
    for th in live:
        slug, members = th["slug"], by_theme[th["slug"]]
        sub_title = f"{th['title']} trackers"
        rel = f"{slug}/catalog.json"
        links = [
            {"rel": "root", "href": "../catalog.json", "type": "application/json", "title": TITLE},
            {"rel": "parent", "href": "../catalog.json", "type": "application/json", "title": TITLE},
            {"rel": "self", "href": f"{PUBLIC_BASE}/{rel}", "type": "application/json",
             "title": sub_title},
            icon_link("../", slug, f"{sub_title} icon"),
            {"rel": "describedby", "href": "./README.md", "type": "text/markdown",
             "title": f"{sub_title} README"},
            {"rel": "agents", "href": "./AGENTS.md", "type": "text/markdown",
             "title": f"{sub_title} agent guide"},
            {"rel": "via", "href": th["gem_page"], "type": "text/html",
             "title": f"{th['title']}, Global Energy Monitor (theme page)"},
            {"rel": "license", "href": LICENSE_URL, "type": "text/html",
             "title": "Creative Commons Attribution 4.0 International"},
            *navigation_links(rel, sub_title),
        ]
        for t in members:
            links.append({"rel": "child", "href": f"./{t['id']}/collection.json",
                          "type": "application/json", "title": colls[t["id"]]["title"]})
        sub = {
            "type": "Catalog",
            "stac_version": "1.1.0",
            "stac_extensions": [PORTOLAN_SCHEMA],
            "id": slug,
            "title": sub_title,
            "description": th["description"],
            "updated": updated,
            "links": links,
        }
        d = CATALOG / slug
        d.mkdir(parents=True, exist_ok=True)
        (d / "catalog.json").write_text(json.dumps(sub, indent=2, ensure_ascii=False) + "\n")

        rows = "\n".join(
            f"| [{colls[t['id']]['title']}]({browser_url(coll_path(t['id']) + '/collection.json')}) | "
            f"[{t['tracker_name']}]({t['tracker_page']}) | {t['release']} | "
            f"{colls[t['id']]['table:row_count']:,} | "
            f"[README]({t['id']}/README.md) · [agent guide]({t['id']}/AGENTS.md) |"
            for t in members)
        theme_rows = sum(colls[t["id"]]["table:row_count"] for t in members)
        others = "\n".join(
            f"- [{o['title']} trackers](../{o['slug']}/README.md), "
            f"{len(by_theme[o['slug']])} collection{'s' if len(by_theme[o['slug']]) != 1 else ''}"
            for o in live if o["slug"] != slug)
        (d / "README.md").write_text(f"""# {sub_title}

{nav_markdown(rel)}

{th['description']}

GEM's own theme page is [{th['title']}]({th['gem_page']}), which links the
trackers, the dashboards and GEM's research on this theme.

## Collections

| Collection | GEM tracker | Release mirrored | Rows | Docs |
|---|---|---|---|---|
{rows}

{len(members)} collection{'s' if len(members) != 1 else ''}, {theme_rows:,} rows.
Each one has a GeoParquet file you can query in place over HTTP, a PMTiles
file for maps, and at least three map styles. Open one in the
[data browser]({browser_url(rel)}) to see the styles and download the files.

## The other themes

{others}

## License and attribution

All data: © Global Energy Monitor, [CC BY 4.0]({LICENSE_URL}). Each collection's
README gives GEM's recommended citation for that tracker and links the tracker
page to download the original workbook. GEM does not endorse this mirror.
See the [catalog README](../README.md) for the full statement.
""")

        agent_rows = "\n".join(
            f"| `{coll_path(t['id'])}` | {colls[t['id']]['title']} | "
            f"{colls[t['id']]['table:row_count']:,} | "
            f"`{PUBLIC_BASE}/{coll_path(t['id'])}/{Path(colls[t['id']]['assets']['data']['href']).name}` |"
            for t in members)
        (d / "AGENTS.md").write_text(f"""# AGENTS.md — {sub_title}

Guidance for AI agents and automated clients working with GEM's {th['title'].lower()}
trackers. This page lists what the theme holds. The column-level detail, the
join keys and the tested queries are in each collection's own `AGENTS.md`, and
the rules that hold across the whole catalog are in the
[catalog agent guide](../AGENTS.md). Read both before you query.

Self: `{PUBLIC_BASE}/{rel}`

## What this subcatalog holds

| id | Collection | Rows | GeoParquet |
|---|---|---|---|
{agent_rows}

Every collection id here is its path from the catalog root, as the Portolan
spec requires for a nested collection. So the id is `{coll_path(members[0]['id'])}`,
not `{members[0]['id']}`.

## Before you query

- Read the collection's `AGENTS.md`. It names the join keys, the status
  vocabulary, the unit of each row and the quirks that give wrong answers.
- Rows are not always facilities. Several trackers hold one row per unit,
  phase or segment. Group by the facility ID before you count facilities.
- Status vocabularies differ between trackers. Never compare status strings
  across collections without mapping them first.
- Query the GeoParquet for analysis. The PMTiles files carry a subset of
  columns for map rendering only.

## Source

GEM's theme page: [{th['title']}]({th['gem_page']}). GEM produces every
tracker here and is the authoritative source. All data is CC BY 4.0.
""")

    # ---------------- the root catalog ------------------------------------
    links = [
        {"rel": "self", "href": f"{PUBLIC_BASE}/catalog.json", "type": "application/json",
         "title": TITLE},
        {"rel": "root", "href": "./catalog.json", "type": "application/json", "title": TITLE},
        icon_link("./", "catalog", "Global Energy Monitor trackers catalog icon"),
        {"rel": "describedby", "href": "./README.md", "type": "text/markdown",
         "title": "Catalog README"},
        {"rel": "agents", "href": "./AGENTS.md", "type": "text/markdown",
         "title": "Catalog agent guide"},
        {"rel": "via", "href": "https://globalenergymonitor.org/download-data", "type": "text/html",
         "title": "Global Energy Monitor download page (upstream source)"},
        {"rel": "license", "href": LICENSE_URL, "type": "text/html",
         "title": "Creative Commons Attribution 4.0 International"},
        *navigation_links("catalog.json", TITLE),
    ]
    for th in live:
        links.append({"rel": "child", "href": f"./{th['slug']}/catalog.json",
                      "type": "application/json", "title": f"{th['title']} trackers"})

    cat = {
        "type": "Catalog",
        "stac_version": "1.1.0",
        "stac_extensions": [PORTOLAN_SCHEMA],
        "id": "global-energy-monitor-catalog",
        "title": TITLE,
        "description": DESCRIPTION,
        "updated": updated,
        "links": links,
    }
    (CATALOG / "catalog.json").write_text(json.dumps(cat, indent=2, ensure_ascii=False) + "\n")

    theme_sections = "\n\n".join(
        f"### [{th['title']}]({th['slug']}/README.md)\n\n{th['blurb']}\n\n"
        "| Collection | GEM tracker | Release | Rows | Docs |\n|---|---|---|---|---|\n"
        + "\n".join(
            f"| [{colls[t['id']]['title']}]({browser_url(coll_path(t['id']) + '/collection.json')}) | "
            f"[{t['tracker_name']}]({t['tracker_page']}) | {t['release']} | "
            f"{colls[t['id']]['table:row_count']:,} | "
            f"[README]({coll_path(t['id'])}/README.md) · "
            f"[agent guide]({coll_path(t['id'])}/AGENTS.md) |"
            for t in by_theme[th["slug"]])
        for th in live)
    pending = "\n".join(
        f"- [{t['tracker_name']}]({t['tracker_page']}), {t['release']} — would sit under "
        f"[{next(x['title'] for x in themes if x['slug'] == t['theme'])}]({t['theme']}/README.md)"
        for t in reg["collections"] if t not in built)
    readme = f"""# {TITLE}

{nav_markdown('catalog.json')}

{DESCRIPTION}

{len(colls)} collections, {total_rows:,} rows, in {len(live)} themes.

## Collections by theme

{theme_sections}

Each collection has a GeoParquet file you can query in place over HTTP range
requests, a PMTiles file for maps, and at least three map styles. Open one in
the [data browser]({browser_url('catalog.json')}) to see the styles and
download the files.

## Not yet mirrored

These GEM trackers are candidates for later collections. Their workbooks state
CC BY 4.0, with one exception to keep out of any mirror: the Global Methane
Emitters Tracker's "Plumes" tab is CC BY-NC-SA 4.0 and also subject to Carbon
Mapper's terms.

{pending}

## License and attribution

All data: © Global Energy Monitor, [CC BY 4.0]({LICENSE_URL}), as stated in
each workbook's About sheet and on GEM's [license page]({GEM_LICENSE_PAGE}).
One caveat GEM itself makes: in the power plants and solar collections, solar
records that carry a TransitionZero ID were partly sourced from TransitionZero's
Solar Asset Mapper under CC BY-NC 4.0, and records with a wiki-solar ID partly
from a proprietary dataset. Both are flagged per row; see the
[power plants agent guide](energy-transition/power-plants/AGENTS.md).
Each collection's README gives GEM's recommended citation for that tracker.
GEM does not endorse this mirror. The original workbooks are not redistributed
here: download them from GEM's tracker pages, which ask for a short
registration so GEM can see who uses its research.

Catalog metadata, styles and tooling: Apache-2.0, maintained in
[{REPO.removeprefix('https://')}]({REPO}). Report a problem with the mirror in
the [issue tracker]({REPO}/issues); report a problem with a record to
[GEM]({GEM_HOME}) through the error form on its tracker page.
"""
    (CATALOG / "README.md").write_text(readme)

    coll_rows = "\n".join(
        f"| `{coll_path(t['id'])}` | {colls[t['id']]['title']} | "
        f"{colls[t['id']]['table:row_count']:,} | "
        f"`{PUBLIC_BASE}/{coll_path(t['id'])}/"
        f"{Path(colls[t['id']]['assets']['data']['href']).name}` |"
        for th in live for t in by_theme[th["slug"]])
    theme_list = "\n".join(
        f"- `{th['slug']}/catalog.json` — {th['title']} trackers, "
        f"{len(by_theme[th['slug']])} collection"
        f"{'s' if len(by_theme[th['slug']]) != 1 else ''} "
        f"([agent guide]({th['slug']}/AGENTS.md))"
        for th in live)
    first = coll_path(built[0]["id"])
    first_file = Path(colls[built[0]["id"]]["assets"]["data"]["href"]).name
    agents = f"""# AGENTS.md — {TITLE}

Guidance for AI agents and automated clients. Every claim here is quoted from
GEM's workbooks and tracker pages or measured from the published data. Each
collection's own `AGENTS.md` has the column-level detail, join keys and tested
queries; read it before querying that collection.

Root: `{PUBLIC_BASE}/catalog.json`

## Shape of the catalog

The root holds six thematic subcatalogs, the same six themes GEM uses on its
own website, and every collection sits under its theme:

{theme_list}

A collection's id is its path from the catalog root, which is what the Portolan
spec requires for a nested collection. The coal mines collection has the id
`coal/coal-mines` and its files live under
`{PUBLIC_BASE}/coal/coal-mines/`.

## What this catalog holds

| id | Collection | Rows | GeoParquet |
|---|---|---|---|
{coll_rows}

{len(colls)} collections, {total_rows:,} rows. Each collection is one GEM
tracker release, converted from GEM's Excel, GeoPackage or shapefile download.
The mirrored release is in each collection's `gem:release` field and README.

## How to read it

GeoParquet 1.1, CRS84 (longitude/latitude, EPSG:4326 axis order), WKB
`geometry` plus a `bbox` covering struct, Hilbert-sorted and zstd-compressed.
DuckDB reads it in place over HTTP range requests:

<!-- no-test -->
```sql
INSTALL spatial; LOAD spatial;
SELECT * FROM read_parquet('{PUBLIC_BASE}/{first}/{first_file}')
WHERE bbox.xmin > 5 AND bbox.xmax < 15 AND bbox.ymin > 45 AND bbox.ymax < 55
LIMIT 10;
```

The PMTiles files are for maps and carry only a subset of columns; query the
GeoParquet for analysis.

## Join keys across trackers

GEM IDs are stable across its trackers and releases:

- `gem_unit_phase_id` and `gem_location_id` in power plants, `gem_mine_id` in
  coal mines, `project_id` in gas pipelines, and `projectid`/`unitid` in LNG
  terminals. Each collection's guide names its keys exactly.
- `E…` GEM Entity IDs in owner and parent columns join to the
  `finance-and-corporates/energy-ownership` collection, which mirrors GEM's
  [Global Energy Ownership Tracker](https://globalenergymonitor.org/projects/global-energy-ownership-tracker/)
  and is the ownership hub for every asset here. Several owners share one cell,
  separated by `;` with percentage shares in brackets; split before joining.
- The ownership collection repeats one coal mine's rollup across that mine's
  separate phase points. Count assets with `count(DISTINCT …)`, never
  `count(*)`. Its agent guide states the exact numbers.

## Quirks that produce silently wrong answers

- Rows are units or phases, not plants, in power plants and LNG terminals:
  group by the location or project ID before counting facilities.
- GEM status vocabularies differ by tracker (for example
  `shelved - inferred 2 y` in power plants, capitalised `Operating` in coal
  mines). Never compare status strings across collections without mapping.
- `approximate` locations can be kilometres off; filter on the accuracy
  column for site-level work.
- Capacity units differ by tracker (MW, Mtpa, bcm/y, tonnes per year); LNG and
  pipeline raw capacity columns mix units, so use GEM's normalised columns.
- Some rows carry no usable coordinate. A builder keeps every such row with a
  NULL `geometry`, so `table:row_count` equals GEM's own row count and the
  attributes stay queryable. The tiles carry only the rows with geometry. Each
  collection's README states all three numbers.
- Licensing: all data is CC BY 4.0, but GEM notes that solar rows with a
  TransitionZero ID derive partly from a CC BY-NC 4.0 source and rows with a
  wiki-solar ID from a proprietary dataset. Power plants and solar flag both
  with `transitionzero_sourced` and `wikisolar_sourced`; exclude them for
  commercial redistribution if that matters to you.
- The Global Methane Emitters Tracker's "Plumes" tab is CC BY-NC-SA 4.0 plus
  Carbon Mapper terms. It is not mirrored here and must not be.

## Freshness

GEM releases each tracker once or twice a year. A weekly job compares every
mirrored release with the tracker page and opens an issue in
[the repository]({REPO}) when GEM publishes a newer one.
"""
    (CATALOG / "AGENTS.md").write_text(agents)
    print(f"wrote catalog.json with {len(live)} subcatalog(s) and "
          f"{len(colls)} collection(s), {total_rows:,} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
