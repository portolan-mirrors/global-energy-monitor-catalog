# Iron ore mines: Global Iron Ore Mines Tracker, September 2026

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Where are the world's iron ore mines, and which are still operating? This collection holds every mine in
Global Energy Monitor's September 2026 release of the Global Iron Ore Mines Tracker: 980 mines in
77 countries and areas. Countries with the most mines are India (252), China (210), Australia (99). Status counts:
operating 701, proposed 174, mothballed 70, retired 22, shelved 6, unknown 6, cancelled 1.

GEM's own scope note on its [Global Iron Ore Mines Tracker](https://globalenergymonitor.org/projects/global-iron-ore-mines-tracker/): "This database includes iron ore mines of all size that are operating, proposed, shelved, retired or mothballed mines since 2023." Unlike the Global Iron
and Steel Tracker, which only tracks plants above a 0.5 mtpa crude iron/steelmaking capacity floor, GEM states
no minimum size for mines here, so small operations are included alongside the largest.

**A row is one mine.** Geometry is a Point in OGC:CRS84 (longitude, latitude), parsed from GEM's single
`Coordinates` text column (a `"lat, lon"` string); that text column is not kept in the file, but the parsed
`latitude` and `longitude` are, alongside the geometry. 980 of
980 rows parsed cleanly (0 dropped for a `Coordinates` value that failed
to parse).

Caveats worth knowing before you map or sum anything:

- **Capacity and production mix numbers with the text "unknown".** `design_capacity_ttpa` is numeric for
  754 of 980 mines; the rest are null, including 225
  mines where GEM's cell literally reads "unknown" (kept verbatim in `design_capacity_ttpa_text`). The same
  pattern applies to `production_2025_ttpa` through `production_2022_ttpa`, `total_reserves_proven_and_probable_thousand_metric_tonnes`
  and `total_resource_inferred_indicated_and_measured_thousand_metric_tonnes`, each with its own `_text` companion.
- **Coordinate accuracy**: exact 744, approximate 236. GEM defines `approximate` as estimated or undefined.
- **Cancelled, shelved and retired mines are included** (status counts above); filter on `operating_status`
  before totalling capacity.
- `owner_gem_entity_id` and `parent_gem_entity_id` can hold several entity IDs separated by `;`, with a
  share percentage in brackets; 28 mines have more than one owner entity.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Iron Ore Mines Tracker](https://globalenergymonitor.org/projects/global-iron-ore-mines-tracker/) — GEM's tracker page: methodology, summary-table spreadsheets
  on mine capacity, counts, resources and reserves by country/area, and a mapping tool.
- [Heavy industry theme page](https://globalenergymonitor.org/heavy-industry) — GEM's overview of steel,
  cement and chemicals decarbonization.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual mines; each row's
  `gem_wiki_page` links to its own factsheet.
- Related GEM trackers: [Global Iron and Steel Tracker](https://globalenergymonitor.org/projects/global-iron-steel-tracker),
  [Global Cement and Concrete Tracker](https://globalenergymonitor.org/projects/global-cement-concrete-tracker),
  [Global Chemicals Tracker](https://globalenergymonitor.org/projects/global-chemicals-tracker).

Related collections in this catalog: [iron and steel plants](../iron-steel-plants/README.md) (ore feeds
their blast and direct-reduction furnaces), [cement plants](../cement-plants/README.md),
[chemical plants](../chemical-plants/README.md),
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) (owner and parent entity IDs).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`iron-ore-mines.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/iron-ore-mines.parquet) | 0.1 MB |
| PMTiles | [`iron-ore-mines.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/iron-ore-mines.pmtiles) | 0.8 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Operating status (default) | Colour is GEM's operating status for each mine: operating, proposed, mothballed, shelved, retired, cancelled, or unknown where GEM could not determine one. |
| Region | Colour is GEM's WEO region for each mine: Africa, Asia Pacific, Central & South America, Eurasia, Europe, Middle East, or North America. |
| Design capacity (thousand tonnes per year) | Darker, larger dots are mines with a bigger design capacity in ttpa; grey dots have no numeric design capacity (null or GEM's literal "unknown"). |
| Coordinate accuracy | Dark dots are mines GEM located exactly from satellite imagery; pale dots are approximate, estimated or undefined locations. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Iron Ore Mines Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-iron-ore-mines-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **September 2026** (source file `Global Iron Ore Mines Tracker - September 2026 - Standard Copy (V1).xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Iron Ore Mines Tracker, September 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
