# Hydropower projects (units): Global Hydropower Tracker, March 2026

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Where is hydropower being built, operating, or abandoned? This collection holds every hydropower project unit
in Global Energy Monitor's March 2026 release of the Global Hydropower Tracker: 6,772 units at
6,709 project locations in 149 countries and areas. Countries with the most units
are China (1,386), India (527) and United States (519). Status counts: operating 4,746, pre-construction 604, announced 528, construction 345, shelved - inferred 2 y 170, cancelled - inferred 4 y 167, cancelled 92, shelved 84, mothballed 23, retired 13.

GEM's [Global Hydropower Tracker](https://globalenergymonitor.org/projects/global-hydropower-tracker/) covers both conventional hydropower and pumped storage hydropower
worldwide. Unlike the wind (10 MW+) and solar (1 MW+) trackers in this same catalog theme, this tracker's
public tracker page states no minimum capacity threshold; GEM's workbook for this release nonetheless splits
its own `Data` and `Below_Threshold` sheets at specific cutoffs, covered below and in AGENTS.md, so "no
threshold on the tracker page" should not be read as "every known hydropower project of every size is in this
file." Use the [power plants](../../energy-transition/power-plants/README.md) collection instead of this one
when you want this same hydropower capacity sitting alongside every other fuel GEM tracks in one table; use
this collection when you want hydropower-only columns such as technology type or the binational capacity
split.

**A row is one unit of a project**, not always one dam. Units of the same project share `gem_location_id`
(62 locations have more than one unit); `gem_unit_id` is unique per row. Geometry is a Point
in OGC:CRS84 (longitude, latitude), built from GEM's Latitude and Longitude. Those two columns are not kept
in the file.

**Only the Data sheet is published here.** The tracker's other sheet, `Below_Threshold`, has 251
rows at projects of 10-29 MW, a capacity band GEM tracks separately
from this sheet's 30 MW and above cut-off. Mixing the two bands into one layer would blur that distinction,
so it is left out. See [AGENTS.md](AGENTS.md) for the full reasoning.

Caveats worth knowing before you map or sum anything:

- **72 projects are binational**, sitting on an international boundary. Their capacity is
  split across `country_area_1_capacity_mw` and `country_area_2_capacity_mw`; the second is 0, not null, for
  the rest of the projects.
- **Technology type has combined classes.** `technology_type` includes 'conventional and pumped storage' and
  'conventional and run-of-river' alongside the three pure classes; match pumped storage with `LIKE`, not `=`,
  to catch both (1,064 units use pumped storage in any combination).
- **Cancelled and shelved units are included** (status counts above); filter on `status` before totalling
  capacity. Reference sum this release: operating capacity 1,275,000 MW.
- **Locations are partly approximate**: GEM marks 1,830 of 6,772 rows `approximate`
  rather than `exact`.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Hydropower Tracker](https://globalenergymonitor.org/projects/global-hydropower-tracker/) -- the source tracker page, which also carries GEM's interactive map
- [Renewables and Other Power](https://globalenergymonitor.org/renewables-and-other-power) -- GEM's theme page grouping this tracker with its five siblings
- [Hydropower Capacity by Country/Area (MW) (one of GEM's several summary-table tabs)](https://docs.google.com/spreadsheets/d/1Z51wr7aJj_LwvgqwCvS1RKPawpzqG4lc0bny-rrk0qA/)
- [Hydroelectric power plants](https://www.gem.wiki/Category:Hydroelectric_power_plants) on GEM.Wiki
- Related GEM trackers: [Global Solar Power Tracker](https://globalenergymonitor.org/projects/global-solar-power-tracker/), [Global Wind Power Tracker](https://globalenergymonitor.org/projects/global-wind-power-tracker/), [Global Nuclear Power Tracker](https://globalenergymonitor.org/projects/global-nuclear-power-tracker/), [Global Geothermal Power Tracker](https://globalenergymonitor.org/projects/global-geothermal-power-tracker/), [Global Bioenergy Power Tracker](https://globalenergymonitor.org/projects/global-bioenergy-power-tracker/)
- In this catalog: [solar](../solar/README.md), [wind](../wind/README.md),
  [nuclear](../nuclear/README.md), [geothermal](../geothermal/README.md), [bioenergy](../bioenergy/README.md),
  [power plants](../../energy-transition/power-plants/README.md) (these same hydropower assets merged with
  every other fuel GEM tracks), [energy ownership](../../finance-and-corporates/energy-ownership/README.md)
  (owners and parent companies)

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`hydropower.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/hydropower.parquet) | 0.6 MB |
| PMTiles | [`hydropower.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/hydropower.pmtiles) | 2.9 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Development status (default) | Colour is GEM's status for each project: operating, construction, pre-construction, announced, shelved, cancelled, retired or mothballed; faded colours mark the inferred shelved and cancelled classes. Size follows capacity in MW. |
| Technology type | Cyan dots are pumped storage, blue dots are conventional storage, teal dots are run-of-river; mixed-technology and unknown projects are shown in their own colours. |
| Binational projects | Orange dots sit on an international boundary and share capacity between two countries; blue dots are within a single country. |
| Capacity (MW) | Darker, larger ice-blue-to-indigo dots are bigger projects on GEM's Capacity (MW) scale. |
| Commissioning era | Dark-to-light colour runs from projects commissioned before 1990 to those planned for 2027 or later, using the actual start year where GEM has one and the latest planned year otherwise; grey dots have no start year. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Hydropower Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-hydropower-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **March 2026** (source file `Global-Hydropower-Tracker-March-2026.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Hydropower Tracker, March 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
