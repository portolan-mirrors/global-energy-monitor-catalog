# Agent guide: gas pipelines

This mirror holds the **November 2025** release (`GEM-GGIT-Gas-Pipelines-2025-11.zip`). GEM's [tracker page](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/) said, when this was built, that pipelines were last released in October 2026, so this is **not the latest** pipeline release. Check the tracker page for the current file.

## What a row is

One row is one **pipeline project or segment** tracked by GEM, 4,246 rows and 4,246 distinct `project_id` values (so `project_id` is a unique key here). GEM says `project_id` is "a unique ID for each project"; phases, segments and expansions of one pipeline system get their own `project_id` but share `pipeline_name`. Group on `pipeline_name` to roll a system up, but expect near-duplicate names.

Join keys:

- `project_id` joins to the `ProjectID` column of the `Gas_Pipeline_Ownership` sheet of GEM's Global Energy Ownership Tracker (3,522 of these projects appear in the `Global-Energy-Ownership-Tracker-November-2026-V1` ownership workbook staged at build time; the Ownership Tracker is a different release from this file, so some projects will not match).
- `parent_entity_ids` holds GEM Entity IDs (`E100...`, separated by `;`) for the parent companies, in the same order as the names in `parent`. They join to `Entity ID` in the Ownership Tracker's `All_Entities` sheet. The text `unknown` appears instead of an ID in some rows; filter with `LIKE 'E%'`.
- `wiki` links the project's GEM.wiki page. GEM does not publish IDs that link pipelines to its other trackers (power, LNG, coal); the LNG terminals tracker has its own `ProjectID` series.

## Geometry and CRS

- CRS is OGC:CRS84 (longitude, latitude, WGS 84). The GeoParquet column is `geometry`, WKB, normalised to **MultiLineString** (MULTILINESTRING 3,534). The GeoPackage held LineString, MultiLineString and empty geometry collections; every line was wrapped as a MultiLineString without moving a vertex.
- **712 of 4,246 rows have NULL `geometry` and NULL `bbox`.** In the source these were empty GeometryCollections. GEM tracks them without a route: `route_accuracy` is `no route` for 733 rows in all (route type for the null-geometry rows: `Not mapped (but could be — route or endpoints are known)` 424, `Unavailable (cannot find route)` 130, `Capacity expansion only` 130, `Included in other ProjectID` 14, `Bidirectionality upgrade only` 12, `N/A` 2). Status of the null-geometry rows: operating 421, proposed 186, construction 64, cancelled 31, shelved 8, mothballed 1, retired 1. They are kept so counts and attribute totals match GEM's workbook; the tiles carry only the 3,534 rows that have a route. GeoParquet 1.1, gpio, tylertoo and rashid all accept null geometry rows (tylertoo skips them with a warning).
- 56 source geometries were invalid ("too few points in geometry component": single-vertex parts). `ST_MakeValid` turned them into geometry collections of points and lines; the points were dropped with `ST_CollectionExtract(..., 2)` so only the line parts remain. No feature became empty (0). 1 feature carried a Z coordinate that was all zero; Z is dropped.
- Rows dropped for missing or invalid coordinates: **0** (none; the 712 null-geometry rows are kept).
- Routes are not surveyed centrelines. GEM traces maps in QGIS where it can find them and otherwise draws a straight line or a curve with a few midpoints. Read `route_accuracy`: `low` 1,389; `high` 1,286; `no route` 733; `medium` 701; `very high (within meters)` 137. Definitions from GEM: `low` is a basic point A to point B connection, `medium` is not straight but not traced, `high` was traced in GIS or taken from a reliable shapefile, `very high (within meters)` is the best class, `no route` means there is no route (unavailable, or a capacity or directionality expansion).

## Quirks

