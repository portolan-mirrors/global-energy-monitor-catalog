# Wind power (phases): Global Wind Power Tracker, February 2026

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Where is wind power being built, operating, or abandoned? This collection holds every wind power phase
at or above GEM's 10 MW global cut-off in Global Energy Monitor's February 2026 release of the Global Wind Power
Tracker: 33,248 phases at 27,010 project locations in 165 countries and areas.
Countries with the most phases are China (10,569), Germany (2,685) and Spain (2,171).
Status counts: operating 18,127, pre-construction 6,449, announced 2,257, cancelled 1,780, construction 1,585, cancelled - inferred 4 y 1,128, shelved - inferred 2 y 1,070, shelved 469, retired 349, mothballed 34.

GEM's [Global Wind Power Tracker](https://globalenergymonitor.org/projects/global-wind-power-tracker/) covers both onshore and utility-scale offshore wind (including
floating installations) worldwide, at or above the 10 MW cut-off already named above. GEM's release also
carries a separate, below-threshold sheet for some countries, described further down; it is not published
here. Use the [power plants](../../energy-transition/power-plants/README.md) collection instead of this one
when you want this same wind capacity sitting alongside every other fuel GEM tracks in one table; use this
collection when you want wind-only columns such as installation type (onshore, offshore hard mount, offshore
floating).

**A row is one phase of a project**, not one wind farm. Phases of the same project share `gem_location_id`;
`gem_phase_id` is unique per row, and 3,647 locations have more than one phase.
Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's Latitude and Longitude. Those two
columns are not kept in the file.

**Only the Data sheet is published here.** The tracker's other sheet, `Below_Threshold`, holds
1,841 rows of sub-10-MW projects (below 1 MW excluded even there), reported only for some
countries "when readily available", not as a global census. Mixing it in would silently change what this
collection counts, so it is left out. See [AGENTS.md](AGENTS.md) for the full reasoning.

Caveats worth knowing before you map or sum anything:

- **Onshore vs offshore.** `installation_type` is GEM's own field: Onshore 30,868, Offshore hard mount 917, Offshore mount unknown 724, Offshore floating 436, Unknown 303. Hard mount
  vs floating offshore depends on water depth, per GEM's own note. Operating capacity: onshore
  1,036,357.0 MW, offshore 91,378.0 MW.
- **Cancelled and shelved phases are included** (status counts above); filter on `status` before totalling
  capacity. Reference sum this release: operating capacity 1,128,424.0 MW.
- **Locations are partly approximate.** 16,438 of 33,248 rows are `approximate`
  (nearest city or similar), 16,810 are `exact`.
- `hydrogen` and `associated_storage` hold 1 where GEM flags a phase and are null otherwise;
  255 phases flag hydrogen, 822 flag associated storage.
- **One row holds an apparent typo in `start_year`** (a value far beyond any plausible commissioning date).
  It is kept verbatim; see AGENTS.md.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Wind Power Tracker](https://globalenergymonitor.org/projects/global-wind-power-tracker/) -- the source tracker page, which also carries GEM's interactive map
- [Renewables and Other Power](https://globalenergymonitor.org/renewables-and-other-power) -- GEM's theme page grouping this tracker with its five siblings
- [Wind Farm Capacity by Country/Area (one of GEM's several summary-table tabs)](https://docs.google.com/spreadsheets/d/1q89UKfHE21hFEySRKS7PuO2JTN7rGu0zfXvDJU2smHg/)
- [GEM.Wiki](https://www.gem.wiki)
- Related GEM trackers: [Global Solar Power Tracker](https://globalenergymonitor.org/projects/global-solar-power-tracker/), [Global Hydropower Tracker](https://globalenergymonitor.org/projects/global-hydropower-tracker/), [Global Nuclear Power Tracker](https://globalenergymonitor.org/projects/global-nuclear-power-tracker/), [Global Geothermal Power Tracker](https://globalenergymonitor.org/projects/global-geothermal-power-tracker/), [Global Bioenergy Power Tracker](https://globalenergymonitor.org/projects/global-bioenergy-power-tracker/)
- In this catalog: [solar](../solar/README.md), [hydropower](../hydropower/README.md),
  [nuclear](../nuclear/README.md), [geothermal](../geothermal/README.md), [bioenergy](../bioenergy/README.md),
  [power plants](../../energy-transition/power-plants/README.md) (these same wind assets merged with every
  other fuel GEM tracks), [energy ownership](../../finance-and-corporates/energy-ownership/README.md)
  (owners and parent companies)

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`wind.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/wind.parquet) | 2.4 MB |
| PMTiles | [`wind.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/wind.pmtiles) | 12.7 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Development status (default) | Colour is GEM's status for each wind phase: operating, construction, pre-construction, announced, shelved, cancelled, retired or mothballed; faded colours mark the inferred shelved and cancelled classes. Size follows capacity in MW. |
| Onshore, offshore or floating | GEM's Installation Type for each phase: deep green onshore, teal offshore hard mount, pale teal offshore mount unknown, darkest teal offshore floating, and grey where GEM does not know. |
| Capacity (MW) | Darker, larger teal-to-deep-green dots are bigger phases on GEM's Capacity (MW) scale; band edges are this release's 25th, 50th, 75th, 90th and 99th percentiles. |
| Commissioning era | Dark-to-light teal colour runs from phases that started before 1990 to those planned for 2027 or later; grey dots have no start year (cancelled or shelved phases rarely carry one). |
| Location accuracy | Deep green dots have an exact, source-given location; light green dots are approximate, placed from the nearest city or similar information. |
| Hydrogen or storage flagged phases | Red phases are dedicated to green hydrogen production, blue phases have associated storage, and purple phases have both; faint grey phases have neither flagged. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Wind Power Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-wind-power-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **February 2026** (source file `Global-Wind-Power-Tracker-February-2026.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Wind Power Tracker, February 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
