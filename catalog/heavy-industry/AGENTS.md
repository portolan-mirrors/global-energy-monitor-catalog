# AGENTS.md — Heavy industry trackers

Guidance for AI agents and automated clients working with GEM's heavy industry
trackers. This page lists what the theme holds. The column-level detail, the
join keys and the tested queries are in each collection's own `AGENTS.md`, and
the rules that hold across the whole catalog are in the
[catalog agent guide](../AGENTS.md). Read both before you query.

Self: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/catalog.json`

## What this subcatalog holds

| id | Collection | Rows | GeoParquet |
|---|---|---|---|
| `heavy-industry/iron-steel-plants` | Iron and steel plants: Global Iron and Steel Tracker, September 2026 | 1,293 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/iron-steel-plants.parquet` |
| `heavy-industry/iron-ore-mines` | Iron ore mines: Global Iron Ore Mines Tracker, September 2026 | 980 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/iron-ore-mines.parquet` |
| `heavy-industry/cement-plants` | Cement and concrete plants: Global Cement and Concrete Tracker, July 2026 | 3,884 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/cement-plants.parquet` |
| `heavy-industry/chemical-plants` | Chemical plants: Global Chemicals Tracker, November 2026 | 1,320 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/chemical-plants.parquet` |

Every collection id here is its path from the catalog root, as the Portolan
spec requires for a nested collection. So the id is `heavy-industry/iron-steel-plants`,
not `iron-steel-plants`.

## Before you query

- Read the collection's `AGENTS.md`. It names the join keys, the status
  vocabulary, the unit of each row and the quirks that give wrong answers.
- Rows are not always facilities. Several trackers hold one row per unit,
  phase or segment. Group by the facility ID before you count facilities.
- Status vocabularies differ between trackers. Never compare status strings
  across collections without mapping them first.
- Query the GeoParquet for analysis. The PMTiles files carry a subset of
  columns for map rendering only.

## Source

GEM's theme page: [Heavy industry](https://globalenergymonitor.org/heavy-industry). GEM produces every
tracker here and is the authoritative source. All data is CC BY 4.0.
