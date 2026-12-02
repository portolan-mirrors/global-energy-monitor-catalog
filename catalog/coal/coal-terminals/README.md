# Coal terminals: Global Coal Terminals Tracker, December 2024

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Where is coal being exported, imported or moved domestically through terminals? This collection holds every
coal terminal of 1 million tonnes capacity or more in Global Energy Monitor's December 2024 release of the Global Coal
Terminals Tracker: 521 rows at 468 terminals in 46 countries and areas.
Countries with the most rows are China (73), United States (69) and India (61).
Status counts: Operating 369, Cancelled 54, Proposed 40, Retired 21, Construction 20, Shelved 13, Mothballed 4.

GEM's [Global Coal Terminals Tracker](https://globalenergymonitor.org/projects/global-coal-terminals-tracker/) catalogues import, export and domestic coal terminals
worldwide, including each terminal's capacity and development status. GEM documents its inclusion
criteria, research process and terminology on the tracker page; this mirror does not restate them. This
collection sits alongside the mines that supply this coal and the plants that burn it: see
[coal mines](../coal-mines/README.md) and, for coal-fired power, the coal rows of
[power plants](../../energy-transition/power-plants/README.md) (GEM's Global Coal Plant Tracker is not a
separate collection in this catalog).

**A row is one unit or phase of a terminal**, not always a whole terminal. Units of the same terminal share
`gem_terminal_id`. `gem_unit_phase_id` is unique per row. 48 terminals have more
than one row. Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's Latitude and Longitude.
Those two columns are not kept in the file.

Caveats worth knowing before you map or sum anything:

- **Two rows have no coordinates.** GEM recorded the sentinel `-` for both Latitude and Longitude for
  2 rows (Prime Coal Terminal, Southern Vietnam Coal Terminal). They are **kept**, with NULL `geometry` and NULL
  `bbox`, so the row count here matches GEM's workbook. The tiles do not include them.
- **Capacity uses a sentinel.** `capacity_mt` is NULL for 69 rows where GEM recorded `*`
  instead of a number (median 10.0, max 298 Mt where reported). Reference sum
  this release: operating capacity 6,228.6 Mt.
- **Start Year and Retired Year use the same sentinel.** `-` means not reported. 322 of
  521 rows have no `start_year`. Only 14 rows have a `retired_year`.
- **Terminal type needs normalizing.** `terminal_type` (13 distinct raw values)
  writes the same combination of export, import and domestic in different word orders or with stray
  punctuation. `terminal_type_combo` collapses this to 7 normalized values
  (plus 8 null) and is the field the map styles use.
- **Locations are partly approximate**: Exact 483, Approximate 38.

Tiles carry only the attributes the map styles and popups need. The GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Coal Terminals Tracker](https://globalenergymonitor.org/projects/global-coal-terminals-tracker/) — the tracker this collection mirrors.
- [Coal theme](https://globalenergymonitor.org/coal) — GEM's overview of coal mining, power, terminals and methane.
- GEM's interactive tracker map, embedded on the tracker page above (no separate stable URL).
- Summary tables: [Global Coal Terminal Capacity by Country](https://docs.google.com/spreadsheets/d/1CeehRR2QQCk_Rqp9ApriJQ5ra4K59fU8blQqTzzJVgs/edit?usp=sharing), [Number of Global Coal Terminals by Status](https://docs.google.com/spreadsheets/d/1ZDBFOySdksraf8C_m6x_K_g-Ax9TMqOKfmpGENsET6U/edit?gid=0#gid=0).
- [GEM.Wiki](https://www.gem.wiki)
- Related GEM trackers: [Global Coal Mine Tracker](https://globalenergymonitor.org/projects/global-coal-mine-tracker), mirrored here as [coal mines](../coal-mines/README.md); [Global Methane Emitters Tracker](https://globalenergymonitor.org/projects/global-methane-emitters-tracker), mirrored here as [methane emitters](../methane-emitters/README.md); [Global Coal Plant Tracker](https://globalenergymonitor.org/projects/global-coal-plant-tracker), mirrored in this catalog as the coal rows of [power plants](../../energy-transition/power-plants/README.md); [Global Coal Project Finance Tracker](https://globalenergymonitor.org/projects/global-coal-project-finance-tracker), mirrored here as [coal finance](../../finance-and-corporates/coal-finance/README.md).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`coal-terminals.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/coal-terminals.parquet) | 0.1 MB |
| PMTiles | [`coal-terminals.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/coal-terminals.pmtiles) | 0.3 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Development status (default) | Gold marks operating terminals. Shades of steel grey-blue to near-black mark construction, proposed, shelved, cancelled, retired and mothballed terminals. Size follows capacity in Mt. |
| Terminal type (export, import, domestic) | Colour is the normalized set of trade flows the terminal serves (terminal_type_combo): export, import, domestic, or a combination of two or three. |
| Product type | Near-black marks terminals that move Coal, grey marks All Cargo (coal plus other bulk cargo) and light grey marks Dry Bulk. |
| Capacity (million tonnes) | Darker, larger dots are bigger terminals on GEM's Capacity (Mt) scale. A separate light warm-grey dot marks terminals with no capacity reported. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Coal Terminals Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-coal-terminals-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **December 2024** (source file `Global-Coal-Terminals-Tracker-December-2024.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Coal Terminals Tracker, December 2024 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
