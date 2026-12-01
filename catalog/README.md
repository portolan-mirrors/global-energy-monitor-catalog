# Global Energy Monitor trackers

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor/catalog.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor)

Asset-level data on the world's energy infrastructure from [Global Energy Monitor](https://globalenergymonitor.org/) (GEM), mirrored as cloud-native GeoParquet and PMTiles with map styles. Each collection is one GEM tracker release: power plants of every fuel, coal mines with mapped mine boundaries, gas pipelines and LNG terminals, each with status, capacity, owner and GEM's own IDs for joining across trackers. GEM researches every record from government, company and media sources and releases the data under CC BY 4.0. This is a mirror; GEM's tracker pages are the authoritative source and the place to download the original workbooks. Read the [agent guide](AGENTS.md) before you query.

## Collections

| Collection | GEM tracker | Release mirrored | Docs |
|---|---|---|---|
| [Global Integrated Power Tracker, September 2026: power plant units and phases worldwide](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor/power-plants/collection.json) | Global Integrated Power Tracker | September 2026 | [README](power-plants/README.md) · [agent guide](power-plants/AGENTS.md) · [GEM page](https://globalenergymonitor.org/projects/global-integrated-power-tracker/) |
| [Global Coal Mine Tracker: coal mines and mine boundaries (August 2026)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor/coal-mines/collection.json) | Global Coal Mine Tracker | August 2026 | [README](coal-mines/README.md) · [agent guide](coal-mines/AGENTS.md) · [GEM page](https://globalenergymonitor.org/projects/global-coal-mine-tracker/) |
| [Global Gas Infrastructure Tracker: gas pipelines (November 2025)](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor/gas-pipelines/collection.json) | Global Gas Infrastructure Tracker (gas pipelines) | November 2025 | [README](gas-pipelines/README.md) · [agent guide](gas-pipelines/AGENTS.md) · [GEM page](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) |
| [LNG terminals (units): Global Gas Infrastructure Tracker, October 2026](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor/lng-terminals/collection.json) | Global Gas Infrastructure Tracker (LNG terminals) | October 2026 | [README](lng-terminals/README.md) · [agent guide](lng-terminals/AGENTS.md) · [GEM page](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) |

Each collection has a GeoParquet file you can query in place, a PMTiles file
for maps, and at least three map styles. Open one in the
[data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor/catalog.json) to see the styles and download
the files.

## Not yet mirrored

These GEM trackers are candidates for later collections. Their workbooks state
CC BY 4.0, with one exception to keep out of any mirror: the Global Methane
Emitters Tracker's "Plumes" tab is CC BY-NC-SA 4.0 and also subject to Carbon
Mapper's terms.

- [Global Coal Plant Tracker](https://globalenergymonitor.org/projects/global-coal-plant-tracker/), July 2026
- [Global Solar Power Tracker](https://globalenergymonitor.org/projects/global-solar-power-tracker/), February 2026
- [Global Wind Power Tracker](https://globalenergymonitor.org/projects/global-wind-power-tracker/), February 2026
- [Global Hydropower Tracker](https://globalenergymonitor.org/projects/global-hydropower-tracker/), March 2026
- [Global Nuclear Power Tracker](https://globalenergymonitor.org/projects/global-nuclear-power-tracker/), August 2026
- [Global Geothermal Power Tracker](https://globalenergymonitor.org/projects/global-geothermal-power-tracker/), March 2026
- [Global Bioenergy Power Tracker](https://globalenergymonitor.org/projects/global-bioenergy-power-tracker/), September 2026
- [Global Oil and Gas Plant Tracker](https://globalenergymonitor.org/projects/global-oil-gas-plant-tracker/), August 2026
- [Global Oil and Gas Extraction Tracker](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker/), March 2026
- [Global Oil Infrastructure Tracker](https://globalenergymonitor.org/projects/global-oil-infrastructure-tracker/), June 2026
- [Global Coal Terminals Tracker](https://globalenergymonitor.org/projects/global-coal-terminals-tracker/), December 2024
- [Global Iron and Steel Tracker](https://globalenergymonitor.org/projects/global-iron-steel-tracker/), September 2026
- [Global Iron Ore Mines Tracker](https://globalenergymonitor.org/projects/global-iron-ore-mines-tracker/), September 2026
- [Global Cement and Concrete Tracker](https://globalenergymonitor.org/projects/global-cement-concrete-tracker/), July 2026
- [Global Chemicals Tracker](https://globalenergymonitor.org/projects/global-chemicals-tracker/), November 2026
- [Global Methane Emitters Tracker](https://globalenergymonitor.org/projects/global-methane-emitters-tracker/), December 2025
- [Global Gas Infrastructure Tracker (LNG carriers)](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/), June 2026
- [Global Energy Ownership Tracker](https://globalenergymonitor.org/projects/global-energy-ownership-tracker/), November 2026
- [Global Coal Project Finance Tracker](https://globalenergymonitor.org/projects/global-coal-project-finance-tracker/), August 2026
- [Gas Finance Tracker](https://globalenergymonitor.org/projects/global-gas-finance-tracker/), July 2026
- [Portal Energético para América Latina](https://globalenergymonitor.org/projects/latin-america-energy-tracker/), October 2026

## License and attribution

All data: © Global Energy Monitor, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), as stated in
each workbook's About sheet and on GEM's [license page](https://globalenergymonitor.org/creative-commons-license).
One caveat GEM itself makes: in the power plants collection, solar records
that carry a TransitionZero ID were partly sourced from TransitionZero's Solar
Asset Mapper under CC BY-NC 4.0, and records with a wiki-solar ID partly from a
proprietary dataset. Both are flagged per row; see that collection's
[agent guide](power-plants/AGENTS.md).
Each collection's README gives GEM's recommended citation for that tracker.
GEM does not endorse this mirror. The original workbooks are not redistributed
here: download them from GEM's tracker pages, which ask for a short
registration so GEM can see who uses its research.

Catalog metadata, styles and tooling: Apache-2.0, maintained in
[github.com/portolan-mirrors/global-energy-monitor-catalog](https://github.com/portolan-mirrors/global-energy-monitor-catalog). Report a problem with the mirror in
the [issue tracker](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues); report a problem with a record to
[GEM](https://globalenergymonitor.org/) through the error form on its tracker page.
