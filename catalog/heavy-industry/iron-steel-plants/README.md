# Iron and steel plants: Global Iron and Steel Tracker, September 2026

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Where is iron and steel being made, planned, or retired? This collection holds every plant in Global Energy
Monitor's September 2026 release of the Global Iron and Steel Tracker: 1,293 plants in 91 countries
and areas. Countries with the most plants are China (458), India (113) and United States (90).
Status counts (rolled up to one per plant; see AGENTS.md): operating 935, announced 107, retired 93, construction 57, operating pre-retirement 35, cancelled 34, mothballed 31, mothballed pre-retirement 1.

GEM's [Global Iron and Steel Tracker](https://globalenergymonitor.org/projects/global-iron-steel-tracker/) covers operating, developing (proposed or under construction)
and retired or mothballed crude iron and steelmaking capacity worldwide, built on either the coal-based route
(blast furnace-basic oxygen furnace, open hearth furnace) or the electricity-based route (electric arc furnace,
using scrap, pig iron or direct reduced iron). This database only includes plants with crude iron/steelmaking capacity of five hundred thousand tonnes per annum (0.5 mtpa) and greater. `primary_route` is the column to group by when
comparing the two routes, since it collapses GEM's free-text production-equipment combinations into one
production route per plant. This collection carries the plant-level table; GEM also publishes unit-level
detail for each production-equipment type, harmonised here into the companion `iron-steel-plants-units` asset
described below.

**GEM ships this tracker as three workbooks.** The plant-level workbook carries this collection's geometry and
attributes. Its two companion unit-level workbooks (iron units, steel units) have no coordinates of their own;
their six sheets (one per production equipment type) are joined onto the plant row as unit counts and summed
capacity, and published in full, harmonised to one row per unit, as the companion `iron-steel-plants-units`
data asset (5,862 rows). See [AGENTS.md](AGENTS.md) for the full reasoning and a tested join.

Caveats worth knowing before you map or sum anything:

- **Status is rolled up, not a GEM column.** GEM tracks status at the unit level only; `plant_status` picks the
  most-active status across the plant's capacity-and-status lines (1,848 lines for 1,293
  plants; 392 plants have lines at more than one status). Filter on `plant_status` before
  totalling capacity, not on any single line.
- **Capacity has two null-meaning cases.** `operating_crude_steel_capacity_ttpa` is null for
  375 plants (iron-only plants, or plants that are entirely announced, cancelled or
  retired) and `operating_iron_capacity_ttpa` is null for 799; null means no operating line of
  that kind, not zero.
- **Several capacity and size columns mix numbers with text** (`unknown`, or a floor such as `>0`); the
  non-numeric text is kept in a `_text` companion column rather than dropped.
- **Main production equipment is free text** (87 distinct combinations in this release); `primary_route`
  simplifies it to 7 classes for map styling.
- `soe_status` is null for plants GEM does not classify as a state-owned enterprise or government-linked
  company, not confirmed-private.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Iron and Steel Tracker](https://globalenergymonitor.org/projects/global-iron-steel-tracker/) — GEM's tracker page: methodology, the interactive tracker map
  and dashboard, and summary-table spreadsheets by country/area, production method and development status.
- [Heavy industry theme page](https://globalenergymonitor.org/heavy-industry) — GEM's overview of steel,
  cement and chemicals decarbonization.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual plants; each row's
  `gem_wiki_page` links to its own page.
- Related GEM trackers: [Global Cement and Concrete Tracker](https://globalenergymonitor.org/projects/global-cement-concrete-tracker),
  [Global Iron Ore Mines Tracker](https://globalenergymonitor.org/projects/global-iron-ore-mines-tracker),
  [Global Chemicals Tracker](https://globalenergymonitor.org/projects/global-chemicals-tracker).

Related collections in this catalog: [cement plants](../cement-plants/README.md),
[iron ore mines](../iron-ore-mines/README.md) (ore feedstock), [chemical plants](../chemical-plants/README.md),
[coal mines](../../coal/coal-mines/README.md) (metallurgical coal for blast furnaces),
[power plants](../../energy-transition/power-plants/README.md) (energy use),
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) (owner and parent entity IDs).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`iron-steel-plants.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/iron-steel-plants.parquet) | 0.3 MB |
| PMTiles | [`iron-steel-plants.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/iron-steel-plants.pmtiles) | 1.1 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Plant status (default) | Colour is the plant's rolled-up status: operating plants are darkest indigo, shading paler toward announced, mothballed, retired and cancelled. |
| Main production route | Colour is primary_route, a 7-class simplification of GEM's main production equipment: BOF/integrated BF-BOF, EAF, DRI-EAF, DRI-only, BF-only, IF, and other/unspecified. |
| Operating crude steel capacity (ttpa) | Darker, larger dots are plants with more operating crude steelmaking capacity; pale grey dots have no operating steelmaking capacity (iron-only plants, or plants that are entirely announced, cancelled or retired). |
| State ownership | Dark dots are full state-owned enterprises or government-linked companies, mid-tone dots are partial, pale dots are plants GEM does not classify as state-owned. |
| Coordinate accuracy | GEM's own accuracy flag: exact locations (confirmed by satellite imagery) versus approximate or undefined locations. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Iron and Steel Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-iron-steel-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **September 2026** (source file `Plant-level data - Global Iron and Steel Tracker - September 2026 (V1).xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Iron and Steel Tracker, September 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
