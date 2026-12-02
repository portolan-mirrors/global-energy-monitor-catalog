# Bioenergy power units: Global Bioenergy Power Tracker, September 2026

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Where is bioenergy power generated, and from what? This collection holds every bioenergy power unit in Global
Energy Monitor's September 2026 release of the Global Bioenergy Power Tracker: 4,815 units at 3,755
project locations in 121 countries and areas. Countries with the most units are China (1,904),
Brazil (679) and United States (374). Status counts: operating 4,111, pre-construction 155, construction 137, cancelled - inferred 4 y 97, announced 91, shelved - inferred 2 y 74, retired 60, mothballed 41, cancelled 30, shelved 19.

The [Global Bioenergy Power Tracker](https://globalenergymonitor.org/projects/global-bioenergy-power-tracker/) is Global Energy Monitor's worldwide dataset of bioenergy power
facilities, documenting capacity, operational status, technology type and ownership. GEM's own About sheet
states its inclusion rule for this release: "The Global Bioenergy Power Tracker tracks utility-scale bioenergy power station units with capacities of 10 megawatts (MW) or more globally. The tracker includes every bioenergy unit at the 20 MW capacity threshold for operating, announced, pre-construction and in-construction power station units. In some cases, units may combust multiple fuel sources in addition to bioenergy. Some units below the 10 MW global threshold are provided when readily available." GEM also publishes these same units, alongside every
other generating technology, in its Global Integrated Power Tracker; see
[power-plants](../../energy-transition/power-plants/README.md) if you want bioenergy beside coal, gas, solar,
wind, hydropower, nuclear and geothermal in one table, and use this collection for the fuller set of
bioenergy-only columns below and in [AGENTS.md](AGENTS.md).

**A row is one unit of a project**, not one plant. Units of the same project share `gem_location_id`;
`gem_phase_id` is unique per row. Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's
Latitude and Longitude. Those two columns are not kept in the file.

**GEM's `fuel` column has 196 distinct raw values** in this release: a comma-separated
list of category and subtype tokens, since a unit can cofire bioenergy with coal, gas or oil
(846 rows list more than one token). That is far too many classes for a legend, so this
mirror adds a derived `fuel_group` column that groups every raw value into 8 readable
classes: municipal and industrial waste 1,734, agricultural residue 1,351, woody biomass 661, mixed bioenergy 658, black liquor 169, biogas 133, unknown 79, liquid biofuel 30. `mixed bioenergy` means the row's bioenergy subtypes span more than
one class; it is not about cofiring with coal or gas, which any class can also carry. The exact mapping is in
[AGENTS.md](AGENTS.md), reproducible from `tools/collections/build_bioenergy.py`.

Caveats worth knowing before you map or sum anything:

- **Style `fuel_group`, never `fuel`.** `fuel` is kept verbatim for reference and for recipes that need the
  original GEM string, but it is not a legend field.
- **Cancelled and shelved units are included** (status counts above); filter on `status` before totalling
  capacity. Reference sum this release: operating capacity 119,988.0 MW
  (median 25.0, max 731 MW per unit).
- **Locations are partly approximate**: `location_accuracy` values this release:
  exact 4,103, approximate 712.
- **State ownership (`soe_status`) is often unstated** (3,021 of 4,815 rows null);
  `pct_state_ownership` can exceed 100 by a fraction of a point (max 100.2) from rounding
  of imputed shares.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## Related collections in this catalog

- [Nuclear](../nuclear/README.md), [Geothermal](../geothermal/README.md), [Solar](../solar/README.md),
  [Wind](../wind/README.md) and [Hydropower](../hydropower/README.md): the other Renewables and Other Power
  trackers.
- [Power plants](../../energy-transition/power-plants/README.md): GEM's Global Integrated Power Tracker, which
  includes these same bioenergy units alongside every other generating technology in one table.
- [Energy ownership](../../finance-and-corporates/energy-ownership/README.md): GEM's Global Energy Ownership
  Tracker, joinable by `gem_location_id` and by the owner, operator and parent entity IDs below.

## More from GEM

- [Global Bioenergy Power Tracker](https://globalenergymonitor.org/projects/global-bioenergy-power-tracker/): GEM's source page, with its interactive map, dashboard and
  download form.
- [Renewables and Other Power](https://globalenergymonitor.org/renewables-and-other-power): GEM's theme page
  for all six wind, solar, hydropower, geothermal, bioenergy and nuclear trackers.
- [Bioenergy Capacity (MW) by Country/Area](https://docs.google.com/spreadsheets/d/1soAS5uYk5j1MucorZ6Kf5QnOUBeAQkDv0V_cnk6GPeI/edit?gid=0#gid=0):
  GEM's own summary-table spreadsheet.
- [GEM.Wiki: Bioenergy power stations](https://www.gem.wiki/Category:Bioenergy_power_stations): GEM's wiki
  background page.
- Related GEM trackers: [Global Wind Power Tracker](https://globalenergymonitor.org/projects/global-wind-power-tracker),
  [Global Solar Power Tracker](https://globalenergymonitor.org/projects/global-solar-power-tracker),
  [Global Nuclear Power Tracker](https://globalenergymonitor.org/projects/global-nuclear-power-tracker),
  [Global Geothermal Power Tracker](https://globalenergymonitor.org/projects/global-geothermal-power-tracker)
  and [Global Hydropower Tracker](https://globalenergymonitor.org/projects/global-hydropower-tracker).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`bioenergy.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/bioenergy.parquet) | 0.5 MB |
| PMTiles | [`bioenergy.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/bioenergy.pmtiles) | 1.4 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Fuel group (default) | Colour groups GEM's 196 raw Fuel values into 8 readable classes: municipal and industrial waste, agricultural residue, woody biomass, black liquor, biogas, liquid biofuel, mixed bioenergy (more than one class cofired) and unknown. See AGENTS.md for the exact mapping. |
| Development status | Colour is GEM's status for each unit: operating, construction, pre-construction, announced, shelved, cancelled, retired or mothballed; faded colours mark the inferred shelved and cancelled classes. Size follows capacity in MW. |
| Capacity (MW) | Darker, larger olive-to-dark-green dots are bigger units on GEM's Capacity (MW) scale. |
| Start year | Dark-to-light colour runs from units that started before 1990 to those planned for 2027 or later; pale grey dots have no start year (cancelled or shelved units rarely carry one). |
| State ownership (SOE status) | GEM's classification of the visible ultimate owners: Full state ownership, Partial, or Unknown; pale dots are units where GEM states no SOE status. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Bioenergy Power Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-bioenergy-power-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **September 2026** (source file `Global Bioenergy Power Tracker (GBPT) - v4.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Bioenergy Power Tracker, September 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
