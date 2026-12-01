# LNG terminals (units): Global Gas Infrastructure Tracker, October 2026

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor/lng-terminals/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor)

Where is LNG being imported, exported, built or abandoned? This collection holds every LNG terminal unit in Global
Energy Monitor's October 2026 release of the Global Gas Infrastructure Tracker: 1,268 units at 840
terminals in 114 countries and areas. 779 units are import
(regasification) terminals and 489 are export (liquefaction) terminals. Countries with the
most units are United States (175), China (158) and Japan (59).

**A row is one unit of a terminal**: a train, a phase, an expansion or a revival, not a whole terminal. Units of the
same terminal share `projectid`; `unitid` is unique per row. Status is by unit, so one terminal can have operating and
cancelled rows. Status counts: operating 404, cancelled 339, proposed 257, construction 111, shelved 98, retired 30, mothballed 15, idled 14.

Caveats worth knowing before you map or sum anything:

- **Capacity is in mixed units** in `capacity`/`capacityunits` (153 rows are not in mtpa). Use `capacityinmtpa`,
  GEM's normalized value (median 3.7, max 54.5 mtpa; null for 155 units with no capacity reported).
- **Locations are partly approximate**: GEM marks 563 of 1,268 rows as not exact
  (`accuracy` values: `approximate`, `exact`), and units of the same terminal often share one point.
- **Cancelled and shelved units are included** (339 cancelled, 98 shelved); filter on `status` before totalling capacity.
- The `offshore`, `floating` and `ccs` flags hold 1 where GEM flags a unit and are null otherwise.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`lng-terminals.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor/lng-terminals/lng-terminals.parquet) | 0.2 MB |
| PMTiles | [`lng-terminals.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor/lng-terminals/lng-terminals.pmtiles) | 0.8 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| LNG import and export terminals (default) | Cyan dots import LNG (regasification) and magenta dots export it (liquefaction); strong dots are operating or under construction, faint dots are proposed, shelved, cancelled or retired, and size follows capacity in mtpa. |
| Development status | Colour is GEM's status for each unit: operating, construction, proposed, shelved, cancelled, retired, mothballed or idled. |
| Capacity (million tonnes per year) | Darker, larger pink-to-plum dots are bigger units on GEM's normalized CapacityinMtpa scale; grey dots have no capacity reported. |
| Floating, offshore fixed or onshore | Derived from GEM's Offshore and Floating flags: cyan floating units (FSRU or FLNG), violet fixed offshore units, magenta units GEM does not flag as offshore. |
| Start year (actual or planned) | Dark-to-light colour runs from units that started before 1990 to those planned for 2027 or later, using the actual start year where GEM has one and the latest planned year otherwise. |
| Final investment decision (FID) | Magenta units have reached final investment decision and cyan units are planning to; grey dots are units where GEM records no FID information. |
| Shelved or cancelled: confirmed or inferred | Violet units were confirmed shelved or cancelled by an announcement or source, and orange-pink units were inferred from 2+ years (shelved) or 4+ years (cancelled) of inactivity; grey dots are everything else. |
| Operating and planned terminals with names | Operating, construction and proposed terminals coloured by status and labelled with the terminal name from zoom 5; shelved, cancelled and retired units are left out. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Gas Infrastructure Tracker (LNG terminals) and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **October 2026** (source file `GEM-GGIT-LNG-Terminals-2026-10.zip`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Gas Infrastructure Tracker, October 2026 release.*

Changes from the source: converted from Excel to GeoParquet 1.1; point
geometry built from GEM's own latitude and longitude; columns renamed to
snake_case (each column's description names its source header); text such as
`--` or `unknown` in numeric columns is kept in a companion text column where
noted. GEM does not endorse this mirror.
