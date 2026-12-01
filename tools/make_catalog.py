#!/usr/bin/env python3
"""Write the root catalog.json, README.md and AGENTS.md from tools/sources.json.

Child links come from the collections that exist under catalog/. Run after
any collection build:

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
    REPO, browser_url, nav_markdown, navigation_links, registry,
)

TITLE = "Global Energy Monitor trackers"
DESCRIPTION = (
    "Asset-level data on the world's energy infrastructure from "
    "[Global Energy Monitor](https://globalenergymonitor.org/) (GEM), mirrored as "
    "cloud-native GeoParquet and PMTiles with map styles. Each collection is one GEM "
    "tracker release: power plants of every fuel, coal mines with mapped mine "
    "boundaries, gas pipelines and LNG terminals, each with status, capacity, owner "
    "and GEM's own IDs for joining across trackers. GEM researches every record from "
    "government, company and media sources and releases the data under CC BY 4.0. "
    "This is a mirror; GEM's tracker pages are the authoritative source and the "
    "place to download the original workbooks. Read the [agent guide](AGENTS.md) "
    "before you query."
)


def main() -> int:
    reg = registry()["collections"]
    built = [t for t in reg if (CATALOG / t["id"] / "collection.json").exists()]
    colls = [json.loads((CATALOG / t["id"] / "collection.json").read_text()) for t in built]
    updated = max((c["updated"] for c in colls), default=None) or \
        dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    links = [
        {"rel": "self", "href": f"{PUBLIC_BASE}/catalog.json", "type": "application/json", "title": TITLE},
        {"rel": "root", "href": "./catalog.json", "type": "application/json", "title": TITLE},
        {"rel": "describedby", "href": "./README.md", "type": "text/markdown", "title": "Catalog README"},
        {"rel": "agents", "href": "./AGENTS.md", "type": "text/markdown", "title": "Catalog agent guide"},
        {"rel": "via", "href": "https://globalenergymonitor.org/download-data", "type": "text/html",
         "title": "Global Energy Monitor download page (upstream source)"},
        {"rel": "license", "href": LICENSE_URL, "type": "text/html",
         "title": "Creative Commons Attribution 4.0 International"},
        *navigation_links("catalog.json", TITLE),
    ]
    for c in colls:
        links.append({"rel": "child", "href": f"./{c['id']}/collection.json",
                      "type": "application/json", "title": c["title"]})

    cat = {
        "type": "Catalog",
        "stac_version": "1.1.0",
        "stac_extensions": [PORTOLAN_SCHEMA],
        "id": "global-energy-monitor",
        "title": TITLE,
        "description": DESCRIPTION,
        "updated": updated,
        "links": links,
    }
    (CATALOG / "catalog.json").write_text(json.dumps(cat, indent=2, ensure_ascii=False) + "\n")

    rows = "\n".join(
        f"| [{c['title']}]({browser_url(c['id'] + '/collection.json')}) | "
        f"{t['tracker_name']} | {t['release']} | "
        f"[README]({c['id']}/README.md) · [agent guide]({c['id']}/AGENTS.md) · [GEM page]({t['tracker_page']}) |"
        for c, t in zip(colls, built)
    )
    pending = "\n".join(
        f"- [{t['tracker_name']}]({t['tracker_page']}), {t['release']}" for t in reg if t not in built
    )
    readme = f"""# {TITLE}

{nav_markdown('catalog.json')}

{DESCRIPTION.replace('[agent guide](AGENTS.md)', '[agent guide](AGENTS.md)')}

## Collections

| Collection | GEM tracker | Release mirrored | Docs |
|---|---|---|---|
{rows}

Each collection has a GeoParquet file you can query in place, a PMTiles file
for maps, and at least three map styles. Open one in the
[data browser]({browser_url('catalog.json')}) to see the styles and download
the files.

## Not yet mirrored

These GEM trackers are candidates for later collections. Their workbooks state
CC BY 4.0, with one exception to keep out of any mirror: the Global Methane
Emitters Tracker's "Plumes" tab is CC BY-NC-SA 4.0 and also subject to Carbon
Mapper's terms.

{pending}

## License and attribution

All data: © Global Energy Monitor, [CC BY 4.0]({LICENSE_URL}), as stated in
each workbook's About sheet and on GEM's [license page]({GEM_LICENSE_PAGE}).
One caveat GEM itself makes: in the power plants collection, solar records
that carry a TransitionZero ID were partly sourced from TransitionZero's Solar
Asset Mapper under CC BY-NC 4.0, and records with a wiki-solar ID partly from a
proprietary dataset. Both are flagged per row; see that collection's
[agent guide](power-plants/AGENTS.md).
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
        f"| `{c['id']}` | {c['title']} | `{PUBLIC_BASE}/{c['id']}/{c['assets']['data']['href'][2:]}` | "
        f"[{c['id']}/AGENTS.md]({c['id']}/AGENTS.md) |"
        for c in colls
    )
    first = colls[0]["id"] if colls else "power-plants"
    agents = f"""# AGENTS.md — {TITLE}

Guidance for AI agents and automated clients. Every claim here is quoted from
GEM's workbooks and tracker pages or measured from the published data. Each
collection's own [AGENTS.md] has the column-level detail, join keys and tested
queries; read it before querying that collection.

Root: `{PUBLIC_BASE}/catalog.json`

## What this catalog holds

| id | Collection | GeoParquet | Guide |
|---|---|---|---|
{coll_rows}

Each collection is one GEM tracker release, converted from GEM's Excel or
GeoPackage download. Row counts are in each collection's `table:row_count`;
the mirrored release is in its `gem:release` field and README.

## How to read it

GeoParquet 1.1, CRS84 (longitude/latitude, EPSG:4326 axis order), WKB
`geometry` plus a `bbox` covering struct, Hilbert-sorted and zstd-compressed.
DuckDB reads it in place over HTTP range requests:

<!-- no-test -->
```sql
INSTALL spatial; LOAD spatial;
SELECT * FROM read_parquet('{PUBLIC_BASE}/{first}/{first}.parquet')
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
  [Global Energy Ownership Tracker](https://globalenergymonitor.org/projects/global-energy-ownership-tracker/)
  (not yet mirrored here). Several owners share one cell, separated by `;`
  with percentage shares in brackets; split before joining.

## Quirks that produce silently wrong answers

- Rows are units or phases, not plants, in power plants and LNG terminals:
  group by the location or project ID before counting facilities.
- GEM status vocabularies differ by tracker (for example
  `shelved - inferred 2 y` in power plants, capitalised `Operating` in coal
  mines). Never compare status strings across collections without mapping.
- `approximate` locations can be kilometres off; filter on the accuracy
  column for site-level work.
- Capacity units differ by tracker (MW, Mtpa, bcm/y); LNG and pipeline raw
  capacity columns mix units, so use GEM's normalised columns.
- Licensing: all data is CC BY 4.0, but GEM notes that solar rows with a
  TransitionZero ID derive partly from a CC BY-NC 4.0 source and rows with a
  wiki-solar ID from a proprietary dataset. Power plants flags both with
  `transitionzero_sourced` and `wikisolar_sourced`; exclude them for
  commercial redistribution if that matters to you.

## Freshness

GEM releases each tracker once or twice a year. A weekly job compares every
mirrored release with the tracker page and opens an issue in
[the repository]({REPO}) when GEM publishes a newer one.
"""
    (CATALOG / "AGENTS.md").write_text(agents)
    print(f"wrote catalog.json with {len(colls)} child collection(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
