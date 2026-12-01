# AGENTS.md — Global Energy Monitor trackers

Guidance for AI agents and automated clients. Every claim here is quoted from
GEM's workbooks and tracker pages or measured from the published data. Each
collection's own [AGENTS.md] has the column-level detail, join keys and tested
queries; read it before querying that collection.

Root: `https://data.source.coop/portolan-mirrors/global-energy-monitor/catalog.json`

## What this catalog holds

| id | Collection | GeoParquet | Guide |
|---|---|---|---|
| `power-plants` | Global Integrated Power Tracker, September 2026: power plant units and phases worldwide | `https://data.source.coop/portolan-mirrors/global-energy-monitor/power-plants/power-plants.parquet` | [power-plants/AGENTS.md](power-plants/AGENTS.md) |
| `coal-mines` | Global Coal Mine Tracker: coal mines and mine boundaries (August 2026) | `https://data.source.coop/portolan-mirrors/global-energy-monitor/coal-mines/coal-mines.parquet` | [coal-mines/AGENTS.md](coal-mines/AGENTS.md) |
| `gas-pipelines` | Global Gas Infrastructure Tracker: gas pipelines (November 2025) | `https://data.source.coop/portolan-mirrors/global-energy-monitor/gas-pipelines/gas-pipelines.parquet` | [gas-pipelines/AGENTS.md](gas-pipelines/AGENTS.md) |
| `lng-terminals` | LNG terminals (units): Global Gas Infrastructure Tracker, October 2026 | `https://data.source.coop/portolan-mirrors/global-energy-monitor/lng-terminals/lng-terminals.parquet` | [lng-terminals/AGENTS.md](lng-terminals/AGENTS.md) |

Each collection is one GEM tracker release, converted from GEM's Excel or
GeoPackage download. Row counts are in each collection's `table:row_count`;
the mirrored release is in its `gem:release` field and README.

## How to read it

GeoParquet 1.1, CRS84 (longitude/latitude, EPSG:4326 axis order), WKB
`geometry` plus a `bbox` covering struct, Hilbert-sorted and zstd-compressed.
DuckDB reads it in place over HTTP range requests:

<!-- no-test -->
```sql
INSTALL spatial; LOAD spatial;
SELECT * FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor/power-plants/power-plants.parquet')
WHERE bbox.xmin > 5 AND bbox.xmax < 15 AND bbox.ymin > 45 AND bbox.ymax < 55
LIMIT 10;
```

The PMTiles files are for maps and carry only a subset of columns; query the
GeoParquet for analysis.

## Join keys across trackers

GEM IDs are stable across its trackers and releases:

- `gem_unit_phase_id` and `gem_location_id` in power plants, `gem_mine_id` in
  coal mines, `project_id` in gas pipelines, and `projectid`/`unitid` in LNG
  terminals. Each collection's guide names its keys exactly.
- `E…` GEM Entity IDs in owner and parent columns join to the
  [Global Energy Ownership Tracker](https://globalenergymonitor.org/projects/global-energy-ownership-tracker/)
  (not yet mirrored here). Several owners share one cell, separated by `;`
  with percentage shares in brackets; split before joining.

## Quirks that produce silently wrong answers

- Rows are units or phases, not plants, in power plants and LNG terminals:
  group by the location or project ID before counting facilities.
- GEM status vocabularies differ by tracker (for example
  `shelved - inferred 2 y` in power plants, capitalised `Operating` in coal
  mines). Never compare status strings across collections without mapping.
- `approximate` locations can be kilometres off; filter on the accuracy
  column for site-level work.
- Capacity units differ by tracker (MW, Mtpa, bcm/y); LNG and pipeline raw
  capacity columns mix units, so use GEM's normalised columns.
- Licensing: all data is CC BY 4.0, but GEM notes that solar rows with a
  TransitionZero ID derive partly from a CC BY-NC 4.0 source and rows with a
  wiki-solar ID from a proprietary dataset. Power plants flags both with
  `transitionzero_sourced` and `wikisolar_sourced`; exclude them for
  commercial redistribution if that matters to you.

## Freshness

GEM releases each tracker once or twice a year. A weekly job compares every
mirrored release with the tracker page and opens an issue in
[the repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) when GEM publishes a newer one.
