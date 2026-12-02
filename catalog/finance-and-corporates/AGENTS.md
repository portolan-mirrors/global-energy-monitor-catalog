# AGENTS.md — Finance and corporates trackers

Guidance for AI agents and automated clients working with GEM's finance and corporates
trackers. This page lists what the theme holds. The column-level detail, the
join keys and the tested queries are in each collection's own `AGENTS.md`, and
the rules that hold across the whole catalog are in the
[catalog agent guide](../AGENTS.md). Read both before you query.

Self: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/catalog.json`

## What this subcatalog holds

| id | Collection | Rows | GeoParquet |
|---|---|---|---|
| `finance-and-corporates/energy-ownership` | Global Energy Ownership Tracker: mapped assets and full ownership tables (November 2026) | 50,655 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/energy-ownership.parquet` |
| `finance-and-corporates/coal-finance` | Coal project finance (financier rows): Global Coal Project Finance Tracker, August 2026 | 6,745 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/coal-finance.parquet` |
| `finance-and-corporates/gas-finance` | Gas Finance Tracker: mapped finance rows (July 2026) | 806 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/gas-finance.parquet` |

Every collection id here is its path from the catalog root, as the Portolan
spec requires for a nested collection. So the id is `finance-and-corporates/energy-ownership`,
not `energy-ownership`.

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

GEM's theme page: [Finance and corporates](https://globalenergymonitor.org/finance-and-corporates). GEM produces every
tracker here and is the authoritative source. All data is CC BY 4.0.
