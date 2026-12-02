# AGENTS.md — Global Energy Monitor trackers

Guidance for AI agents and automated clients. Every claim here is quoted from
GEM's workbooks and tracker pages or measured from the published data. Each
collection's own `AGENTS.md` has the column-level detail, join keys and tested
queries; read it before querying that collection.

Root: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/catalog.json`

## Shape of the catalog

The root holds six thematic subcatalogs, the same six themes GEM uses on its
own website, and every collection sits under its theme:

- `coal/catalog.json` — Coal trackers, 3 collections ([agent guide](coal/AGENTS.md))
- `oil-and-gas/catalog.json` — Oil and gas trackers, 6 collections ([agent guide](oil-and-gas/AGENTS.md))
- `renewables-and-other-power/catalog.json` — Renewables and other power trackers, 6 collections ([agent guide](renewables-and-other-power/AGENTS.md))
- `heavy-industry/catalog.json` — Heavy industry trackers, 4 collections ([agent guide](heavy-industry/AGENTS.md))
- `energy-transition/catalog.json` — Energy transition trackers, 1 collection ([agent guide](energy-transition/AGENTS.md))
- `finance-and-corporates/catalog.json` — Finance and corporates trackers, 3 collections ([agent guide](finance-and-corporates/AGENTS.md))

A collection's id is its path from the catalog root, which is what the Portolan
spec requires for a nested collection. The coal mines collection has the id
`coal/coal-mines` and its files live under
`https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/`.

## What this catalog holds

| id | Collection | Rows | GeoParquet |
|---|---|---|---|
| `coal/coal-mines` | Global Coal Mine Tracker: coal mines and mine boundaries (August 2026) | 7,138 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mines.parquet` |
| `coal/coal-terminals` | Coal terminals: Global Coal Terminals Tracker, December 2024 | 521 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/coal-terminals.parquet` |
| `coal/methane-emitters` | Global Methane Emitters Tracker: mines, terminals, extraction areas, reserves and pipelines (December 2025) | 16,453 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/methane-emitters/methane-emitters.parquet` |
| `oil-and-gas/gas-pipelines` | Global Gas Infrastructure Tracker: gas pipelines (October 2026) | 4,608 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/gas-pipelines/gas-pipelines.parquet` |
| `oil-and-gas/lng-terminals` | LNG terminals (units): Global Gas Infrastructure Tracker, October 2026 | 1,273 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-terminals/lng-terminals.parquet` |
| `oil-and-gas/oil-gas-plants` | Oil and gas power plants (units): Global Oil and Gas Plant Tracker, August 2026 | 14,099 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/oil-gas-plants.parquet` |
| `oil-and-gas/oil-gas-extraction` | Global Oil and Gas Extraction Tracker: fields and field outlines (March 2026) | 7,673 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-extraction/oil-gas-extraction.parquet` |
| `oil-and-gas/oil-ngl-pipelines` | Global Oil Infrastructure Tracker: oil and NGL pipelines (June 2026) | 1,926 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-ngl-pipelines/oil-ngl-pipelines.parquet` |
| `oil-and-gas/lng-carriers` | LNG carriers, at their build shipyard: Global Gas Infrastructure Tracker, June 2026 | 1,202 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/lng-carriers/lng-carriers.parquet` |
| `renewables-and-other-power/solar` | Utility-scale solar (phases): Global Solar Power Tracker, February 2026 | 103,940 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/solar.parquet` |
| `renewables-and-other-power/wind` | Wind power (phases): Global Wind Power Tracker, February 2026 | 33,248 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/wind/wind.parquet` |
| `renewables-and-other-power/hydropower` | Hydropower projects (units): Global Hydropower Tracker, March 2026 | 6,772 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/hydropower.parquet` |
| `renewables-and-other-power/nuclear` | Nuclear power units: Global Nuclear Power Tracker, August 2026 | 1,825 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/nuclear/nuclear.parquet` |
| `renewables-and-other-power/geothermal` | Geothermal power units: Global Geothermal Power Tracker, March 2026 | 835 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/geothermal/geothermal.parquet` |
| `renewables-and-other-power/bioenergy` | Bioenergy power units: Global Bioenergy Power Tracker, September 2026 | 4,815 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/bioenergy.parquet` |
| `heavy-industry/iron-steel-plants` | Iron and steel plants: Global Iron and Steel Tracker, September 2026 | 1,293 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-steel-plants/iron-steel-plants.parquet` |
| `heavy-industry/iron-ore-mines` | Iron ore mines: Global Iron Ore Mines Tracker, September 2026 | 980 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/iron-ore-mines.parquet` |
| `heavy-industry/cement-plants` | Cement and concrete plants: Global Cement and Concrete Tracker, July 2026 | 3,884 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/cement-plants.parquet` |
| `heavy-industry/chemical-plants` | Chemical plants: Global Chemicals Tracker, November 2026 | 1,320 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/chemical-plants.parquet` |
| `energy-transition/power-plants` | Global Integrated Power Tracker, September 2026: power plant units and phases worldwide | 183,404 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.parquet` |
| `finance-and-corporates/energy-ownership` | Global Energy Ownership Tracker: mapped assets and full ownership tables (November 2026) | 50,655 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/energy-ownership/energy-ownership.parquet` |
| `finance-and-corporates/coal-finance` | Coal project finance (financier rows): Global Coal Project Finance Tracker, August 2026 | 6,745 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/coal-finance.parquet` |
| `finance-and-corporates/gas-finance` | Gas Finance Tracker: mapped finance rows (July 2026) | 806 | `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/gas-finance.parquet` |

23 collections, 455,415 rows. Each collection is one GEM
tracker release, converted from GEM's Excel, GeoPackage or shapefile download.
The mirrored release is in each collection's `gem:release` field and README.

## How to read it

GeoParquet 1.1, CRS84 (longitude/latitude, EPSG:4326 axis order), WKB
`geometry` plus a `bbox` covering struct, Hilbert-sorted and zstd-compressed.
DuckDB reads it in place over HTTP range requests:

<!-- no-test -->
```sql
INSTALL spatial; LOAD spatial;
SELECT * FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.parquet')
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
  `finance-and-corporates/energy-ownership` collection, which mirrors GEM's
  [Global Energy Ownership Tracker](https://globalenergymonitor.org/projects/global-energy-ownership-tracker/)
  and is the ownership hub for every asset here. Several owners share one cell,
  separated by `;` with percentage shares in brackets; split before joining.
- The ownership collection repeats one coal mine's rollup across that mine's
  separate phase points. Count assets with `count(DISTINCT …)`, never
  `count(*)`. Its agent guide states the exact numbers.

## Quirks that produce silently wrong answers

- Rows are units or phases, not plants, in power plants and LNG terminals:
  group by the location or project ID before counting facilities.
- GEM status vocabularies differ by tracker (for example
  `shelved - inferred 2 y` in power plants, capitalised `Operating` in coal
  mines). Never compare status strings across collections without mapping.
- `approximate` locations can be kilometres off; filter on the accuracy
  column for site-level work.
- Capacity units differ by tracker (MW, Mtpa, bcm/y, tonnes per year); LNG and
  pipeline raw capacity columns mix units, so use GEM's normalised columns.
- Some rows carry no usable coordinate. A builder keeps every such row with a
  NULL `geometry`, so `table:row_count` equals GEM's own row count and the
  attributes stay queryable. The tiles carry only the rows with geometry. Each
  collection's README states all three numbers.
- Licensing: all data is CC BY 4.0, but GEM notes that solar rows with a
  TransitionZero ID derive partly from a CC BY-NC 4.0 source and rows with a
  wiki-solar ID from a proprietary dataset. Power plants and solar flag both
  with `transitionzero_sourced` and `wikisolar_sourced`; exclude them for
  commercial redistribution if that matters to you.
- The Global Methane Emitters Tracker's "Plumes" tab is CC BY-NC-SA 4.0 plus
  Carbon Mapper terms. It is not mirrored here and must not be.

## Freshness

GEM releases each tracker once or twice a year. A weekly job compares every
mirrored release with the tracker page and opens an issue in
[the repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) when GEM publishes a newer one.
