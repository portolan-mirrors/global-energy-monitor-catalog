# Coal trackers

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/catalog.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

GEM calls coal the world's most carbon-intensive fuel, burned mainly for electricity and steel, with emissions released at every step from the mine face to the furnace. This subcatalog mirrors the GEM trackers that follow that chain. The [coal mines](coal-mines/README.md) collection holds mine-level capacity, owner and status, with GEM's own mapped mine boundaries as a second layer. The [coal terminals](coal-terminals/README.md) collection holds the ports that load and unload the coal. The [methane emitters](methane-emitters/README.md) collection holds GEM's facility-level methane estimates for coal and for other fossil fuels. Mine IDs join the three, and they join on to the finance and ownership collections. GEM's Global Coal Plant Tracker is not mirrored here, because the [power plants](../energy-transition/power-plants/README.md) collection already carries every coal unit from GEM's Integrated Power release.

GEM's own theme page is [Coal](https://globalenergymonitor.org/coal), which links the
trackers, the dashboards and GEM's research on this theme.

## Collections

| Collection | GEM tracker | Release mirrored | Rows | Docs |
|---|---|---|---|---|
| [Global Coal Mine Tracker: coal mines and mine boundaries (August 2026)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/collection.json) | [Global Coal Mine Tracker](https://globalenergymonitor.org/projects/global-coal-mine-tracker/) | August 2026 | 7,138 | [README](coal-mines/README.md) · [agent guide](coal-mines/AGENTS.md) |
| [Coal terminals: Global Coal Terminals Tracker, December 2024](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/collection.json) | [Global Coal Terminals Tracker](https://globalenergymonitor.org/projects/global-coal-terminals-tracker/) | December 2024 | 521 | [README](coal-terminals/README.md) · [agent guide](coal-terminals/AGENTS.md) |
| [Global Methane Emitters Tracker: mines, terminals, extraction areas, reserves and pipelines (December 2025)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/collection.json) | [Global Methane Emitters Tracker](https://globalenergymonitor.org/projects/global-methane-emitters-tracker/) | December 2025 | 16,453 | [README](methane-emitters/README.md) · [agent guide](methane-emitters/AGENTS.md) |

3 collections, 24,112 rows.
Each one has a GeoParquet file you can query in place over HTTP, a PMTiles
file for maps, and at least three map styles. Open one in the
[data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/catalog.json) to see the styles and download the files.

## The other themes

- [Oil and gas trackers](../oil-and-gas/README.md), 6 collections
- [Renewables and other power trackers](../renewables-and-other-power/README.md), 6 collections
- [Heavy industry trackers](../heavy-industry/README.md), 4 collections
- [Energy transition trackers](../energy-transition/README.md), 1 collection
- [Finance and corporates trackers](../finance-and-corporates/README.md), 3 collections

## License and attribution

All data: © Global Energy Monitor, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Each collection's
README gives GEM's recommended citation for that tracker and links the tracker
page to download the original workbook. GEM does not endorse this mirror.
See the [catalog README](../README.md) for the full statement.
