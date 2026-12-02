# LNG terminals (units): Global Gas Infrastructure Tracker, October 2026

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Where is LNG being imported, exported, built or abandoned? This collection holds every LNG terminal unit in Global
Energy Monitor's October 2026 release of the Global Gas Infrastructure Tracker: 1,273 units at 841
terminals in 114 countries and areas. 779 units are import
(regasification) terminals and 494 are export (liquefaction) terminals. Countries with the
most units are United States (180), China (158) and Japan (59).

GEM's [Global Gas Infrastructure Tracker](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) gathers asset-level data on gas transmission pipeline projects and
LNG import and export terminals, and GEM also publishes a separate LNG carrier fleet sheet under the same tracker.
This catalog splits that one tracker into three collections, because each has its own geometry and row unit: a
terminal unit here is a point, a pipeline in [gas pipelines](../gas-pipelines/README.md) is a line, and a vessel in
[LNG carriers](../lng-carriers/README.md) is a point at its build shipyard. GEM tracks both import and export
terminals worldwide and states no minimum capacity cutoff for inclusion in this sheet.

**A row is one unit of a terminal**: a train, a phase, an expansion or a revival, not a whole terminal. Units of the
same terminal share `projectid`; `unitid` is unique per row. Status is by unit, so one terminal can have operating and
cancelled rows. Status counts: operating 401, cancelled 340, proposed 262, construction 110, shelved 97, retired 30, idled 18, mothballed 15.

Caveats worth knowing before you map or sum anything:

- **Capacity is in mixed units** in `capacity`/`capacityunits` (153 rows are not in mtpa). Use `capacityinmtpa`,
  GEM's normalized value (median 3.7, max 54.5 mtpa; null for 155 units with no capacity reported).
- **Locations are partly approximate**: GEM marks 572 of 1,273 rows as not exact
  (`accuracy` values: `approximate`, `exact`), and units of the same terminal often share one point.
- **Cancelled and shelved units are included** (340 cancelled, 97 shelved); filter on `status` before totalling capacity.
- The `offshore`, `floating` and `ccs` flags hold 1 where GEM flags a unit and are null otherwise.

**Alternative-fuel columns are new subject matter in this release.** GEM added six flag columns for projects moving
toward hydrogen, ammonia or synthetic LNG: `lh2` (19 rows), `nh3` (14 rows), `syntheticlng`
(10 rows), `retrofitproposed` (4 rows), `altfuelprelimagreement`
(2 rows) and `altfuelcallmarketinterest` (1 row); in
total 26 of 1,273 rows carry at least one of these flags. Each holds 1 where GEM flags the
unit and is null otherwise, the same convention as `offshore` and `floating`.

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

Gas delivered through these terminals is produced upstream in fields tracked by
[oil and gas extraction](../oil-gas-extraction/README.md) and, downstream, some of it is burned in plants tracked by
[oil and gas power plants](../oil-gas-plants/README.md). Terminal financing is covered in more depth, project by
project, by [gas finance](../../finance-and-corporates/gas-finance/README.md), and terminal ownership and parent
companies by [energy ownership](../../finance-and-corporates/energy-ownership/README.md).

## More from GEM

- [Global Gas Infrastructure Tracker (LNG terminals)](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) — the tracker this collection mirrors, with GEM's methodology, interactive tracker
  map and LNG terminals dashboard.
- [Oil and gas theme](https://globalenergymonitor.org/oil-and-gas) — GEM's overview of oil and gas extraction, plants,
  pipelines and LNG terminals.
- [GEM.Wiki](https://www.gem.wiki/) — background and sourcing for individual terminals; each unit's `wiki` column
  links to its own page.
- Related GEM trackers in the same Global Gas Infrastructure Tracker release: gas pipelines, mirrored here as
  [gas pipelines](../gas-pipelines/README.md), and the LNG carrier fleet, mirrored here as
  [LNG carriers](../lng-carriers/README.md).

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`lng-terminals.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/lng-terminals.parquet) | 0.2 MB |
| PMTiles | [`lng-terminals.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/lng-terminals.pmtiles) | 0.8 MB |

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

Mirrored release: **October 2026** (source file `GEM-GGIT-LNG-Terminals-2026-10 v2.zip`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Gas Infrastructure Tracker, October 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
