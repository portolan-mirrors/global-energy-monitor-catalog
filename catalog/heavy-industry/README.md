# Heavy industry trackers

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/catalog.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

GEM puts steel, cement and chemicals at about 70 percent of industrial carbon dioxide emissions, and argues that cutting them needs asset-level data on production routes, fuels and new technology. This subcatalog mirrors four GEM trackers: [iron and steel plants](iron-steel-plants/README.md), [cement plants](cement-plants/README.md), [iron ore mines](iron-ore-mines/README.md) and [chemical plants](chemical-plants/README.md). These trackers describe a plant and its separate production units, so several collections here publish both levels and the README says which level a row is. Production route matters more than capacity alone in this theme: a blast furnace and an electric arc furnace of the same size have very different emissions, and GEM records the route per unit.

GEM's own theme page is [Heavy industry](https://globalenergymonitor.org/heavy-industry), which links the
trackers, the dashboards and GEM's research on this theme.

## Collections

| Collection | GEM tracker | Release mirrored | Rows | Docs |
|---|---|---|---|---|
| [Iron and steel plants: Global Iron and Steel Tracker, September 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/collection.json) | [Global Iron and Steel Tracker](https://globalenergymonitor.org/projects/global-iron-steel-tracker/) | September 2026 | 1,293 | [README](iron-steel-plants/README.md) · [agent guide](iron-steel-plants/AGENTS.md) |
| [Iron ore mines: Global Iron Ore Mines Tracker, September 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/collection.json) | [Global Iron Ore Mines Tracker](https://globalenergymonitor.org/projects/global-iron-ore-mines-tracker/) | September 2026 | 980 | [README](iron-ore-mines/README.md) · [agent guide](iron-ore-mines/AGENTS.md) |
| [Cement and concrete plants: Global Cement and Concrete Tracker, July 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/collection.json) | [Global Cement and Concrete Tracker](https://globalenergymonitor.org/projects/global-cement-concrete-tracker/) | July 2026 | 3,884 | [README](cement-plants/README.md) · [agent guide](cement-plants/AGENTS.md) |
| [Chemical plants: Global Chemicals Tracker, November 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/collection.json) | [Global Chemicals Tracker](https://globalenergymonitor.org/projects/global-chemicals-tracker/) | November 2026 | 1,320 | [README](chemical-plants/README.md) · [agent guide](chemical-plants/AGENTS.md) |

4 collections, 7,477 rows.
Each one has a GeoParquet file you can query in place over HTTP, a PMTiles
file for maps, and at least three map styles. Open one in the
[data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/catalog.json) to see the styles and download the files.

## The other themes

- [Coal trackers](../coal/README.md), 3 collections
- [Oil and gas trackers](../oil-and-gas/README.md), 6 collections
- [Renewables and other power trackers](../renewables-and-other-power/README.md), 6 collections
- [Energy transition trackers](../energy-transition/README.md), 1 collection
- [Finance and corporates trackers](../finance-and-corporates/README.md), 3 collections

## License and attribution

All data: © Global Energy Monitor, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Each collection's
README gives GEM's recommended citation for that tracker and links the tracker
page to download the original workbook. GEM does not endorse this mirror.
See the [catalog README](../README.md) for the full statement.
