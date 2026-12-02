# Oil and gas trackers

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/catalog.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

GEM puts more than half of world energy supply on oil and gas, and treats each new field and pipeline as both a climate risk and a stranded-asset risk. This is the largest subcatalog here, and it follows the fuel end to end. [Oil and gas extraction](oil-gas-extraction/README.md) holds the fields, with GEM's own field outlines as a polygon layer where it publishes them. [Gas pipelines](gas-pipelines/README.md) and [oil and NGL pipelines](oil-ngl-pipelines/README.md) hold the routes as lines, from GEM's own GeoPackage. [LNG terminals](lng-terminals/README.md) holds the import and export terminals, [LNG carriers](lng-carriers/README.md) the ships that run between them, and [oil and gas plants](oil-gas-plants/README.md) the power stations that burn the fuel. GEM publishes the pipelines, the terminals and the carriers as one tracker, the Global Gas Infrastructure Tracker, and splits the oil and NGL pipelines into the Global Oil Infrastructure Tracker. Each is a separate collection here because each has its own geometry and its own row unit.

GEM's own theme page is [Oil and gas](https://globalenergymonitor.org/oil-and-gas), which links the
trackers, the dashboards and GEM's research on this theme.

## Collections

| Collection | GEM tracker | Release mirrored | Rows | Docs |
|---|---|---|---|---|
| [Global Gas Infrastructure Tracker: gas pipelines (October 2026)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/gas-pipelines/collection.json) | [Global Gas Infrastructure Tracker (gas pipelines)](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) | October 2026 | 4,608 | [README](gas-pipelines/README.md) · [agent guide](gas-pipelines/AGENTS.md) |
| [LNG terminals (units): Global Gas Infrastructure Tracker, October 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/collection.json) | [Global Gas Infrastructure Tracker (LNG terminals)](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) | October 2026 | 1,273 | [README](lng-terminals/README.md) · [agent guide](lng-terminals/AGENTS.md) |
| [Oil and gas power plants (units): Global Oil and Gas Plant Tracker, August 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/collection.json) | [Global Oil and Gas Plant Tracker](https://globalenergymonitor.org/projects/global-oil-gas-plant-tracker/) | August 2026 | 14,099 | [README](oil-gas-plants/README.md) · [agent guide](oil-gas-plants/AGENTS.md) |
| [Global Oil and Gas Extraction Tracker: fields and field outlines (March 2026)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/collection.json) | [Global Oil and Gas Extraction Tracker](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker/) | March 2026 | 7,673 | [README](oil-gas-extraction/README.md) · [agent guide](oil-gas-extraction/AGENTS.md) |
| [Global Oil Infrastructure Tracker: oil and NGL pipelines (June 2026)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-ngl-pipelines/collection.json) | [Global Oil Infrastructure Tracker](https://globalenergymonitor.org/projects/global-oil-infrastructure-tracker/) | June 2026 | 1,926 | [README](oil-ngl-pipelines/README.md) · [agent guide](oil-ngl-pipelines/AGENTS.md) |
| [LNG carriers, at their build shipyard: Global Gas Infrastructure Tracker, June 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/collection.json) | [Global Gas Infrastructure Tracker (LNG carriers)](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) | June 2026 | 1,202 | [README](lng-carriers/README.md) · [agent guide](lng-carriers/AGENTS.md) |

6 collections, 30,781 rows.
Each one has a GeoParquet file you can query in place over HTTP, a PMTiles
file for maps, and at least three map styles. Open one in the
[data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/catalog.json) to see the styles and download the files.

## The other themes

- [Coal trackers](../coal/README.md), 3 collections
- [Renewables and other power trackers](../renewables-and-other-power/README.md), 6 collections
- [Heavy industry trackers](../heavy-industry/README.md), 4 collections
- [Energy transition trackers](../energy-transition/README.md), 1 collection
- [Finance and corporates trackers](../finance-and-corporates/README.md), 3 collections

## License and attribution

All data: © Global Energy Monitor, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Each collection's
README gives GEM's recommended citation for that tracker and links the tracker
page to download the original workbook. GEM does not endorse this mirror.
See the [catalog README](../README.md) for the full statement.
