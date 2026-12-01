# Global Gas Infrastructure Tracker: gas pipelines (November 2025)

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor/gas-pipelines/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor)

Gas transmission pipelines from Global Energy Monitor's Global Gas Infrastructure Tracker, for anyone who wants to map where gas pipelines run, which are operating, being built or only proposed, and who owns them. A row is one pipeline project or segment: 4,246 rows, of which 2,975 are operating and 893 are proposed or under construction. 3,534 rows have a drawn route as a line; 712 are tracked without one and keep a NULL geometry, so they appear in the table but not on the map. Columns give status, capacity in the reported unit and in bcm/y, length, diameter, owners, parent companies and GEM's route accuracy. `project_id` and `parent_entity_ids` join to GEM's ownership data.

**Caveats.**

- This mirror holds the **November 2025** release (`GEM-GGIT-Gas-Pipelines-2025-11.zip`). GEM's [tracker page](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) said, when this was built, that pipelines were last released in October 2026, so this is **not the latest** pipeline release. Check the tracker page for the current file.
- Route quality varies: 1,389 of the drawn routes are rated `low`, meaning a straight or lightly curved connection between endpoints, not the real alignment. See `route_accuracy`.
- Capacity is given in mixed units; use `capacity_bcm_y`, which is empty for 1,617 rows.
- Line layers have no automatic legend in the data browser; each style's colour key is written in the table below.
- Read the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`gas-pipelines.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor/gas-pipelines/gas-pipelines.parquet) | 16.7 MB |
| PMTiles | [`gas-pipelines.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor/gas-pipelines/gas-pipelines.pmtiles) | 17.0 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Pipeline status (default) | Colour is project status: blue operating, red under construction, orange proposed, slate grey shelved or cancelled, teal mothballed or idle, dark slate retired; projects under development are drawn on top. |
| Capacity (billion cubic metres per year) | Colour is capacity in bcm/y: light blue under 1, then 1 to 3, 3 to 10, 10 to 30, and dark navy 30 or more; grey means GEM gives no capacity in bcm/y. |
| Pipe diameter (millimetres) | Colour is the largest diameter GEM lists, in mm: pale green under 300, then 300 to 600, 600 to 900, 900 to 1200, and dark green 1200 or more; grey means no usable diameter. |
| Start year (era) | Colour is the first start year: navy before 1970, then 1970 to 1989, 1990 to 2004, 2005 to 2014, 2015 to 2024, and bright yellow 2025 or later (planned or just started); grey means no start year. |
| How well is the route known? | Colour is GEM's route accuracy: navy and blue are traced in GIS or from a reliable source, light blue is not a straight line but untraced, and orange is a basic point-to-point connection. |
| Cross-border or domestic | Derived from GEM's countries column: orange pipelines list more than one country or area, teal pipelines list a single one. |
| What is being built or planned | Red lines are under construction and orange lines are proposed, drawn over pale blue-grey context for every other status. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Gas Infrastructure Tracker (gas pipelines) and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **November 2025** (source file `GEM-GGIT-Gas-Pipelines-2025-11.zip`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Gas Infrastructure Tracker, Global Gas Infrastructure Tracker - Gas Pipelines - November 2025 release.*

Changes from the source: converted from Excel to GeoParquet 1.1; point
geometry built from GEM's own latitude and longitude; columns renamed to
snake_case (each column's description names its source header); text such as
`--` or `unknown` in numeric columns is kept in a companion text column where
noted. GEM does not endorse this mirror.
