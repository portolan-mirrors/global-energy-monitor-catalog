# Finance and corporates trackers

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/catalog.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

GEM treats the money behind energy infrastructure as a lever in its own right, and publishes trackers that name the owners and the lenders. The [energy ownership](energy-ownership/README.md) collection is the join hub of this whole catalog: it maps an asset to the company that runs it and up the chain to the ultimate parent, and GEM's `E…` entity IDs appear in the owner and parent columns of nearly every other collection here. The [coal finance](coal-finance/README.md) and [gas finance](gas-finance/README.md) collections hold project-level financing deals, with lenders, underwriters, amounts and dates. Read the scope note in each finance collection before you total anything: GEM states the countries and the asset classes each finance tracker covers, and neither one covers the whole world.

GEM's own theme page is [Finance and corporates](https://globalenergymonitor.org/finance-and-corporates), which links the
trackers, the dashboards and GEM's research on this theme.

## Collections

| Collection | GEM tracker | Release mirrored | Rows | Docs |
|---|---|---|---|---|
| [Global Energy Ownership Tracker: mapped assets and full ownership tables (November 2026)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/collection.json) | [Global Energy Ownership Tracker](https://globalenergymonitor.org/projects/global-energy-ownership-tracker/) | November 2026 | 50,655 | [README](energy-ownership/README.md) · [agent guide](energy-ownership/AGENTS.md) |
| [Coal project finance (financier rows): Global Coal Project Finance Tracker, August 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/collection.json) | [Global Coal Project Finance Tracker](https://globalenergymonitor.org/projects/global-coal-project-finance-tracker/) | August 2026 | 6,745 | [README](coal-finance/README.md) · [agent guide](coal-finance/AGENTS.md) |
| [Gas Finance Tracker: mapped finance rows (July 2026)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/collection.json) | [Gas Finance Tracker](https://globalenergymonitor.org/projects/global-gas-finance-tracker/) | July 2026 | 806 | [README](gas-finance/README.md) · [agent guide](gas-finance/AGENTS.md) |

3 collections, 58,206 rows.
Each one has a GeoParquet file you can query in place over HTTP, a PMTiles
file for maps, and at least three map styles. Open one in the
[data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/catalog.json) to see the styles and download the files.

## The other themes

- [Coal trackers](../coal/README.md), 3 collections
- [Oil and gas trackers](../oil-and-gas/README.md), 6 collections
- [Renewables and other power trackers](../renewables-and-other-power/README.md), 6 collections
- [Heavy industry trackers](../heavy-industry/README.md), 4 collections
- [Energy transition trackers](../energy-transition/README.md), 1 collection

## License and attribution

All data: © Global Energy Monitor, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Each collection's
README gives GEM's recommended citation for that tracker and links the tracker
page to download the original workbook. GEM does not endorse this mirror.
See the [catalog README](../README.md) for the full statement.