- **Status vocabulary** (lower case): operating 2,975; proposed 611; construction 282; cancelled 243; shelved 103; retired 14; mothballed 9; idle 8; mixed status 1. GEM's definitions: Proposed (announced), Construction (site work begun), Shelved (two years without development, or announced shelved), Cancelled (four years without development, or announced), Operating, Idle (once operating, unused, not formally mothballed), Mothballed (formally offline, not decommissioned), Retired (decommissioned). `mixed status` is not in GEM's list; it appears on one row.
- **Mixed capacity units.** `capacity` is in the unit named by `capacity_units` (`(blank)` 1,604, `bcm/y` 1,397, `MMcf/d` 918, `MMSCMD` 118, `TJ/d` 84, `mill.Sm3/day` 59, `GWh/d` 28, `Mcf/d` 10). Compare `capacity_bcm_y`, GEM's conversion to billion cubic metres per year; it is NULL for 1,617 rows (GEM wrote `--`). The largest value is South Tunisia Gas Project Pipelines (P7651) at 6,132 bcm/y; check its reported `capacity` and `capacity_units` against GEM's wiki page before using it, because it is far above every other row (the median is 3.1 bcm/y and the 90th percentile 21.5).
- **Text in numeric columns.** GEM's `--` becomes NULL in `capacity_bcm_y`, `capacity_boed`, `length_*_km` and `cost_usd`. Values that were neither numbers nor `--` are kept as text in companion columns: `last_updated_text` (1 row(s)), `start_year1_text` (5 row(s)), `shelved_year_text` (8 row(s)), `capacity_text` (10 row(s)).
- **Diameter** is text (several values, ranges, `a/b`). `diameter_units` is `in` or `mm`, or blank. `diameter_max_mm` is a **derived** number, available for 3,087 rows; 6 rows have a diameter but no usable unit.
- **Start year**: `start_year1` is populated for 2,820 rows, from 1904 to 2046. Planned years in the future are targets, not facts.
- **Fuel**: Gas 4,246. GEM's dictionary also lists Hydrogen and Gas and Hydrogen, but this release has no such rows.
- **Cross-border** (`crosses_border`) is derived from the comma in `countries_or_areas`; spellings are not normalised (for example `Egypt,Cyprus` has no space). 335 rows are flagged.
- **Length totals**: per GEM's dictionary, rows whose `route_type` is `Included in other ProjectID` have a route that is part of another project, and their length is not included in GEM's overall totals; exclude them when summing length. This file may not match the totals on GEM's tracker page if that page describes a newer release.
- **Comparison with the workbook.** The GeoPackage and the Pipelines sheet of the workbook hold the same 4,246 `ProjectID`s and the same columns. Values match after ignoring blanks, line endings and number formatting, except: `owner` differs in 1 row(s); `route_type` differs in 3 row(s) (GeoPackage text `N/A` where the workbook is blank; a carriage return where the workbook has a newline). This mirror keeps the GeoPackage text.
- **Dates**: `last_updated` ranges from 2021-08-05 to 2025-10-28; it is the researcher's check date, not a build date.
- **Browser limitation.** Lines are drawn with `line` layers, and the Portolan data browser derives a legend only from `circle` or `fill` layers. No style here shows an automatic legend. The colour key for each style is in its description (see the README "Map styles" table and the style `description` in `collection.json`).
- Tiles carry only: `project_id`, `pipeline_name`, `segment_name`, `status`, `countries_or_areas`, `start_year1`, `capacity_bcm_y`, `diameter`, `diameter_max_mm`, `length_merged_km`, `route_accuracy`, `parent`, `crosses_border`, `wiki`. For anything else query the GeoParquet.

## Recipes

All run as written in DuckDB. They read the public URL of the data.

### Pipeline length by status

Kilometres and number of rows per status, using GEM's merged length (known length where published, otherwise the length measured on the route).

```sql
SELECT status,
       count(*)                         AS rows,
       round(sum(length_merged_km))     AS km
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor/gas-pipelines/gas-pipelines.parquet')
GROUP BY status
ORDER BY km DESC NULLS LAST;
```

### Pipelines in a bounding box (uses the bbox covering column)

Everything whose route touches a box around the Mediterranean and central Europe. The comparison on `bbox` lets the reader skip row groups; the exact test follows.

```sql
INSTALL spatial; LOAD spatial;
SELECT project_id, pipeline_name, status, countries_or_areas, capacity_bcm_y
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor/gas-pipelines/gas-pipelines.parquet')
WHERE bbox.xmin <= 20 AND bbox.xmax >= -10
  AND bbox.ymin <= 50 AND bbox.ymax >= 30
  AND ST_Intersects(geometry, ST_MakeEnvelope(-10, 30, 20, 50))
ORDER BY capacity_bcm_y DESC NULLS LAST
LIMIT 15;
```

### Capacity in development, by country

Planned and under-construction capacity in bcm/y, summed over the countries a project starts in. Projects with no bcm/y value are counted but add nothing to the sum.

```sql
SELECT start_country_or_area,
       count(*)                          AS projects,
       count(capacity_bcm_y)             AS with_capacity,
       round(sum(capacity_bcm_y), 1)     AS bcm_per_year
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor/gas-pipelines/gas-pipelines.parquet')
WHERE status IN ('proposed', 'construction')
GROUP BY 1
ORDER BY bcm_per_year DESC NULLS LAST
LIMIT 15;
```

### Join to GEM's owner entities

