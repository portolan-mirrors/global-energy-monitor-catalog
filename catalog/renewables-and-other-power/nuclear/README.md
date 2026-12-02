# Nuclear power units: Global Nuclear Power Tracker, August 2026

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Where are nuclear reactors operating, being built, planned, retired or abandoned? This collection holds every
reactor unit in Global Energy Monitor's August 2026 release of the Global Nuclear Power Tracker: 1,825 units
at 592 plant locations in 62 countries and areas. Countries with the most units are
United States (436), China (350) and Russia (126). Status counts: operating 424, announced 328, cancelled 303, cancelled - inferred 4 y 232, retired 230, pre-construction 137, construction 85, shelved - inferred 2 y 49, mothballed 23, shelved 14.

The [Global Nuclear Power Tracker](https://globalenergymonitor.org/projects/global-nuclear-power-tracker/) is Global Energy Monitor's worldwide dataset of nuclear power
facilities, documenting status, technology type, location, construction start date, owners and operators. GEM's
own About sheet states "No capacity threshold" for the unit capacity column: every nuclear unit GEM identifies is in scope,
regardless of size, unlike some sibling GEM trackers (the Global Wind Power Tracker's facility-level data, for
example, starts at 10 MW and above). GEM also publishes these same reactor units, alongside every other
generating technology, in its Global Integrated Power Tracker; see
[power-plants](../../energy-transition/power-plants/README.md) if you want nuclear beside coal, gas, solar,
wind, hydropower, geothermal and bioenergy in one table, and use this collection for the richer nuclear-only
columns below and in [AGENTS.md](AGENTS.md).

**A row is one reactor unit**, not one plant. Units at the same plant share `gem_location_id`; `gem_unit_id` is
unique per row; 460 plant locations have more than one unit. Geometry is a Point in
OGC:CRS84 (longitude, latitude), built from GEM's Latitude and Longitude. Those two columns are not kept in the
file.

**Reactor Type has 18 GEM values**, too many for a readable legend, so the derived `reactor_group` column groups
them into 6 classes: light water reactor 1,145, small modular reactor 208, unknown 193, gas-cooled reactor 99, heavy water reactor 96, other advanced design 84. See [AGENTS.md](AGENTS.md) for the exact grouping and why.

Caveats worth knowing before you map or sum anything:

- **Three capacity columns exist; only `capacity_mw` is the one to style or sum by.** `reference_net_capacity_mw`
  (733 rows), `design_net_capacity_mw` (745 rows) and
  `thermal_capacity_mwt` (771 rows) are separate, narrower GEM figures, not alternate units
  of `capacity_mw` (median 1000.0, max 1,830 MW, all 1,825 rows populated).
- **Cancelled, shelved and retired units are included** (status counts above); filter on `status` before totalling
  capacity. Reference sum this release: operating capacity 407,801 MW.
- **Retirement Year covers both the past and the future.** 230 units are already retired
  (all carry a Retirement Year) and 36 operating units carry a *planned*
  future Retirement Year (`planned_retirement = 'Y'`); 1,559 rows have no Retirement Year at
  all.
- **Locations are partly approximate**: 616 of 1,825 rows are `approximate`
  (`location_accuracy` values: `approximate`, `exact`).
- `data_center_ppa` holds 1 where GEM flags a unit as tied to a data-center power purchase agreement
  (14 rows) and is null otherwise.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## Related collections in this catalog

- [Geothermal](../geothermal/README.md), [Bioenergy](../bioenergy/README.md), [Solar](../solar/README.md),
  [Wind](../wind/README.md) and [Hydropower](../hydropower/README.md): the other Renewables and Other Power
  trackers.
- [Power plants](../../energy-transition/power-plants/README.md): GEM's Global Integrated Power Tracker, which
  includes these same nuclear units alongside every other generating technology in one table.
- [Energy ownership](../../finance-and-corporates/energy-ownership/README.md): GEM's Global Energy Ownership
  Tracker, joinable by `gem_location_id` and by owner and operator entity IDs on other GEM trackers.

## More from GEM

- [Global Nuclear Power Tracker](https://globalenergymonitor.org/projects/global-nuclear-power-tracker/): GEM's source page, with its interactive map and download form.
- [Renewables and Other Power](https://globalenergymonitor.org/renewables-and-other-power): GEM's theme page
  for all six wind, solar, hydropower, geothermal, bioenergy and nuclear trackers.
- [Nuclear Power Capacity by Country/Area](https://docs.google.com/spreadsheets/d/1MOMXCpGhcgbAB7IwDHZ-h4fUld6kii2PPyauNzQyjmo/edit?usp=sharing):
  GEM's own summary-table spreadsheet.
- [GEM.Wiki: Nuclear power plants](https://www.gem.wiki/Category:Nuclear_power_plants) and
  [Nuclear capacity definitions](https://www.gem.wiki/Nuclear_capacity_definitions): GEM's wiki background pages.
- Related GEM trackers: [Global Wind Power Tracker](https://globalenergymonitor.org/projects/global-wind-power-tracker),
  [Global Hydropower Tracker](https://globalenergymonitor.org/projects/global-hydropower-tracker),
  [Global Solar Power Tracker](https://globalenergymonitor.org/projects/global-solar-power-tracker) and
  [Global Bioenergy Power Tracker](https://globalenergymonitor.org/projects/global-bioenergy-power-tracker).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`nuclear.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/nuclear.parquet) | 0.1 MB |
| PMTiles | [`nuclear.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/nuclear.pmtiles) | 1.1 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Development status (default) | Colour is GEM's status for each unit: operating, construction, pre-construction, announced, shelved, cancelled, retired or mothballed; faded colours mark the inferred shelved and cancelled classes. Size follows capacity in MW. |
| Reactor type | Colour is the unit's reactor type grouped into 6 classes: light water, heavy water, gas-cooled, small modular, other advanced design, and unknown. See AGENTS.md for the exact grouping of GEM's 18 reactor type values. |
| Capacity (MW) | Darker, larger rose-to-crimson dots are bigger units on GEM's Capacity (MW) scale. |
| Start year | Dark-to-light colour runs from units that started before 1990 to those planned for 2030 or later; grey dots have no start year (mostly announced, cancelled or shelved units). |
| Retirement year | Blue-to-pale dots are units with a Retirement Year, darkest for the earliest retirements and palest for retirements planned 2030 or later; grey dots have no Retirement Year (most units still operating or not yet built). |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Nuclear Power Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-nuclear-power-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **August 2026** (source file `Global-Nuclear-Power-Tracker-August-2026.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Nuclear Power Tracker, August 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
