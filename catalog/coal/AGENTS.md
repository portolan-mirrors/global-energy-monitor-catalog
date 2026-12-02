# AGENTS.md — Coal trackers

Guidance for AI agents and automated clients working with GEM's coal
trackers. This page lists what the theme holds. The column-level detail, the
join keys and the tested queries are in each collection's own `AGENTS.md`, and
the rules that hold across the whole catalog are in the
[catalog agent guide](../AGENTS.md). Read both before you query.

Self: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/catalog.json`

## What this subcatalog holds

| id | Collection | Rows | GeoParquet |
|---|---|---|---|
| `coal/coal-mines` | Global Coal Mine Tracker: coal mines and mine boundaries (August 2026) | 7,138 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mines.parquet` |
| `coal/coal-terminals` | Coal terminals: Global Coal Terminals Tracker, December 2024 | 521 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/coal-terminals.parquet` |
| `coal/methane-emitters` | Global Methane Emitters Tracker: mines, terminals, extraction areas, reserves and pipelines (December 2025) | 16,453 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/methane-emitters.parquet` |

Every collection id here is its path from the catalog root, as the Portolan
spec requires for a nested collection. So the id is `coal/coal-mines`,
not `coal-mines`.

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

GEM's theme page: [Coal](https://globalenergymonitor.org/coal). GEM produces every
tracker here and is the authoritative source. All data is CC BY 4.0.