Split `parent_entity_ids` (semicolon separated GEM Entity IDs, ordered like `parent`) into one row per parent entity, then rank the entities by operating pipeline length. GEM Entity IDs join to the Global Energy Ownership Tracker's `All_Entities` sheet (`Entity ID`); `ProjectID` joins to its `Gas_Pipeline_Ownership` sheet.

```sql
WITH parents AS (
  SELECT project_id, length_merged_km, status,
         trim(unnest(string_split(parent_entity_ids, ';'))) AS entity_id
  FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor/gas-pipelines/gas-pipelines.parquet')
  WHERE parent_entity_ids IS NOT NULL
)
SELECT entity_id, count(*) AS projects, round(sum(length_merged_km)) AS km
FROM parents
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
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor/gas-pipelines/gas-pipelines.parquet')
WHERE status IN ('proposed', 'construction')
GROUP BY 1
ORDER BY rows DESC;
```

### Cross-border pipelines (derived flag)

Operating pipelines that list more than one country or area, largest capacity first.

```sql
SELECT project_id, pipeline_name, countries_or_areas, capacity_bcm_y, diameter, diameter_units
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor/gas-pipelines/gas-pipelines.parquet')
WHERE crosses_border AND status = 'operating'
ORDER BY capacity_bcm_y DESC NULLS LAST
LIMIT 10;
```

### Rows with no route

Projects GEM tracks without a route. They carry NULL geometry and bbox, so spatial queries skip them; list them with a plain filter.

```sql
SELECT route_type, status, count(*) AS rows
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor/gas-pipelines/gas-pipelines.parquet')
WHERE geometry IS NULL
GROUP BY ALL
ORDER BY rows DESC;
```

### Measured length against GEM's length

Geodesic length of the drawn route against `length_estimate_km`. Flip coordinates because DuckDB spheroid functions expect latitude first.

```sql
INSTALL spatial; LOAD spatial;
SELECT project_id, pipeline_name, route_accuracy,
       round(ST_Length_Spheroid(ST_FlipCoordinates(geometry)) / 1000, 1) AS km_measured,
       length_estimate_km
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor/gas-pipelines/gas-pipelines.parquet')
WHERE geometry IS NOT NULL AND status = 'operating'
ORDER BY km_measured DESC
LIMIT 10;
```

## How this was built

`python tools/collections/build_gas-pipelines.py` regenerates everything from `sources/GEM-GGIT-Gas-Pipelines-2025-11.zip` and the workbook's data dictionary. Steps: read the GeoPackage layer with DuckDB spatial through `/vsizip/`; cast numeric columns with `try_cast` (blank and `--` become NULL, odd text goes to `*_text`); `ST_MakeValid`, keep lines, `ST_Multi`; write with zstd; `gpio sort hilbert --add-bbox`; then tiles with

```
tylertoo tiles gas-pipelines.parquet gas-pipelines.pmtiles --layer-name gas-pipelines --max-zoom 9 --no-coalesce-lines --sort-key capacity_bcm_y --sort-direction desc --name 'Global Gas Infrastructure Tracker (gas pipelines), November 2025' --description 'Gas transmission pipeline routes with status, capacity, diameter and route accuracy.' --attribution '© Global Energy Monitor, CC BY 4.0' --keep-overview <tmp>/overview.parquet --spill-dir <spill-dir> --memory-limit 700MB -f -q --include-property project_id --include-property pipeline_name --include-property segment_name --include-property status --include-property countries_or_areas --include-property start_year1 --include-property capacity_bcm_y --include-property diameter --include-property diameter_max_mm --include-property length_merged_km --include-property route_accuracy --include-property parent --include-property crosses_border --include-property wiki
```

Result: zoom 0 to 9, 17.0 MB. Tile sizes at z0 to z3 (largest tile, gzip): z0 142 KB, z1 128 KB, z2 98 KB, z3 66 KB. `--no-coalesce-lines` keeps each pipeline's own attributes (merged lines would keep only one feature's); `--sort-key capacity_bcm_y` lets the bigger pipeline win each thinning cell at low zoom. At z0 to z3 tylertoo thins to 2,036 to 3,918 line features; distinct pipelines present per zoom (of 3,534 routes): z0 2,036, z1 2,725, z2 3,122, z3 3,273, z4 3,350, z5 3,378, z6 3,396, z7 3,406, z8 3,411, z9 3,534.

## Citation and license

Global Energy Monitor, Global Gas Infrastructure Tracker, Global Gas Infrastructure Tracker - Gas Pipelines - November 2025 release. Licensed CC BY 4.0. Attribute Global Energy Monitor. This is a mirror; the authoritative source is the [tracker page](https://globalenergymonitor.org/projects/global-gas-infrastructure-tracker/).
