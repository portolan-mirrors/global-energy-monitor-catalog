# Chemical plants: Global Chemicals Tracker, November 2026

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Where are the world's chemical plants, what do they make, and are they capturing carbon? This collection
holds every plant in Global Energy Monitor's November 2026 release of the Global Chemicals Tracker: 1,320
plants in 97 countries and areas. Countries with the most plants are China (400),
India (130) and Iran (102). Status counts: operating 922, announced 226, construction 117, mothballed 24, retired 14, operating pre-retirement 8, cancelled 7, mothballed pre-retirement 2.

GEM's [Global Chemicals Tracker](https://globalenergymonitor.org/projects/global-chemicals-tracker/) covers standalone chemical plants, crude oil refineries, and
integrated refinery-chemical operations that make any of eight "building block" chemicals: ethylene,
propylene and butadiene (olefins); benzene, toluene and xylene (aromatics); ammonia; and methanol.
`primary_product_group` is the column to group by when comparing plants, since it is the single field that
rolls GEM's per-chemical capacity rows up to one dominant product group per plant.

**A row is one plant.** Geometry is a Point in OGC:CRS84 (longitude, latitude), parsed from GEM's single
`Coordinates` field, a `"lat, lon"` text string. `latitude` and `longitude` are published as plain numeric
columns alongside it. Of 1,320 rows in the source sheet, **0 were
dropped** for a missing, unparseable, or out-of-range coordinate. This count is computed at build time,
never hard-coded.

**Product group and capacity are rolled up from a companion sheet.** GEM tracks capacity per chemical, not
per plant: a separate table has 2,475 rows for these 1,320 plants, since a plant can
make more than one of GEM's eight tracked chemicals. This mirror aggregates that table into one group per
plant, `primary_product_group` (ammonia 469, olefins
219, methanol 194, aromatics
94, mixed 344 where a plant spans more than one
group), plus `product_groups`, `n_chemical_products`, `total_capacity_ttpa` and
`operating_capacity_ttpa`. See [AGENTS.md](AGENTS.md) for the exact rule.

Caveats worth knowing before you map or sum anything:

- **Capacity can be null even where capacity exists.** GEM leaves a capacity cell blank when it knows a
  chemical is produced but could not find the tonnage. `total_capacity_ttpa` is null for 155
  of 1,320 plants (median where known: 660 ttpa). Null is "unknown", not zero.
- **Totals mix built and planned capacity.** `total_capacity_ttpa` sums every development stage GEM
  tracks (operating, announced, construction, developing, mothballed, cancelled, retired and their
  pre-retirement variants). Use `operating_capacity_ttpa` (491 plants null) or filter on
  `operating_status` first if you want only what exists today. Reference sum this release: operating
  capacity 783,455.0 ttpa.
- **Cancelled, retired and mothballed plants are included** (status counts above). Filter on
  `operating_status` before totalling capacity.
- **Coordinates are partly approximate**: `coordinates_accuracy` values this release:
  exact 949, approximate 371.
- **CCS/CCUS, electrified process heat and the two feedstock-transition flags are three-state**
  (`no`/`developing`/`yes`), not boolean.
- `Date | Year` columns (announced, construction, start, pre-retirement, mothballed, retired) carry the
  literal text `not found` for plants where GEM could not determine the year. Those rows get a `*_text`
  companion column instead of a number.

Tiles carry only the attributes the map styles and popups need. The GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Chemicals Tracker](https://globalenergymonitor.org/projects/global-chemicals-tracker/) — GEM's tracker page: methodology, the "Explore the data" dashboard
  and map, and summary-table spreadsheets of operating and developing capacity by chemical, region,
  country/area and Chinese province.
- [Heavy industry theme page](https://globalenergymonitor.org/heavy-industry) — GEM's overview of steel,
  cement and chemicals decarbonization.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual plants; each row's
  `gem_wiki_page` links to its own page.
- Related GEM trackers: [Global Iron and Steel Tracker](https://globalenergymonitor.org/projects/global-iron-steel-tracker),
  [Global Cement and Concrete Tracker](https://globalenergymonitor.org/projects/global-cement-concrete-tracker),
  [Global Iron Ore Mines Tracker](https://globalenergymonitor.org/projects/global-iron-ore-mines-tracker).

Related collections in this catalog: [iron and steel plants](../iron-steel-plants/README.md),
[cement plants](../cement-plants/README.md), [iron ore mines](../iron-ore-mines/README.md),
[power plants](../../energy-transition/power-plants/README.md) (energy and feedstock use),
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) (owner and parent entity IDs).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`chemical-plants.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/chemical-plants.parquet) | 0.3 MB |
| PMTiles | [`chemical-plants.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/chemical-plants.pmtiles) | 1.3 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Operating status (default) | Colour is GEM's operating status for each plant: operating, construction, announced, mothballed, retired, cancelled, or the operating/mothballed pre-retirement variants. Size follows total capacity in thousand tonnes per year (ttpa). |
| Plant type | Whether the plant produces chemicals only, is an integrated refinery and chemicals site, or is a refinery that also happens to produce one of GEM's eight tracked chemicals. |
| Carbon capture (CCS/CCUS) | Grey plants have no CCS/CCUS project, cyan plants are developing one (announced, under construction or only pilot scale) and green plants operate one at full scale. |
| Primary chemical product group | Which of GEM's four tracked product groups (ammonia, methanol, olefins, aromatics) the plant makes. Plants that make more than one group show as mixed. The grouping and colours are derived for this map. See AGENTS.md. |
| Total capacity (thousand tonnes per year) | Darker, larger dots are plants with more capacity on GEM's normalized ttpa scale, summed across every tracked chemical and development stage. Grey dots have no capacity value recorded. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Chemicals Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-chemicals-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **November 2026** (source file `Plant-level-data-Global-Chemicals-Tracker-November-2026-V1.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Chemicals Tracker, November 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
