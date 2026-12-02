# Global Oil Infrastructure Tracker: oil and NGL pipelines (June 2026)

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-ngl-pipelines/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Oil and NGL pipelines from Global Energy Monitor's Global Oil Infrastructure Tracker, for anyone who wants to map where oil and natural gas liquids pipelines run, which are operating, being built or only proposed, and who owns them. A row is one pipeline project or segment: 1,926 rows, of which 1,533 are operating and 190 are proposed or under construction. 1,555 rows have a drawn route as a line; 371 are tracked without one and keep a NULL geometry, so they appear in the table but not on the map. Columns give status, fuel (oil or NGL), capacity in the reported unit and in BOE/d, length, diameter, owners, parent companies and GEM's route accuracy. `project_id` and `owner_entity_ids` join to GEM's ownership data.

GEM describes the [Global Oil Infrastructure Tracker](https://globalenergymonitor.org/projects/global-oil-infrastructure-tracker/) (GOIT) as cataloging midstream oil and natural gas liquids transmission pipeline infrastructure, with asset-level data and routes for operating and in-development projects worldwide, and states no capacity or geographic inclusion threshold. GOIT is a separate tracker from GEM's [Global Gas Infrastructure Tracker](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/), which groups gas pipelines, LNG terminals and LNG carriers together; this catalog mirrors that split and publishes [gas pipelines](../gas-pipelines/README.md), [LNG terminals](../lng-terminals/README.md) and [LNG carriers](../lng-carriers/README.md) as separate collections by geometry and row unit.

**Caveats.**

- This mirror holds the **June 2026** release of the pipeline data. GEM updates this tracker periodically; check the [tracker page](https://globalenergymonitor.org/projects/global-oil-infrastructure-tracker/) for a newer release. The repository's weekly release check opens an issue when one appears.
- Route quality varies: 586 of the drawn routes are rated `low`, meaning a straight or lightly curved connection between endpoints, not the real alignment. See `route_accuracy`.
- Capacity is given in mixed units; use `capacity_boed`, which is empty for 563 rows.
- Line layers have no automatic legend in the data browser; each style's colour key is written in the table below.
- Read the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

Related collections in this catalog: pipelines carry oil and NGLs from the fields in
[oil and gas extraction](../oil-gas-extraction/README.md), and `owner_entity_ids` joins to the
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) collection's entity IDs.

## More from GEM

- [Global Oil Infrastructure Tracker](https://globalenergymonitor.org/projects/global-oil-infrastructure-tracker/) — GEM's tracker page, with the interactive
  map, dashboard, methodology and release notes.
- [Oil and gas](https://globalenergymonitor.org/oil-and-gas) — GEM's theme page for oil and gas.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual pipeline projects.
- Related GEM trackers: [Global Gas Infrastructure Tracker](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/),
  [Global Oil and Gas Extraction Tracker](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker/),
  [Global Oil and Gas Plant Tracker](https://globalenergymonitor.org/projects/global-oil-gas-plant-tracker/).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`oil-ngl-pipelines.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-ngl-pipelines/oil-ngl-pipelines.parquet) | 18.6 MB |
| PMTiles | [`oil-ngl-pipelines.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-ngl-pipelines/oil-ngl-pipelines.pmtiles) | 7.6 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Pipeline status (default) | Colour is project status: pale tan cancelled, light peach idle, tan shelved, orange proposed, burnt orange operating, dark orange-brown construction, maroon mothballed, near-black maroon retired; projects under development are drawn on top. |
| Fuel: oil or NGL | Colour is the fuel GEM assigns the pipeline: dark maroon-brown for oil, light peach for natural gas liquids (NGL). |
| Capacity (barrels of oil equivalent per day) | Colour is capacity in BOE/d: pale tan under 50,000, then 50,000 to 150,000, 150,000 to 350,000, 350,000 to 750,000, and dark orange-brown 750,000 or more; grey means GEM gives no BOE/d figure. |
| Pipe diameter (millimetres) | Colour is the largest diameter GEM lists, in mm: pale tan under 400, then 400 to 600, 600 to 900, 900 to 1200, and dark orange-brown 1200 or more; grey means no usable diameter. |
| How well is the route known? | Colour is GEM's route accuracy: maroon and dark orange-brown are traced in GIS or from a reliable source, orange is not a straight line but untraced, and pale tan is a basic point-to-point connection. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Oil Infrastructure Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-oil-infrastructure-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **June 2026** (source file `GEM-GOIT-Oil-NGL-Pipelines-2026-06-corrected.zip`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Oil Infrastructure Tracker, June 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
