# Global Energy Monitor trackers

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/catalog.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Asset-level data on the world's energy infrastructure from [Global Energy Monitor](https://globalenergymonitor.org/) (GEM), mirrored as cloud-native GeoParquet and PMTiles with map styles. Every power plant of every fuel, the coal mines and oil and gas fields that supply them, the pipelines, terminals and carriers that move the fuel, the steel, cement, iron ore and chemical plants that burn it, the methane they leak, and the companies and banks behind them. One collection per GEM tracker release, grouped into the same six themes GEM uses on its own site. Each row carries status, capacity, owner, location and GEM's own IDs, which join across every tracker here. GEM researches each record from government filings, company reports, satellite imagery and news, and releases the data under CC BY 4.0. This is a mirror. GEM's tracker pages are the authoritative source and the place to download the original workbooks. Read the [agent guide](AGENTS.md) before you query.

23 collections, 455,415 rows, in 6 themes.

## Collections by theme

### [Coal](coal/README.md)

Coal from the pit to the port, and the methane that escapes along the way.

| Collection | GEM tracker | Release | Rows | Docs |
|---|---|---|---|---|
| [Global Coal Mine Tracker: coal mines and mine boundaries (August 2026)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/collection.json) | [Global Coal Mine Tracker](https://globalenergymonitor.org/projects/global-coal-mine-tracker/) | August 2026 | 7,138 | [README](coal/coal-mines/README.md) · [agent guide](coal/coal-mines/AGENTS.md) |
| [Coal terminals: Global Coal Terminals Tracker, December 2024](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/collection.json) | [Global Coal Terminals Tracker](https://globalenergymonitor.org/projects/global-coal-terminals-tracker/) | December 2024 | 521 | [README](coal/coal-terminals/README.md) · [agent guide](coal/coal-terminals/AGENTS.md) |
| [Global Methane Emitters Tracker: mines, terminals, extraction areas, reserves and pipelines (December 2025)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/collection.json) | [Global Methane Emitters Tracker](https://globalenergymonitor.org/projects/global-methane-emitters-tracker/) | December 2025 | 16,453 | [README](coal/methane-emitters/README.md) · [agent guide](coal/methane-emitters/AGENTS.md) |

### [Oil and gas](oil-and-gas/README.md)

Where oil and gas come out of the ground, and everything that moves and burns them.

| Collection | GEM tracker | Release | Rows | Docs |
|---|---|---|---|---|
| [Global Gas Infrastructure Tracker: gas pipelines (October 2026)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/gas-pipelines/collection.json) | [Global Gas Infrastructure Tracker (gas pipelines)](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) | October 2026 | 4,608 | [README](oil-and-gas/gas-pipelines/README.md) · [agent guide](oil-and-gas/gas-pipelines/AGENTS.md) |
| [LNG terminals (units): Global Gas Infrastructure Tracker, October 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/collection.json) | [Global Gas Infrastructure Tracker (LNG terminals)](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) | October 2026 | 1,273 | [README](oil-and-gas/lng-terminals/README.md) · [agent guide](oil-and-gas/lng-terminals/AGENTS.md) |
| [Oil and gas power plants (units): Global Oil and Gas Plant Tracker, August 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/collection.json) | [Global Oil and Gas Plant Tracker](https://globalenergymonitor.org/projects/global-oil-gas-plant-tracker/) | August 2026 | 14,099 | [README](oil-and-gas/oil-gas-plants/README.md) · [agent guide](oil-and-gas/oil-gas-plants/AGENTS.md) |
| [Global Oil and Gas Extraction Tracker: fields and field outlines (March 2026)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/collection.json) | [Global Oil and Gas Extraction Tracker](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker/) | March 2026 | 7,673 | [README](oil-and-gas/oil-gas-extraction/README.md) · [agent guide](oil-and-gas/oil-gas-extraction/AGENTS.md) |
| [Global Oil Infrastructure Tracker: oil and NGL pipelines (June 2026)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-ngl-pipelines/collection.json) | [Global Oil Infrastructure Tracker](https://globalenergymonitor.org/projects/global-oil-infrastructure-tracker/) | June 2026 | 1,926 | [README](oil-and-gas/oil-ngl-pipelines/README.md) · [agent guide](oil-and-gas/oil-ngl-pipelines/AGENTS.md) |
| [LNG carriers, at their build shipyard: Global Gas Infrastructure Tracker, June 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/collection.json) | [Global Gas Infrastructure Tracker (LNG carriers)](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) | June 2026 | 1,202 | [README](oil-and-gas/lng-carriers/README.md) · [agent guide](oil-and-gas/lng-carriers/AGENTS.md) |

### [Renewables and other power](renewables-and-other-power/README.md)

Every non-fossil generation technology GEM tracks, one collection per fuel.

| Collection | GEM tracker | Release | Rows | Docs |
|---|---|---|---|---|
| [Utility-scale solar (phases): Global Solar Power Tracker, February 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/collection.json) | [Global Solar Power Tracker](https://globalenergymonitor.org/projects/global-solar-power-tracker/) | February 2026 | 103,940 | [README](renewables-and-other-power/solar/README.md) · [agent guide](renewables-and-other-power/solar/AGENTS.md) |
| [Wind power (phases): Global Wind Power Tracker, February 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/collection.json) | [Global Wind Power Tracker](https://globalenergymonitor.org/projects/global-wind-power-tracker/) | February 2026 | 33,248 | [README](renewables-and-other-power/wind/README.md) · [agent guide](renewables-and-other-power/wind/AGENTS.md) |
| [Hydropower projects (units): Global Hydropower Tracker, March 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/collection.json) | [Global Hydropower Tracker](https://globalenergymonitor.org/projects/global-hydropower-tracker/) | March 2026 | 6,772 | [README](renewables-and-other-power/hydropower/README.md) · [agent guide](renewables-and-other-power/hydropower/AGENTS.md) |
| [Nuclear power units: Global Nuclear Power Tracker, August 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/collection.json) | [Global Nuclear Power Tracker](https://globalenergymonitor.org/projects/global-nuclear-power-tracker/) | August 2026 | 1,825 | [README](renewables-and-other-power/nuclear/README.md) · [agent guide](renewables-and-other-power/nuclear/AGENTS.md) |
| [Geothermal power units: Global Geothermal Power Tracker, March 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/geothermal/collection.json) | [Global Geothermal Power Tracker](https://globalenergymonitor.org/projects/global-geothermal-power-tracker/) | March 2026 | 835 | [README](renewables-and-other-power/geothermal/README.md) · [agent guide](renewables-and-other-power/geothermal/AGENTS.md) |
| [Bioenergy power units: Global Bioenergy Power Tracker, September 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/collection.json) | [Global Bioenergy Power Tracker](https://globalenergymonitor.org/projects/global-bioenergy-power-tracker/) | September 2026 | 4,815 | [README](renewables-and-other-power/bioenergy/README.md) · [agent guide](renewables-and-other-power/bioenergy/AGENTS.md) |

### [Heavy industry](heavy-industry/README.md)

The steel, cement, iron ore and chemical plants that burn the fuel.

| Collection | GEM tracker | Release | Rows | Docs |
|---|---|---|---|---|
| [Iron and steel plants: Global Iron and Steel Tracker, September 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/collection.json) | [Global Iron and Steel Tracker](https://globalenergymonitor.org/projects/global-iron-steel-tracker/) | September 2026 | 1,293 | [README](heavy-industry/iron-steel-plants/README.md) · [agent guide](heavy-industry/iron-steel-plants/AGENTS.md) |
| [Iron ore mines: Global Iron Ore Mines Tracker, September 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/collection.json) | [Global Iron Ore Mines Tracker](https://globalenergymonitor.org/projects/global-iron-ore-mines-tracker/) | September 2026 | 980 | [README](heavy-industry/iron-ore-mines/README.md) · [agent guide](heavy-industry/iron-ore-mines/AGENTS.md) |
| [Cement and concrete plants: Global Cement and Concrete Tracker, July 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/collection.json) | [Global Cement and Concrete Tracker](https://globalenergymonitor.org/projects/global-cement-concrete-tracker/) | July 2026 | 3,884 | [README](heavy-industry/cement-plants/README.md) · [agent guide](heavy-industry/cement-plants/AGENTS.md) |
| [Chemical plants: Global Chemicals Tracker, November 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/collection.json) | [Global Chemicals Tracker](https://globalenergymonitor.org/projects/global-chemicals-tracker/) | November 2026 | 1,320 | [README](heavy-industry/chemical-plants/README.md) · [agent guide](heavy-industry/chemical-plants/AGENTS.md) |

### [Energy transition](energy-transition/README.md)

Every power plant of every fuel in one table.

| Collection | GEM tracker | Release | Rows | Docs |
|---|---|---|---|---|
| [Global Integrated Power Tracker, September 2026: power plant units and phases worldwide](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/collection.json) | [Global Integrated Power Tracker](https://globalenergymonitor.org/projects/global-integrated-power-tracker/) | September 2026 | 183,404 | [README](energy-transition/power-plants/README.md) · [agent guide](energy-transition/power-plants/AGENTS.md) |

### [Finance and corporates](finance-and-corporates/README.md)

Who owns the assets, and who paid for them.

| Collection | GEM tracker | Release | Rows | Docs |
|---|---|---|---|---|
| [Global Energy Ownership Tracker: mapped assets and full ownership tables (November 2026)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/collection.json) | [Global Energy Ownership Tracker](https://globalenergymonitor.org/projects/global-energy-ownership-tracker/) | November 2026 | 50,655 | [README](finance-and-corporates/energy-ownership/README.md) · [agent guide](finance-and-corporates/energy-ownership/AGENTS.md) |
| [Coal project finance (financier rows): Global Coal Project Finance Tracker, August 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/collection.json) | [Global Coal Project Finance Tracker](https://globalenergymonitor.org/projects/global-coal-project-finance-tracker/) | August 2026 | 6,745 | [README](finance-and-corporates/coal-finance/README.md) · [agent guide](finance-and-corporates/coal-finance/AGENTS.md) |
| [Gas Finance Tracker: mapped finance rows (July 2026)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/collection.json) | [Gas Finance Tracker](https://globalenergymonitor.org/projects/global-gas-finance-tracker/) | July 2026 | 806 | [README](finance-and-corporates/gas-finance/README.md) · [agent guide](finance-and-corporates/gas-finance/AGENTS.md) |

Each collection has a GeoParquet file you can query in place over HTTP range
requests, a PMTiles file for maps, and at least three map styles. Open one in
the [data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/catalog.json) to see the styles and
download the files.

## Not yet mirrored

These GEM trackers are candidates for later collections. Their workbooks state
CC BY 4.0, with one exception to keep out of any mirror: the Global Methane
Emitters Tracker's "Plumes" tab is CC BY-NC-SA 4.0 and also subject to Carbon
Mapper's terms.

- [Global Coal Plant Tracker](https://globalenergymonitor.org/projects/global-coal-plant-tracker/), July 2026 — would sit under [Coal](coal/README.md)
- [Portal Energético para América Latina](https://globalenergymonitor.org/projects/latin-america-energy-tracker/), October 2026 — would sit under [Energy transition](energy-transition/README.md)

## License and attribution

All data: © Global Energy Monitor, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), as stated in
each workbook's About sheet and on GEM's [license page](https://globalenergymonitor.org/creative-commons-license).
One caveat GEM itself makes: in the power plants and solar collections, solar
records that carry a TransitionZero ID were partly sourced from TransitionZero's
Solar Asset Mapper under CC BY-NC 4.0, and records with a wiki-solar ID partly
from a proprietary dataset. Both are flagged per row; see the
[power plants agent guide](energy-transition/power-plants/AGENTS.md).
Each collection's README gives GEM's recommended citation for that tracker.
GEM does not endorse this mirror. The original workbooks are not redistributed
here: download them from GEM's tracker pages, which ask for a short
registration so GEM can see who uses its research.

Catalog metadata, styles and tooling: Apache-2.0, maintained in
[github.com/portolan-mirrors/global-energy-monitor-catalog](https://github.com/portolan-mirrors/global-energy-monitor-catalog). Report a problem with the mirror in
the [issue tracker](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues); report a problem with a record to
[GEM](https://globalenergymonitor.org/) through the error form on its tracker page.
