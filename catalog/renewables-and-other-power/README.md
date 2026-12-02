# Renewables and other power trackers

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/catalog.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

GEM frames wind and solar as the core of the goal to triple renewable capacity by 2030, with hydropower, geothermal, bioenergy and nuclear alongside them. This subcatalog mirrors one GEM tracker per technology: [solar](solar/README.md), [wind](wind/README.md), [hydropower](hydropower/README.md), [nuclear](nuclear/README.md), [geothermal](geothermal/README.md) and [bioenergy](bioenergy/README.md). GEM sets an inclusion threshold per tracker, and states it on each tracker page; the collection README repeats the threshold GEM states for that release. Every row carries capacity, status, owner, start year and GEM's own IDs. Those IDs join each single-fuel collection to the combined [power plants](../energy-transition/power-plants/README.md) collection, which holds the same assets from GEM's Integrated Power release. Use a single-fuel collection when you want the columns GEM only publishes for that technology, and use power plants when you want every fuel in one table.

GEM's own theme page is [Renewables and other power](https://globalenergymonitor.org/renewables-and-other-power), which links the
trackers, the dashboards and GEM's research on this theme.

## Collections

| Collection | GEM tracker | Release mirrored | Rows | Docs |
|---|---|---|---|---|
| [Utility-scale solar (phases): Global Solar Power Tracker, February 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/collection.json) | [Global Solar Power Tracker](https://globalenergymonitor.org/projects/global-solar-power-tracker/) | February 2026 | 103,940 | [README](solar/README.md) · [agent guide](solar/AGENTS.md) |
| [Wind power (phases): Global Wind Power Tracker, February 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/collection.json) | [Global Wind Power Tracker](https://globalenergymonitor.org/projects/global-wind-power-tracker/) | February 2026 | 33,248 | [README](wind/README.md) · [agent guide](wind/AGENTS.md) |
| [Hydropower projects (units): Global Hydropower Tracker, March 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/collection.json) | [Global Hydropower Tracker](https://globalenergymonitor.org/projects/global-hydropower-tracker/) | March 2026 | 6,772 | [README](hydropower/README.md) · [agent guide](hydropower/AGENTS.md) |
| [Nuclear power units: Global Nuclear Power Tracker, August 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/collection.json) | [Global Nuclear Power Tracker](https://globalenergymonitor.org/projects/global-nuclear-power-tracker/) | August 2026 | 1,825 | [README](nuclear/README.md) · [agent guide](nuclear/AGENTS.md) |
| [Geothermal power units: Global Geothermal Power Tracker, March 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/geothermal/collection.json) | [Global Geothermal Power Tracker](https://globalenergymonitor.org/projects/global-geothermal-power-tracker/) | March 2026 | 835 | [README](geothermal/README.md) · [agent guide](geothermal/AGENTS.md) |
| [Bioenergy power units: Global Bioenergy Power Tracker, September 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/collection.json) | [Global Bioenergy Power Tracker](https://globalenergymonitor.org/projects/global-bioenergy-power-tracker/) | September 2026 | 4,815 | [README](bioenergy/README.md) · [agent guide](bioenergy/AGENTS.md) |

6 collections, 151,435 rows.
Each one has a GeoParquet file you can query in place over HTTP, a PMTiles
file for maps, and at least three map styles. Open one in the
[data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/catalog.json) to see the styles and download the files.

## The other themes

- [Coal trackers](../coal/README.md), 3 collections
- [Oil and gas trackers](../oil-and-gas/README.md), 6 collections
- [Heavy industry trackers](../heavy-industry/README.md), 4 collections
- [Energy transition trackers](../energy-transition/README.md), 1 collection
- [Finance and corporates trackers](../finance-and-corporates/README.md), 3 collections

## License and attribution

All data: © Global Energy Monitor, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Each collection's
README gives GEM's recommended citation for that tracker and links the tracker
page to download the original workbook. GEM does not endorse this mirror.
See the [catalog README](../README.md) for the full statement.
