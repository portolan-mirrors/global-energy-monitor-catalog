# Oil and gas power plants (units): Global Oil and Gas Plant Tracker, August 2026

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Where are oil and gas power plants operating, being built or retired? This collection holds every oil or
gas-fired generating unit in Global Energy Monitor's August 2026 release of the Global Oil and Gas Plant Tracker:
14,099 units at 6,300 plants in 171 countries and areas. Countries with the most
units are United States (3,526), China (1,366) and Russia (933). Status counts: operating 9,780, pre-construction 1,085, announced 738, construction 637, cancelled - inferred 4 y 468, retired 395, mothballed 326, shelved - inferred 2 y 297, cancelled 281, shelved 92.

GEM describes the [Global Oil and Gas Plant Tracker](https://globalenergymonitor.org/projects/global-oil-gas-plant-tracker/) (GOGPT) as a worldwide dataset of oil- and
gas-fired power plants, covering every development status GEM tracks, from announced through retired. GEM
applies a capacity cutoff before a unit is even listed on the tracker's main sheet (quoted below), and says
the tracker map and underlying data are updated bi-annually, around January and July. This collection mirrors
only that main, above-threshold sheet; see below for the two companion sheets it leaves out.

**A row is one unit of a plant**, not one plant. Units of the same plant share `gem_location_id`; `gem_unit_id`
is unique per row. Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's Latitude and
Longitude. Those two columns are not kept in the file.

**These units also appear inside this catalog's [power-plants](../../energy-transition/power-plants/README.md)
collection**, re-coded into its cross-fuel-type schema. The two collections' unit IDs match completely for the
units each one carries; see [AGENTS.md](AGENTS.md) for the measured overlap and a tested join recipe, and for
which collection answers which kind of question. Use this collection for anything specific to the oil/gas
tracker itself (CHP, CCS attachment, turbine technology); use power-plants when you need one schema across
every fuel GEM tracks.

**Only the Gas_Oil_Units sheet is published here.** The source workbook has two companion sheets GEM keeps
separate: `Sub-Threshold_Units` (1,104 rows, below the tracker's capacity cutoff) and `IRP_Units`
(151 rows, early-stage US gas proposals with no wiki pages). Neither is unioned into this
collection; see AGENTS.md for why.

Caveats worth knowing before you map or sum anything:

- **A capacity cutoff applies.** GEM's own note: *This database only includes oil and gas-fired generating units 20 MW and larger for the European Union and United Kingdom, and units 50 MW and larger elsewhere globally.* Minimum capacity in
  this file is 20 MW.
- **Fuel is messy; fuel classification is not.** `fuel` is GEM's free-text fuel mix, often several fuels joined
  with percentages. Use `fuel_classification` (Gas 8,177, Multi Fuel 3,674, Oil 1,312, LNG only 936) for mapping and styling.
- **CHP and CCS attachment are three-state, not boolean.** `chp` and `ccs_attachment` hold `yes`, `no` or the
  literal text `not found`; a true null is a fourth, distinct meaning (GEM recorded nothing at all).
- **Cancelled, shelved and retired units are included** (status counts above); filter on `status` before
  totalling capacity. Reference sum this release: operating capacity 2,237,900 MW.
- **Locations are partly approximate**: `location_accuracy` values are `approximate`, `exact`,
  with 2,134 of 14,099 rows not exact.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

Related collections in this catalog: [power-plants](../../energy-transition/power-plants/README.md) (the same
units, cross-fuel schema), and the [energy ownership](../../finance-and-corporates/energy-ownership/README.md)
collection that `owner_s_gem_entity_id` and `parent_gem_entity_id` join to.

## More from GEM

- [Global Oil and Gas Plant Tracker](https://globalenergymonitor.org/projects/global-oil-gas-plant-tracker/) — GEM's tracker page, with the interactive map, dashboard,
  methodology and release notes.
- [Oil and gas](https://globalenergymonitor.org/oil-and-gas) — GEM's theme page for oil and gas.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual plants and companies.
- Related GEM trackers: [Global Oil and Gas Extraction Tracker](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker/),
  [Global Gas Infrastructure Tracker](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/),
  [Global Oil Infrastructure Tracker](https://globalenergymonitor.org/projects/global-oil-infrastructure-tracker/).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`oil-gas-plants.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/oil-gas-plants.parquet) | 1.0 MB |
| PMTiles | [`oil-gas-plants.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/oil-gas-plants.pmtiles) | 5.4 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Fuel classification (default) | GEM's four-value fuel classification: gold for gas, bronze for multi fuel, pale brass for oil and dark brown for LNG only. Size follows capacity in MW. |
| Development status | Colour is GEM's status for each unit: operating, construction, pre-construction, announced, shelved, cancelled, retired or mothballed; faded colours mark the inferred shelved and cancelled classes. |
| Capacity (MW) | Darker, larger bronze dots are bigger units on GEM's Capacity (MW) scale. |
| Turbine or engine technology | Colour is GEM's equipment technology: combined cycle, gas turbine, steam turbine, internal combustion and the smaller ICCC, ISCC and AFC classes; grey dots are unknown. |
| Commissioning era | Dark-to-pale colour runs from units commissioned before 1980 to those planned for 2027 or later, using the actual start year where GEM has one; pale grey dots have no start year. |
| Combined heat and power (CHP) | Bronze dots are combined heat and power units, pale brass dots are not, and grey dots are units GEM marks 'not found'; units with no CHP information at all fall back to the lightest shade. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Oil and Gas Plant Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-oil-gas-plant-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **August 2026** (source file `Global Oil and Gas Plant Tracker (GOGPT) - August 2026.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Oil and Gas Plant Tracker, August 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
