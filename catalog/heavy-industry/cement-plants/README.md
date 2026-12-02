# Cement and concrete plants: Global Cement and Concrete Tracker, July 2026

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Where is cement made, and how? This collection holds every plant in Global Energy Monitor's July 2026 release of the
Global Cement and Concrete Tracker: 3,884 plants in 171 countries and areas. Countries with the
most plants are China (1,402), India (343) and Brazil (102). Status counts:
operating 3,448, retired 157, mothballed 94, announced 81, construction 60, unknown 22, cancelled 15, operating pre-retirement 7.

GEM's [Global Cement and Concrete Tracker](https://globalenergymonitor.org/projects/global-cement-concrete-tracker/) covers integrated, grinding and clinker-only plants
worldwide at every development status GEM tracks (operating, proposed, under construction, retired or
mothballed). Proposed and under-construction plants have been tracked since 2018, and retired or mothballed
plants since 2021; GEM notes it does not capture the historic capacity of a retired or mothballed unit from
before those cutoff dates. Clinker production method is the column to group by when comparing the dominant
dry process to the older, more energy-intensive wet process, since kiln technology drives the fuel use and
emissions profile of a plant far more than its nameplate capacity alone.

**A row is one plant.** Geometry is a Point in OGC:CRS84 (longitude, latitude), parsed from GEM's single
`Coordinates` text column ("lat, lon"); that column is dropped once parsed, and clean `latitude`/`longitude`
columns are kept alongside the geometry.

Cement colour is a genuinely distinctive field here: grey 2,651, unknown 1,027, both 100, white 60 (plus 46 plants
where colour does not apply, clinker-only sites that make no cement at all). Plant type splits plants into
integrated (clinker and cement on one site), grinding only, and clinker only: integrated 2,741, grinding 1,037, unknown 60, clinker only 46.

Caveats worth knowing before you map or sum anything:

- **"unknown" and null are different in the capacity columns, and mean different things.** Cement capacity,
  clinker capacity and 2024-2025 production all mix numbers with the literal text "unknown" (GEM could not
  confirm a figure) and a true null (GEM's "N/A": the field does not apply, e.g. clinker-only plants have no
  cement capacity). Both are normalised to null in the numeric column here; "unknown" is kept verbatim in a
  companion `*_text` column so the two meanings stay distinguishable from plant type. 493 of
  3,884 plants have no numeric cement capacity (median 1.35, max 21.5
  million tonnes per year where reported); 3,838 of those are the literal "unknown".
- **Carbon capture (CCS/CCUS) is rare and only applies where there is a kiln.** 87 plants are
  flagged yes, 2,760 no, and 1,037 are null (grinding plants, which have no kiln).
- **Locations are partly approximate**: GEM marks 394 of 3,884 plants as not exact
  (`coordinate_accuracy` values: `approximate`, `exact`).
- **Retired, mothballed and cancelled plants are included** (157 retired,
  94 mothballed, 15 cancelled); filter
  on `operating_status` before totalling capacity.
- `start_year` is derived from the free-text `start_date` column and is null for
  907 plants GEM marks "unknown".

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Cement and Concrete Tracker](https://globalenergymonitor.org/projects/global-cement-concrete-tracker/) — GEM's tracker page: methodology, the interactive tracker
  map and dashboard, and nine summary-table spreadsheets covering capacity, plant counts, kiln numbers, age
  groups, production methods and cement colours by country/area.
- [Heavy industry theme page](https://globalenergymonitor.org/heavy-industry) — GEM's overview of steel,
  cement and chemicals decarbonization.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual plants; each row's
  `gem_wiki_page` links to its own page.
- Related GEM trackers: [Global Iron and Steel Tracker](https://globalenergymonitor.org/projects/global-iron-steel-tracker),
  [Global Iron Ore Mines Tracker](https://globalenergymonitor.org/projects/global-iron-ore-mines-tracker),
  [Global Chemicals Tracker](https://globalenergymonitor.org/projects/global-chemicals-tracker).

Related collections in this catalog: [iron and steel plants](../iron-steel-plants/README.md),
[iron ore mines](../iron-ore-mines/README.md), [chemical plants](../chemical-plants/README.md),
[power plants](../../energy-transition/power-plants/README.md) (fuel and energy use in kilns),
[energy ownership](../../finance-and-corporates/energy-ownership/README.md) (owner and parent entity IDs).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`cement-plants.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/cement-plants.parquet) | 0.6 MB |
| PMTiles | [`cement-plants.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/cement-plants.pmtiles) | 1.8 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Operating status (default) | Teal marks operating plants; grey shades rank the rest from active (construction, announced) to inactive (mothballed, cancelled, retired); pale grey is unknown. Size follows cement capacity. |
| Plant type | Teal marks integrated plants (clinker and cement on one site); dark grey is grinding only (clinker shipped in), mid grey is clinker only, light grey is unknown. |
| Cement colour | Coloured by the cement the plant actually produces: mid grey for ordinary grey cement, near-white for white cement, teal for plants making both, and dark grey where GEM could not confirm. |
| Cement capacity (million tonnes per year) | Lightest grey is the smallest plants, darkening with capacity, and teal marks the largest (8+ million tonnes per year); separate pale dots mark plants with no capacity reported. |
| Carbon capture (CCS/CCUS) | Teal marks plants with a carbon capture, utilization or storage project; light grey is the rest. Grinding plants, which have no kiln to attach CCS to, are not shown. |
| Clinker production method | Dark grey is the dry process used almost everywhere now; teal marks the older, more energy-intensive wet process; mid and light grey are semidry and mixed lines; pale grey is unknown. Grinding plants have no kiln and are not shown. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Cement and Concrete Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-cement-concrete-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **July 2026** (source file `Plant-level data - Global Cement and Concrete Tracker - July 2026 - Standard Copy V1.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Cement and Concrete Tracker, July 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
