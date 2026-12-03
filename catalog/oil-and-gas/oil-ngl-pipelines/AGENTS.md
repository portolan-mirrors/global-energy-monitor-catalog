# Agent guide: oil and NGL pipelines

This mirror holds the **June 2026** release of the pipeline data. GEM updates this tracker periodically; check the [tracker page](https://globalenergymonitor.org/projects/global-oil-infrastructure-tracker/) for a newer release. The repository's weekly release check opens an issue when one appears.

## What a row is

One row is one **pipeline project or segment** tracked by GEM, 1,926 rows and 1,926 distinct `project_id` values (so `project_id` is a unique key here). GEM says `project_id` is "a unique ID for each project"; phases, segments and expansions of one pipeline system get their own `project_id` but share `pipeline_name`. Group on `pipeline_name` to roll a system up, but expect near-duplicate names.

Join keys:

- `project_id` joins to the `ProjectID` column of the `Oil_NGL_Pipeline_Ownership` sheet of GEM's Global Energy Ownership Tracker (1,621 of these projects appear in the `Global-Energy-Ownership-Tracker-November-2026-V1` ownership workbook staged at build time; the Ownership Tracker is a different release from this file, so some projects will not match).
- `owner_entity_ids` holds GEM Entity IDs (`E100...`, separated by `;`) for the direct owners, in the same order as the names in `owner`. They join to `Entity ID` in the Ownership Tracker's `All_Entities` sheet, published in this catalog as [energy ownership](../../finance-and-corporates/energy-ownership/README.md). A few rows hold text such as `unknown` or a ministry name instead of an ID; filter with `LIKE 'E%'`.
- `wiki` links the project's GEM.wiki page. GEM does not publish IDs that link oil and NGL pipelines to its other trackers (power, gas pipelines, LNG, coal), so there is no row-level join to this catalog's [oil and gas extraction](../oil-gas-extraction/README.md), [gas pipelines](../gas-pipelines/README.md), [LNG terminals](../lng-terminals/README.md) or [LNG carriers](../lng-carriers/README.md) collections.

## Geometry and CRS

- CRS is OGC:CRS84 (longitude, latitude, WGS 84). The GeoParquet column is `geometry`, WKB, normalised to **MultiLineString** (MULTILINESTRING 1,555). The GeoPackage already stored every route as a MultiLineString; this mirror still runs the same validity repair as the sibling gas-pipelines collection in case a future release needs it.
- **371 of 1,926 rows have NULL `geometry` and NULL `bbox`.** In the source these were empty geometries. GEM tracks them without a route: `route_accuracy` is `no route` for 370 rows in all (route type for the null-geometry rows: `Not mapped (but could be — route or endpoints are known)` 340, `Capacity expansion only` 20, `Unavailable (cannot find route)` 9, `Mapped route (at any accuracy)` 2). Status of the null-geometry rows: operating 278, proposed 32, construction 26, cancelled 18, retired 12, shelved 2, idle 2, mothballed 1. They are kept so counts and attribute totals match GEM's workbook; the tiles carry only the 1,555 rows that have a route. GeoParquet 1.1, gpio and tylertoo all accept null geometry rows (tylertoo skips them with a warning).
- 0 source geometries were invalid; 0 carried a Z coordinate. Rows dropped for missing or invalid coordinates: **0** (none; the 371 null-geometry rows are kept).
- 1 null-geometry row(s) carry a `route_accuracy` other than `no route` (GEM's source data is inconsistent on this one row; kept as GEM wrote it).
- Routes are not surveyed centrelines. GEM traces maps in QGIS where it can find them and otherwise draws a straight line or a curve with a few midpoints. Read `route_accuracy`: `low` 587; `high` 436; `no route` 370; `medium` 357; `very high (within meters)` 176. Definitions from GEM: `low` is a basic point A to point B connection, `medium` is not straight but not traced, `high` was traced in GIS or taken from a reliable shapefile, `very high (within meters)` is the best class, `no route` means there is no route (unavailable, or a capacity or directionality expansion).

## Quirks

- **Status vocabulary** (lower case): operating 1,533; proposed 112; cancelled 100; construction 78; retired 53; idle 20; shelved 18; mothballed 12. GEM's definitions: Proposed (announced), Construction (site work begun), Shelved (two years without development), Cancelled (four years without development, or formally announced), Operating, Idle (once operating, unused, not formally mothballed), Mothballed (formally offline, not decommissioned), Retired (decommissioned).
- **Fuel**: Oil 1,634; NGL 292. GEM's dictionary also allows Gas and other fuel types, but this release only has Oil and NGL rows.
- **Mixed capacity units.** `capacity` is in the unit named by `capacity_units` (`bpd` 746, `mtpa` 578, `(blank)` 563, `m3/day` 18, `m3/month` 6, `Tn/d` 4, `thousand m3/year` 4, `Mb/d` 3). Compare `capacity_boed`, GEM's conversion to barrels of oil equivalent per day; it is NULL for 563 rows (GEM wrote `--`). The largest value is Rotterdam Rhine Pipeline (P0809) at 5,020,548 BOE/d; check its reported `capacity` and `capacity_units` against GEM's wiki page before using it (the median is 160,000 BOE/d and the 90th percentile 722,367).
- **Text in numeric columns.** GEM's `--` becomes NULL in `capacity_boed`, `length_*_km` and `cost_usd`/`cost_euro`. `capacity` and `cost` hold GEM's thousands-separator commas, stripped before casting; no row in this release needed a text companion column.
- **Diameter** is text (several values separated by a comma). `diameter_units` is `in` or `mm`, or blank. `diameter_max_mm` is a **derived** number, available for 1,342 rows; 0 rows have a diameter but no usable unit.
- **Start year**: `start_year1` is populated for 1,147 rows, from 1928 to 2033. Planned years in the future are targets, not facts.
- **Cross-border** (`crosses_border`) is derived from the comma in `countries_or_areas`; spellings are not normalised. 139 rows are flagged.
- **Comparison with the workbook.** The GeoPackage and the Data sheet of the workbook hold the same 1,926 `ProjectID`s and the same columns. Values match after ignoring blanks, line endings and number formatting, except: `countries_or_areas` differs in 1 row(s); `wiki` differs in 1 row(s); `pipeline_name` differs in 1 row(s); `owner` differs in 1 row(s); `parent` differs in 1 row(s); `owner_entity_ids` differs in 1 row(s); `start_location` differs in 1 row(s); `end_location` differs in 2 row(s); `route_accuracy` differs in 1 row(s); `last_updated` differs in 1 row(s). This mirror keeps the GeoPackage text.
- **Dates**: `last_updated` ranges from 2021-08-17 to 2026-06-18; it is the researcher's check date, not a build date.
- **Browser limitation.** Lines are drawn with `line` layers, and the Portolan data browser derives a legend only from `circle` or `fill` layers. No style here shows an automatic legend. The colour key for each style is in its description (see the README "Map styles" table and the style `description` in `collection.json`).
- Tiles carry only: `project_id`, `pipeline_name`, `segment_name`, `fuel`, `status`, `countries_or_areas`, `start_year1`, `capacity_boed`, `diameter`, `diameter_max_mm`, `length_merged_km`, `route_accuracy`, `owner`, `owner_entity_ids`, `crosses_border`, `wiki`. For anything else query the GeoParquet.

## Recipes

All run as written in DuckDB. They read the public URL of the data.

### Pipeline length by status and fuel

Kilometres and number of rows per status and fuel, using GEM's merged length (known length where published, otherwise the length measured on the route).

```sql
SELECT status, fuel,
       count(*)                         AS rows,
       round(sum(length_merged_km))     AS km
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-ngl-pipelines/oil-ngl-pipelines.parquet')
GROUP BY status, fuel
ORDER BY km DESC NULLS LAST
LIMIT 15;
```

### Pipelines in a bounding box (uses the bbox covering column)

Everything whose route touches a box around the Persian Gulf and the Middle East. The comparison on `bbox` lets the reader skip row groups; the exact test follows.

```sql
INSTALL spatial; LOAD spatial;
SELECT project_id, pipeline_name, fuel, status, countries_or_areas, capacity_boed
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-ngl-pipelines/oil-ngl-pipelines.parquet')
WHERE bbox.xmin <= 60 AND bbox.xmax >= 30
  AND bbox.ymin <= 40 AND bbox.ymax >= 15
  AND ST_Intersects(geometry, ST_MakeEnvelope(30, 15, 60, 40))
ORDER BY capacity_boed DESC NULLS LAST
LIMIT 15;
```

### Capacity in development, by country

Planned and under-construction capacity in BOE/d, summed over the countries a project starts in. Projects with no BOE/d value are counted but add nothing to the sum.

```sql
SELECT start_country_or_area,
       count(*)                          AS projects,
       count(capacity_boed)              AS with_capacity,
       round(sum(capacity_boed))         AS boed
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-ngl-pipelines/oil-ngl-pipelines.parquet')
WHERE status IN ('proposed', 'construction')
GROUP BY 1
ORDER BY boed DESC NULLS LAST
LIMIT 15;
```

### Join to GEM's owner entities

Split `owner_entity_ids` (semicolon separated GEM Entity IDs, ordered like `owner`) into one row per owner entity, then rank the entities by operating pipeline length. GEM Entity IDs join to the Global Energy Ownership Tracker's `All_Entities` sheet (`Entity ID`); `ProjectID` joins to its `Oil_NGL_Pipeline_Ownership` sheet.

```sql
WITH owners AS (
  SELECT project_id, length_merged_km, status,
         trim(unnest(string_split(owner_entity_ids, ';'))) AS entity_id
  FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-ngl-pipelines/oil-ngl-pipelines.parquet')
  WHERE owner_entity_ids IS NOT NULL
)
SELECT entity_id, count(*) AS projects, round(sum(length_merged_km)) AS km
FROM owners
WHERE status = 'operating' AND entity_id LIKE 'E%'
GROUP BY 1
ORDER BY km DESC NULLS LAST
LIMIT 10;
```

### How trustworthy are the routes in development?

Rows per route accuracy for proposed and under-construction projects, with and without a drawn route. Low accuracy means a point-to-point line, not the real alignment.

```sql
SELECT route_accuracy,
       count(*)                                   AS rows,
       count(*) FILTER (WHERE geometry IS NULL)   AS without_route
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-ngl-pipelines/oil-ngl-pipelines.parquet')
WHERE status IN ('proposed', 'construction')
GROUP BY 1
ORDER BY rows DESC;
```

### Cross-border pipelines (derived flag)

Operating pipelines that list more than one country or area, largest capacity first.

```sql
SELECT project_id, pipeline_name, fuel, countries_or_areas, capacity_boed, diameter, diameter_units
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-ngl-pipelines/oil-ngl-pipelines.parquet')
WHERE crosses_border AND status = 'operating'
ORDER BY capacity_boed DESC NULLS LAST
LIMIT 10;
```

### Rows with no route

Projects GEM tracks without a route. They carry NULL geometry and bbox, so spatial queries skip them; list them with a plain filter.

```sql
SELECT route_type, status, count(*) AS rows
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-ngl-pipelines/oil-ngl-pipelines.parquet')
WHERE geometry IS NULL
GROUP BY ALL
ORDER BY rows DESC;
```

### Measured length against GEM's length

Geodesic length of the drawn route against `length_known_km`. Flip coordinates because DuckDB spheroid functions expect latitude first.

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT project_id, pipeline_name, route_accuracy,
       round(ST_Length_Spheroid(ST_FlipCoordinates(geometry)) / 1000, 1) AS km_measured,
       length_known_km
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-ngl-pipelines/oil-ngl-pipelines.parquet')
WHERE geometry IS NOT NULL AND status = 'operating'
ORDER BY km_measured DESC
LIMIT 10;
```

## How this was built

`python tools/collections/build_oil-ngl-pipelines.py` regenerates everything from `sources/GEM-GOIT-Oil-NGL-Pipelines-2026-06-corrected.zip` and the workbook's data dictionary. Steps: read the GeoPackage member `GEM-GOIT-Oil-NGL-Pipelines-2026-07-21.gpkg` straight out of the zip with DuckDB spatial through `/vsizip/` (never extracted to disk); cast numeric columns with `try_cast` after stripping commas (blank and `--` become NULL, odd text would go to `*_text`, none needed this release); `ST_MakeValid`, keep lines, `ST_Multi`; write with zstd; `gpio sort hilbert --add-bbox`; then tiles with

```
tylertoo tiles oil-ngl-pipelines.parquet oil-ngl-pipelines.pmtiles --layer-name oil-ngl-pipelines --max-zoom 9 --no-coalesce-lines --sort-key capacity_boed --sort-direction desc --name 'Global Oil Infrastructure Tracker, June 2026' --description 'Oil and NGL pipeline routes with status, fuel, capacity, diameter and route accuracy.' --attribution '© Global Energy Monitor, CC BY 4.0' --keep-overview <tmp>/overview.parquet --spill-dir <spill-dir> --memory-limit 700MB -f -q --include-property project_id --include-property pipeline_name --include-property segment_name --include-property fuel --include-property status --include-property countries_or_areas --include-property start_year1 --include-property capacity_boed --include-property diameter --include-property diameter_max_mm --include-property length_merged_km --include-property route_accuracy --include-property owner --include-property owner_entity_ids --include-property crosses_border --include-property wiki
```

Result: zoom 0 to 9, 7.6 MB. Tile sizes at z0 to z3 (largest tile, gzip): z0 67 KB, z1 49 KB, z2 44 KB, z3 23 KB. `--no-coalesce-lines` keeps each pipeline's own attributes (merged lines would keep only one feature's); `--sort-key capacity_boed` lets the bigger pipeline win each thinning cell at low zoom. At z0 to z3 tylertoo thins to 907 to 1,619 line features; distinct pipelines present per zoom (of 1,555 routes): z0 907, z1 1,153, z2 1,264, z3 1,328, z4 1,360, z5 1,376, z6 1,387, z7 1,392, z8 1,393, z9 1,555.

## Citation and license

Global Energy Monitor, Global Oil Infrastructure Tracker, June 2026 release. Licensed CC BY 4.0. Attribute Global Energy Monitor. This is a mirror; the authoritative source is the [tracker page](https://globalenergymonitor.org/projects/global-oil-infrastructure-tracker/).
