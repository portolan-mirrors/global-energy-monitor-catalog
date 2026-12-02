# Global Gas Infrastructure Tracker: gas pipelines (October 2026)

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/gas-pipelines/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Gas transmission pipelines from Global Energy Monitor's Global Gas Infrastructure Tracker, for anyone who wants to map where gas pipelines run, which are operating, being built or only proposed, and who owns them. A row is one pipeline project or segment: 4,608 rows, of which 3,309 are operating and 902 are proposed or under construction. 3,807 rows have a drawn route as a line; 801 are tracked without one and keep a NULL geometry, so they appear in the table but not on the map. Columns give status, capacity in the reported unit and in bcm/y, length, diameter, owners, parent companies and GEM's route accuracy. `project_id`, `owner_entity_ids` and `parent_entity_ids` join to GEM's ownership data.

GEM runs pipelines, LNG terminals and LNG carriers as one research effort, the [Global Gas Infrastructure Tracker](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) (GGIT): a shared lede describes it as gathering asset-level data on gas transmission pipeline projects and liquefied natural gas import and export terminals, with LNG carriers tracked as a distinct sub-tracker. This catalog mirrors GGIT as three separate collections, because each has its own geometry and its own row unit: a pipeline route is a line, a terminal is a point, and a carrier is a vessel, not a place. This collection holds only the pipelines; see [LNG terminals](../lng-terminals/README.md) and [LNG carriers](../lng-carriers/README.md) for the rest of GGIT. GEM does not publish a capacity or length cutoff for which pipeline projects it includes; it follows transmission pipelines from proposal through retirement wherever it can document one.

**Caveats.**

- This mirror holds the **October 2026** release of the pipeline data. GEM updates pipelines about once a year; check the [tracker page](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) for a newer release. The repository's weekly release check opens an issue when one appears.
- Route quality varies: 548 of the drawn routes are rated `low`, meaning a straight or lightly curved connection between endpoints, not the real alignment. See `route_accuracy`.
- Capacity is given in mixed units; use `capacity_bcm_y`, which is empty for 1,745 rows.
- Line layers have no automatic legend in the data browser; each style's colour key is written in the table below.
- Read the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

Related collections in this catalog: [LNG terminals](../lng-terminals/README.md) and [LNG carriers](../lng-carriers/README.md)
(the rest of GGIT), [oil and NGL pipelines](../oil-ngl-pipelines/README.md) (the other midstream route collection),
[oil and gas extraction](../oil-gas-extraction/README.md) (the fields this gas comes from) and
[oil and gas plants](../oil-gas-plants/README.md) (the plants that burn it), and the
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) and
[gas finance](../../finance-and-corporates/gas-finance/README.md) collections that `owner_entity_ids` and
`parent_entity_ids` join to.

## More from GEM

- [Global Gas Infrastructure Tracker](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) — GEM's tracker page, with the interactive map,
  dashboard, methodology and release notes.
- [Oil and gas](https://globalenergymonitor.org/oil-and-gas) — GEM's theme page for oil and gas.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual pipelines and companies.
- Related GEM trackers: [Global Oil and Gas Plant Tracker](https://globalenergymonitor.org/projects/global-oil-gas-plant-tracker/),
  [Global Oil and Gas Extraction Tracker](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker/),
  [Global Oil Infrastructure Tracker](https://globalenergymonitor.org/projects/global-oil-infrastructure-tracker/).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`gas-pipelines.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/gas-pipelines/gas-pipelines.parquet) | 16.7 MB |
| PMTiles | [`gas-pipelines.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/gas-pipelines/gas-pipelines.pmtiles) | 17.4 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Pipeline status (default) | Colour is project status: blue operating, red under construction, orange proposed, slate grey shelved or cancelled, teal mothballed or idled, dark slate retired; projects under development are drawn on top. |
| Capacity (billion cubic metres per year) | Colour is capacity in bcm/y: light blue under 1, then 1 to 3, 3 to 10, 10 to 30, and dark navy 30 or more; grey means GEM gives no capacity in bcm/y. |
| Pipe diameter (millimetres) | Colour is the largest diameter GEM lists, in mm: pale green under 300, then 300 to 600, 600 to 900, 900 to 1200, and dark green 1200 or more; grey means no usable diameter. |
| Start year (era) | Colour is the first start year: navy before 1970, then 1970 to 1989, 1990 to 2004, 2005 to 2014, 2015 to 2024, and bright yellow 2025 or later (planned or just started); grey means no start year. |
| How well is the route known? | Colour is GEM's route accuracy: navy and blue are traced in GIS or from a reliable source, light blue is not a straight line but untraced, orange is a basic point-to-point connection, and red is a straight line or schematic with no real alignment. |
| Cross-border or domestic | Derived from GEM's countries column: orange pipelines list more than one country or area, teal pipelines list a single one. |
| What is being built or planned | Red lines are under construction and orange lines are proposed, drawn over pale blue-grey context for every other status. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Gas Infrastructure Tracker (gas pipelines) and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **October 2026** (source file `GEM-GGIT-Gas-Pipelines-2026-10.zip`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Gas Infrastructure Tracker, Global Gas Infrastructure Tracker - Gas Pipelines - October 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
