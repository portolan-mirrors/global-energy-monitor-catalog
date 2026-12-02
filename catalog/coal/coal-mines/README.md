# Global Coal Mine Tracker: coal mines and mine boundaries (August 2026)

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Global Energy Monitor's [Global Coal Mine Tracker](https://globalenergymonitor.org/projects/global-coal-mine-tracker/), August 2026 release,
as cloud-native files. 7,138 mine and project-phase rows in 70 countries and areas
(`Operating` (3,744), `Closed` (1,748), `Proposed` (835)), and 2,116 boundary and methane-source features for 250 mines.

GEM's [Global Coal Mine Tracker](https://globalenergymonitor.org/projects/global-coal-mine-tracker/) catalogues coal mines worldwide, with an emphasis on
operating, inactive and proposed mines across every production capacity level; mines abandoned or
permanently closed since 2015 are tracked on a separate sheet, mirrored here as the `sheet` and
`mine_status` columns. GEM states no minimum capacity cutoff for mines, unlike its Global Coal Plant
Tracker, which only tracks units of 30 megawatts or more. GEM updates the tracker map and underlying
data once a year, in the second quarter of the calendar year.

- `coal-mines.parquet`: GeoParquet 1.1 with GEM's columns under snake_case names.
- `coal-mine-boundaries.parquet`: boundaries, methane sources and other mine features, joined to the mines by `gem_mine_id`.
- `coal-mines.pmtiles`: vector tiles with layers `coal-mines` and `coal-mine-boundaries`.

This catalog also mirrors the [coal terminals](../coal-terminals/README.md) that move this coal and the
[methane emitters](../methane-emitters/README.md) tracker's separate coal-mine methane estimates. GEM's
Global Coal Plant Tracker, where this coal is burned, is not a separate collection here: those units are
already the coal rows of [power plants](../../energy-transition/power-plants/README.md), from GEM's
Integrated Power release.

Licensed CC BY 4.0. Attribution: © Global Energy Monitor, CC BY 4.0. Cite as: Global Energy Monitor, Global Coal Mine Tracker, August 2026 release.
For join keys, quirks and tested SQL, read [AGENTS.md](AGENTS.md).

## More from GEM

- [Global Coal Mine Tracker](https://globalenergymonitor.org/projects/global-coal-mine-tracker/) — the tracker this collection mirrors.
- [Coal theme](https://globalenergymonitor.org/coal) — GEM's overview of coal mining, power, terminals and methane.
- GEM's interactive tracker map and dashboard, linked from the tracker page above (no separate stable URL).
- Summary tables: [Coal Production by Country/Area](https://docs.google.com/spreadsheets/d/16LpUIA4PpV-2a7qOHpOy9-BBSxgJ9KVOrin2ggp6B1U/edit?usp=sharing), [Coal Mine Methane Gas (CH4) Emissions by Country/Area](https://docs.google.com/spreadsheets/d/1h9k084ryShyHgDm-4jxdWOHFB0AXagKWvrm0FuYf1qA/edit?usp=sharing).
- [GEM.Wiki](https://www.gem.wiki)
- Related GEM trackers: [Global Coal Plant Tracker](https://globalenergymonitor.org/projects/global-coal-plant-tracker), mirrored in this catalog as the coal rows of [power plants](../../energy-transition/power-plants/README.md); [Global Methane Emitters Tracker](https://globalenergymonitor.org/projects/global-methane-emitters-tracker), mirrored here as [methane emitters](../methane-emitters/README.md); [Global Coal Terminals Tracker](https://globalenergymonitor.org/projects/global-coal-terminals-tracker), mirrored here as [coal terminals](../coal-terminals/README.md).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`coal-mines.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mines.parquet) | 0.9 MB |
| PMTiles | [`coal-mines.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mines.pmtiles) | 10.4 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Mine status: operating, proposed, stalled, closed (default) | Which mines are producing, which are only proposed, and which have stalled or closed. |
| Annual coal capacity (million tonnes a year) | How large each mine or mine project is, by its stated annual production capacity in Mtpa. |
| Underground, surface or both | How coal is reached at each mine: underground, surface, or a combination of the two. |
| Coal rank: anthracite to lignite | The rank of coal each mine produces, from lignite (lightest) to anthracite (darkest). |
| Estimated methane emissions (million cubic metres a year) | Which mines are the largest estimated sources of coal mine methane, by GEM's modelled annual estimate (closed mines carry no estimate and are hidden). |
| When mines opened | How old each mine is, by the year it opened, with planned openings in the newest band. |
| Mine boundaries and methane sources | Where GEM mapped mine boundaries and likely methane sources (drainage, ventilation and other) for a subset of mines. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Coal Mine Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-coal-mine-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **August 2026** (source file `Global Coal Mine Tracker, August 2026.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Coal Mine Tracker, August 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
