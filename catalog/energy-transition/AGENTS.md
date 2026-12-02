# AGENTS.md — Energy transition trackers

Guidance for AI agents and automated clients working with GEM's energy transition
trackers. This page lists what the theme holds. The column-level detail, the
join keys and the tested queries are in each collection's own `AGENTS.md`, and
the rules that hold across the whole catalog are in the
[catalog agent guide](../AGENTS.md). Read both before you query.

Self: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/catalog.json`

## What this subcatalog holds

| id | Collection | Rows | GeoParquet |
|---|---|---|---|
| `energy-transition/power-plants` | Global Integrated Power Tracker, September 2026: power plant units and phases worldwide | 183,404 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.parquet` |

Every collection id here is its path from the catalog root, as the Portolan
spec requires for a nested collection. So the id is `energy-transition/power-plants`,
not `power-plants`.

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

GEM's theme page: [Energy transition](https://globalenergymonitor.org/energy-transition). GEM produces every
tracker here and is the authoritative source. All data is CC BY 4.0.
