# Gas Finance Tracker: mapped finance rows (July 2026)

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Who is financing gas power plants and LNG terminals, and where? GEM's [Gas Finance Tracker](https://globalenergymonitor.org/projects/global-gas-finance-tracker/)
covers a defined list of countries and regions, not the whole world: Australia, Canada, Latin America, the
Caribbean, and parts of South, East and Southeast Asia. A project outside that list is out of scope for
this tracker, not evidence that it has no financing. This collection comes from Global Energy
Monitor's July 2026 release of the [Gas Finance Tracker](https://globalenergymonitor.org/projects/global-gas-finance-tracker/). Each row is one
financier on one transaction for one gas power plant unit or one LNG terminal train: 775
Gas_Power_Plants rows and 320 LNG_Terminals rows, 1,095 in total, across
34 countries and areas and 288 named financiers.

**Neither sheet has coordinates.** This collection is published as two files:

- `gas-finance-complete.parquet`: the complete table, every row from both sheets, no geometry. Use this for any count
  or total.
- `gas-finance.parquet`: a GeoParquet map layer built by joining each row to a point already published in this
  catalog, borrowing that point's geometry. Only joined rows are in this file.

**The join rate is very different for the two sheets, and this matters:**

- Gas power plant rows join on `gem_unit_id` to
  [power-plants](../../energy-transition/power-plants/README.md)'s `gem_unit_phase_id`:
  729 of 775 rows join (94.1%). 46 rows
  do not join and are map-invisible.
- LNG terminal rows join on `gem_combo_id` to
  [lng-terminals](../../oil-and-gas/lng-terminals/README.md)'s `unitid` (76 rows), with a
  fallback to `gem_terminal_id` against `lng-terminals.projectid` (1 more row), for
  only 77 of 320 rows (24.1%). **243 LNG
  terminal finance rows, most of this sheet, do not join and never reach the map.** This is an ID-vintage
  mismatch between this July 2026 finance tracker and the October 2026 LNG terminals release it is joined
  against here, not a processing error.

**A map-based count of LNG finance deals will undercount, badly.** Always query `gas-finance-complete.parquet` for a
count or a total. Use `gas-finance.parquet` only for where a deal can be shown on a map. See
[AGENTS.md](AGENTS.md) for a tested recipe that gives the true total without the join.

**One combined layer, not two.** Both sheets record the same finance schema (financier, finance type,
finance status, FID status, owner, parent, cost) at the financier/transaction grain. GEM's own
`Introduction_Terminology` sheet defines most columns once, for both. They are stacked into one layer
with an `asset_type` column rather than published as two separate layers, so one map, one set of styles,
and one query answer both asset types.

**Category hygiene.** `status`, `finance_type`, `finance_status`, `type_of_financier`, `fid_status` and
`public_private` carry both case duplicates (for example `Proposed` and `proposed`) and trailing-whitespace
duplicates (for example `"Financing "` and `"Financing"`) in this release. GEM's exact values are kept
unchanged in these columns. Four derived columns, used only for map styling,
strip case and whitespace: `status_norm`, `finance_status_norm`, `fid_status_norm`, and
`finance_type_group` (which also buckets rare finance types into `other`). See AGENTS.md for exact counts.

Tiles carry only the attributes the map styles and popups need. The two Parquet files have every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

See also [coal-finance](../coal-finance/README.md) for the equivalent financing data for coal power, and
[energy-ownership](../energy-ownership/README.md) for who ultimately owns these plants and terminals.

## More from GEM

- [Gas Finance Tracker](https://globalenergymonitor.org/projects/global-gas-finance-tracker/), GEM's project page for this tracker
- [Finance and Corporates](https://globalenergymonitor.org/finance-and-corporates), GEM's theme page for
  this and the other finance and ownership trackers
- [GEM.Wiki](https://www.gem.wiki/), GEM's per-asset and per-entity wiki pages
- Related GEM trackers: [Global Oil and Gas Plant Tracker](https://globalenergymonitor.org/projects/global-oil-gas-plant-tracker),
  [Global Oil and Gas Extraction Tracker](https://globalenergymonitor.org/projects/global-oil-gas-extraction-tracker),
  [Global Oil Infrastructure Tracker](https://globalenergymonitor.org/projects/global-oil-infrastructure-tracker),
  [Global Gas Infrastructure Tracker](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker)

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`gas-finance.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/gas-finance.parquet) | 0.1 MB |
| PMTiles | [`gas-finance.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/gas-finance.pmtiles) | 0.5 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Gas power plant or LNG terminal (default) | Dark teal marks gas power plant finance rows that joined to power-plants. Pale teal marks LNG terminal finance rows that joined to lng-terminals. |
| Project or terminal status | GEM's development status for the underlying gas power plant or LNG terminal, case and whitespace normalised for this legend only (see status_norm in AGENTS.md). |
| Finance type | What kind of financing this row records (loan, equity, bond and so on), grouped from GEM's free-text Finance Type column. Rare types are grouped into 'other'. See AGENTS.md. |
| Finance status | Whether financing for this row is closed, in progress, reached FID, or not available. |
| Final investment decision (FID) status | Whether the project has reached final investment decision, is pre-FID, or is not available. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Gas Finance Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-gas-finance-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **July 2026** (source file `Gas-Finance-Tracker-Data-July-2026.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Gas Finance Tracker, July 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
