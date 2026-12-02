# Geothermal power units: Global Geothermal Power Tracker, March 2026

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/geothermal/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Where is geothermal power operating, being built, or abandoned? This collection holds every unit in Global
Energy Monitor's March 2026 release of the Global Geothermal Power Tracker: 835 units at 484
plant locations in 56 countries and areas. Countries with the most units are United States (186),
Indonesia (119) and Türkiye (96). Status counts: operating 505, pre-construction 120, announced 82, construction 53, cancelled - inferred 4 y 25, cancelled 17, shelved - inferred 2 y 13, retired 11, shelved 6, mothballed 3.

The [Global Geothermal Power Tracker](https://globalenergymonitor.org/projects/global-geothermal-power-tracker/) is Global Energy Monitor's worldwide dataset of geothermal power
facilities, documenting capacity, operational status, technology type and ownership. GEM's own About sheet
states its inclusion rule for this release: "All countries/areas have been researched for this update. All geothermal power producing plants with more than a 1 MW capacity are included. "Data Center PPA" was added as a new field." GEM also publishes these same units, alongside every
other generating technology, in its Global Integrated Power Tracker; see
[power-plants](../../energy-transition/power-plants/README.md) if you want geothermal beside coal, gas, solar,
wind, hydropower, nuclear and bioenergy in one table, and use this collection for the fuller set of
geothermal-only columns below and in [AGENTS.md](AGENTS.md).

**A row is one unit of a plant**, not one plant. Units of the same plant share `gem_location_id`;
`gem_unit_id` is unique per row (178 locations have more than one unit).
Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's Latitude and Longitude. Those two
columns are not kept in the file.

Caveats worth knowing before you map or sum anything:

- **Cancelled and shelved units are included** (17 cancelled,
  6 shelved); filter on `status` before totalling capacity. Reference
  sum this release: operating capacity 16,627 MW.
- **Start year is often missing.** 222 of 835 rows have no `start_year`
  (range 1958-2045 where present); GEM does not give one for cancelled or
  shelved units. `start_era` buckets it for styling and mixes commissioned and planned starts.
- **Locations are partly approximate**: 280 of 835 rows are not `exact`
  (`location_accuracy` values: `approximate`, `exact`), and units of the same plant often
  share one point.
- `parent_gem_entity_id` is null for every row in this release; use `owner_gem_entity_id` or
  `operator_gem_entity_id` to join ownership instead.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## Related collections in this catalog

- [Nuclear](../nuclear/README.md), [Bioenergy](../bioenergy/README.md), [Solar](../solar/README.md),
  [Wind](../wind/README.md) and [Hydropower](../hydropower/README.md): the other Renewables and Other Power
  trackers.
- [Power plants](../../energy-transition/power-plants/README.md): GEM's Global Integrated Power Tracker, which
  includes these same geothermal units alongside every other generating technology in one table.
- [Energy ownership](../../finance-and-corporates/energy-ownership/README.md): GEM's Global Energy Ownership
  Tracker, joinable by `gem_location_id` and by owner and operator entity IDs.

## More from GEM

- [Global Geothermal Power Tracker](https://globalenergymonitor.org/projects/global-geothermal-power-tracker/): GEM's source page, with its interactive map and download form.
- [Renewables and Other Power](https://globalenergymonitor.org/renewables-and-other-power): GEM's theme page
  for all six wind, solar, hydropower, geothermal, bioenergy and nuclear trackers.
- [Geothermal Power Capacity by Country/Area (MW)](https://docs.google.com/spreadsheets/d/1BVhQI-E3Sjfj46a4AAEICd3A-qpn1joPN4wmG1uz6jA/edit?gid=0#gid=0):
  GEM's own summary-table spreadsheet.
- [GEM.Wiki: Geothermal power plants](https://www.gem.wiki/Category:Geothermal_power_plants): GEM's wiki
  background page.
- Related GEM trackers: [Global Wind Power Tracker](https://globalenergymonitor.org/projects/global-wind-power-tracker),
  [Global Solar Power Tracker](https://globalenergymonitor.org/projects/global-solar-power-tracker),
  [Global Nuclear Power Tracker](https://globalenergymonitor.org/projects/global-nuclear-power-tracker) and
  [Global Hydropower Tracker](https://globalenergymonitor.org/projects/global-hydropower-tracker).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`geothermal.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/geothermal/geothermal.parquet) | 0.1 MB |
| PMTiles | [`geothermal.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/geothermal/geothermal.pmtiles) | 0.7 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Development status (default) | Colour is GEM's status for each unit: operating, construction, pre-construction, announced, shelved, cancelled, retired or mothballed; faded colours mark the inferred shelved and cancelled classes. Size follows unit capacity in MW. |
| Geothermal technology | Colour is GEM's geothermal technology: dry steam, three flash steam variants, binary cycle, the enhanced/advanced/geopressured systems, or unknown type where GEM does not specify one. |
| Unit capacity (MW) | Darker, larger violet dots are bigger units on GEM's Unit Capacity (MW) scale. |
| Commissioning era | Dark-to-light colour runs from units commissioned before 1990 to those planned for 2027 or later, using GEM's actual or planned start year; grey dots have no start year (common for cancelled or shelved units). |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Geothermal Power Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-geothermal-power-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **March 2026** (source file `Geothermal-Power-Tracker-March-2026-Final.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Geothermal Power Tracker, March 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
