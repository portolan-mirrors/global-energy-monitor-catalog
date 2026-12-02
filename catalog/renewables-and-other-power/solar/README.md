# Utility-scale solar (phases): Global Solar Power Tracker, February 2026

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Where is utility-scale solar being built, operating, or abandoned? This collection holds every utility-scale
(1 MW and above) solar phase in Global Energy Monitor's February 2026 release of the Global Solar Power Tracker:
103,940 phases at 94,491 project locations in 214 countries and areas. Countries
with the most phases are China (17,756), Japan (10,716) and United States (8,700). Status counts:
operating 81,377, pre-construction 12,715, announced 3,092, construction 2,844, cancelled 1,401, shelved - inferred 2 y 1,118, cancelled - inferred 4 y 859, shelved 470, retired 46, mothballed 18.

GEM's [Global Solar Power Tracker](https://globalenergymonitor.org/projects/global-solar-power-tracker/) covers two different things: facility-level data on utility-scale
solar power facilities (1 MW and above, the threshold already named above), which this collection mirrors, and
a separate, country-aggregated distributed-solar sheet for a smaller set of countries, which it does not (see
below). Use the [power plants](../../energy-transition/power-plants/README.md) collection instead of this one
when you want this same solar capacity sitting alongside every other fuel GEM tracks in one table; use this
collection when you want solar-only columns such as capacity rating convention or the TransitionZero/wiki-solar
licensing flags below. GEM's [coal mines](../../coal/coal-mines/README.md) collection also documents
GEM's coal-mine-to-solar conversion research, if that is the join you need.

**A row is one phase of a project**, not one plant. Phases of the same project share `gem_location_id`;
`gem_phase_id` is unique per row. Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's
Latitude and Longitude. Those two columns are not kept in the file.

**Only the utility-scale sheet is published here.** The tracker's other sheet, `Distributed_1_MW`, has
31 rows, one per country, with no coordinates and no GEM ID: 31 countries and
areas reporting roughly 896,150 MW of below-1-MW distributed solar in total. It cannot be mapped
or joined to this collection, so it is left out. See [AGENTS.md](AGENTS.md) for the full reasoning.

Caveats worth knowing before you map or sum anything:

- **GEM sources some rows from third parties under other licenses.** 18,763 rows carry a
  TransitionZero ID (CC BY-NC 4.0) and 4,854 carry a wiki-solar ID (proprietary); 1,278
  carry both. They are **kept**, flagged by `transitionzero_sourced` and `wikisolar_sourced`
  (81,601 of 103,940 rows are GEM's own research only). Read the license section below
  and AGENTS.md before any commercial use.
- **Capacity has two incompatible conventions.** `capacity_rating` is `MWac`, `MWp/dc` or `unknown`
  (MWac 46,601, unknown 34,071, MWp/dc 23,268); `unknown` is GEM's own value, not a missing value, and marks rows where the
  convention is not stated. `capacity_mw` is comparable in magnitude across rows (median 3.9,
  max 32,000 MW) but not in convention.
- **Locations carry a casing duplicate.** `location_accuracy` holds `exact` (55,277),
  `approximate` (48,592) and a capitalised duplicate `Approximate` (71),
  kept verbatim rather than merged.
- **Cancelled and shelved phases are included** (status counts above); filter on `status` before totalling
  capacity.
- `hydrogen` and `associated_storage` hold 1 where GEM flags a phase and are null otherwise.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Solar Power Tracker](https://globalenergymonitor.org/projects/global-solar-power-tracker/) -- the source tracker page, which also carries GEM's interactive map
- [Renewables and Other Power](https://globalenergymonitor.org/renewables-and-other-power) -- GEM's theme page grouping this tracker with its five siblings
- [Total Solar Capacity by Country/Area (one of GEM's several summary-table tabs)](https://docs.google.com/spreadsheets/d/1cxeu_WZ4GaKWET0RMvm6ERdd9RrJTEWt7IJzb0_66n8/)
- [Global Solar Power Tracker Methodology](https://www.gem.wiki/Global_Solar_Power_Tracker_Methodology) on GEM.Wiki
- Related GEM trackers: [Global Wind Power Tracker](https://globalenergymonitor.org/projects/global-wind-power-tracker/), [Global Hydropower Tracker](https://globalenergymonitor.org/projects/global-hydropower-tracker/), [Global Nuclear Power Tracker](https://globalenergymonitor.org/projects/global-nuclear-power-tracker/), [Global Geothermal Power Tracker](https://globalenergymonitor.org/projects/global-geothermal-power-tracker/), [Global Bioenergy Power Tracker](https://globalenergymonitor.org/projects/global-bioenergy-power-tracker/)
- In this catalog: [wind](../wind/README.md), [hydropower](../hydropower/README.md),
  [nuclear](../nuclear/README.md), [geothermal](../geothermal/README.md), [bioenergy](../bioenergy/README.md),
  [power plants](../../energy-transition/power-plants/README.md) (these same solar assets merged with every
  other fuel GEM tracks), [energy ownership](../../finance-and-corporates/energy-ownership/README.md)
  (owners and parent companies), [coal mines](../../coal/coal-mines/README.md) (GEM's coal-mine-to-solar
  conversion tracking)

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`solar.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/solar.parquet) | 6.5 MB |
| PMTiles | [`solar.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/solar.pmtiles) | 28.8 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Development status (default) | Colour is GEM's status for each utility-scale phase: operating, construction, pre-construction, announced, shelved, cancelled, retired or mothballed; faded colours mark the inferred shelved and cancelled classes. Size follows capacity in MW. |
| Capacity (MW) | Darker, larger yellow-to-red dots are bigger phases on GEM's Capacity (MW) scale. |
| Technology type | Blue dots use photovoltaic (PV) cells, pale blue dots are assumed PV where GEM found no technology stated, and orange dots are solar thermal. |
| Capacity rating convention | Which capacity convention GEM reports: MWac (grid-tied AC), MWp/dc (panel DC/peak rating) or unknown where GEM could not tell. The two conventions are not directly comparable. |
| Start year | Dark-to-light colour runs from phases that started before 1990 to those planned for 2027 or later; grey dots have no start year (cancelled or shelved phases rarely carry one). |
| Third-party sourced rows (licensing) | Red dots carry a TransitionZero ID (CC BY-NC 4.0), purple dots a wiki-solar ID (proprietary), and magenta dots both; pale grey dots are sourced by GEM alone. See AGENTS.md before any commercial use. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Solar Power Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-solar-power-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **February 2026** (source file `Global-Solar-Power-Tracker-February-2026.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Solar Power Tracker, February 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
