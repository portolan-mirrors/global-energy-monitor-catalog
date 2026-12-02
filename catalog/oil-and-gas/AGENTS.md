# AGENTS.md — Oil and gas trackers

Guidance for AI agents and automated clients working with GEM's oil and gas
trackers. This page lists what the theme holds. The column-level detail, the
join keys and the tested queries are in each collection's own `AGENTS.md`, and
the rules that hold across the whole catalog are in the
[catalog agent guide](../AGENTS.md). Read both before you query.

Self: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/catalog.json`

## What this subcatalog holds

| id | Collection | Rows | GeoParquet |
|---|---|---|---|
| `oil-and-gas/gas-pipelines` | Global Gas Infrastructure Tracker: gas pipelines (October 2026) | 4,608 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/gas-pipelines/gas-pipelines.parquet` |
| `oil-and-gas/lng-terminals` | LNG terminals (units): Global Gas Infrastructure Tracker, October 2026 | 1,273 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/lng-terminals.parquet` |
| `oil-and-gas/oil-gas-plants` | Oil and gas power plants (units): Global Oil and Gas Plant Tracker, August 2026 | 14,099 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/oil-gas-plants.parquet` |
| `oil-and-gas/oil-gas-extraction` | Global Oil and Gas Extraction Tracker: fields and field outlines (March 2026) | 7,673 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/oil-gas-extraction.parquet` |
| `oil-and-gas/oil-ngl-pipelines` | Global Oil Infrastructure Tracker: oil and NGL pipelines (June 2026) | 1,926 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-ngl-pipelines/oil-ngl-pipelines.parquet` |
| `oil-and-gas/lng-carriers` | LNG carriers, at their build shipyard: Global Gas Infrastructure Tracker, June 2026 | 1,202 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/lng-carriers.parquet` |

Every collection id here is its path from the catalog root, as the Portolan
spec requires for a nested collection. So the id is `oil-and-gas/gas-pipelines`,
not `gas-pipelines`.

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

GEM's theme page: [Oil and gas](https://globalenergymonitor.org/oil-and-gas). GEM produces every
tracker here and is the authoritative source. All data is CC BY 4.0.
