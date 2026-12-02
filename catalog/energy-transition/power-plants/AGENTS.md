# AGENTS.md: Global Integrated Power Tracker (September 2026)

Guidance for AI agents and automated clients using the `power-plants` collection.
Every claim here is quoted from GEM or measured from the published file when this
page was built. Public root: https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/

## What a row is

One row is one **unit or phase** of a power plant or project, not one plant:
183,404 rows, 183,404 distinct `gem_unit_phase_id`, at
145,596 distinct `gem_location_id`. A plant with several units has
several rows at the same point. Count plants with `count(DISTINCT gem_location_id)`,
and never sum `capacity_mw` across rows and call it a plant total without grouping
(recipe 4). Rows by `type`: `utility-scale solar` (103,940), `wind` (35,089), `oil/gas` (15,203), `coal` (14,674), `hydropower` (7,023), `bioenergy` (4,815), `nuclear` (1,825), `geothermal` (835).

Status values (GEM's definitions are in the `status` column description):
`operating` is 128,100 rows, 8,718,912 MW in total.
Geometry is a point per row in WGS84 (OGC:CRS84, longitude then latitude), built from
GEM's "Latitude" and "Longitude" without change. 19,298 coordinates are shared
by more than one row, so points overlap.

## Files

- GeoParquet 1.1: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.parquet` (Hilbert-sorted, zstd, with a `bbox` covering column).
- PMTiles: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.pmtiles`, layer `power-plants`, zoom 0 to 10.
  Tiles carry only: `type`, `status`, `capacity_mw`, `start_year`, `technology`, `plant_project_name`, `unit_phase_name`, `country_area`, `location_accuracy`, `data_center_ppa`, `gem_location_id`, `gem_unit_phase_id`, and
  `tile_dc_ppa` (a tiling helper, 1 for Data Center PPA rows). Use the Parquet for
  everything else. Low zooms are thinned with capacity as the priority, so a small unit
  can be absent from a coarse tile; every row is present at zoom 10.

## Join keys

| Key | Where | Format | Unique here |
|---|---|---|---|
| `gem_unit_phase_id` | this file | `G1` + 11 digits | yes, one row each |
| `gem_location_id` | this file | `L1` + 11 digits | no, one per plant location |
| `owner_s_gem_entity_id`, `parent_s_gem_entity_id` | this file | `E1` + 11 digits, `; `-separated, each with a `[share%]` suffix | no |
| `conversion_from_replacement_of_gem_unit_id`, `conversion_to_gem_unit_id` | this file | GEM unit IDs | no |

- Global Energy Ownership Tracker (November 2026 release, a separate
  GEM workbook, mirrored here as
  [Energy ownership](../../finance-and-corporates/energy-ownership/README.md)):
  its `Asset_Ownership` sheet joins on `Asset Unit ID` = `gem_unit_phase_id` for coal,
  oil and gas and bioenergy units, and on `Asset ID` = `gem_location_id`. In this release
  32,505 units match by unit ID (bioenergy 3,914, coal 14,651, oil/gas 13,940); solar, wind, hydropower, nuclear
  and geothermal units do not appear there by unit ID. Entity IDs resolve through its
  `All_Entities` sheet (`Entity ID`): 13,117 of 15,367
  distinct entity IDs used in this file are found there.
- GEM's other single-fuel trackers use the same `GEM location ID` and a unit or phase ID column
  (`GEM unit ID`, `GEM phase ID` or `GEM unit/phase ID`) with the same values, mirrored here as
  [utility-scale solar](../../renewables-and-other-power/solar/README.md),
  [wind](../../renewables-and-other-power/wind/README.md),
  [hydropower](../../renewables-and-other-power/hydropower/README.md),
  [nuclear](../../renewables-and-other-power/nuclear/README.md),
  [geothermal](../../renewables-and-other-power/geothermal/README.md),
  [bioenergy](../../renewables-and-other-power/bioenergy/README.md) and
  [oil and gas plants](../../oil-and-gas/oil-gas-plants/README.md). GEM's Global Coal Plant
  Tracker uses the same ID scheme too, but is not mirrored here as its own collection: every
  coal unit it covers is already a row in this file.
- `other_ids_location` and `other_ids_unit_phase` hold comma-separated `source: id` pairs
  from external datasets (for example `TZ`, `WKSL`, `OpenStreetMap`, `GVP`, `EIA`,
  `World Resources Institute`). They are free text, not a join key to another file here.

## Licensing: read before redistributing

All of GEM's data is CC BY 4.0 ([license](https://creativecommons.org/licenses/by/4.0/), [GEM's license page](https://globalenergymonitor.org/creative-commons-license)).
GEM's own About sheet says:

> Copyright © Global Energy Monitor. Global Integrated Power Tracker, September 2026 release. Distributed under a Creative Commons Attribution 4.0 International License. (See the CC license for attribution requirements if sharing or adapting the data set.)

GEM then flags rows that include third-party data under different terms:

> Please note records with a “TZ ID” in the Other IDs (unit/phase) column were partially or fully sourced from the TransitionZero, Solar Asset Mapper, August 2025. 
> Copyright © TransitionZero, Solar Asset Mapper, August 2025. Distributed under a Creative Commons Attribution-Non-Commercial 4.0 International License (CC BY-NC 4.0).

And, in the Global Solar Power Tracker About sheet (the source of these rows):

> Records with a WKSL ID in the Other IDs (unit/phase) column were partially or fully sourced from the wiki-solar.org April, 2023 proprietary dataset.

Both kinds of row are kept here, unchanged. Two derived columns, computed by this
mirror, mark them:

- `transitionzero_sourced`: Other IDs contain `TZ:`. 18,764 rows (utility-scale solar 18,763, geothermal 1).
- `wikisolar_sourced`: Other IDs contain `WKSL:`. 4,856 rows.
- 1,278 rows are both; 22,342 rows have at least one flag; 161,062 have neither.

Whether the CC BY-NC 4.0 terms or the wiki-solar terms restrict your use is for you to
decide; this mirror does not interpret them. To drop the flagged rows, use recipe 3.

## Quirks that produce silently wrong answers

- Grain: unit or phase, see above. Capacity is per row.
- `start_year`, `retired_year` and `unit_conversion_year` are integers here (GEM stores
  whole-number years as floats); 54,543 rows have no start year, and
  2 rows have `capacity_mw` = 0. Years run 1896 to 2045.
- `location_accuracy` has three spellings: `exact` (109,710), `approximate`
  (73,623) and `Approximate` (71, capital A).
  Compare with `lower(location_accuracy)`. "Approximate" means placed by nearest city or
  other research information, per GEM.
- `data_center_ppa` is populated only for nuclear and geothermal (geothermal 18, nuclear 14); every other row is null.
- Status includes inferred variants: `shelved - inferred 2 y` and `cancelled - inferred 4 y`.
  Filter with `status LIKE 'cancelled%'` to catch both.
- Owner, parent and entity-ID columns are `; `-separated lists. The name list and the ID list
  have the same length and order in every row, so unnest both together (recipe 6). Percent
  suffixes differ in format between owners (`[50%]`) and parents (`[50.0%]`).
- Entity IDs identify companies; the Ownership Tracker, not this file, holds the ownership
  chain between them.
- Columns that exist but are empty in this release: `hydrogen_capable`.
- Hydropower columns `country_area_1_hydropower_only` and similar are populated only for
  hydropower rows; `capacity_rating_solar_only` only for solar; `fuel_combustion_only` only
  for combustion plants. Null means not applicable or not recorded, not zero.
- Column names are GEM's headers in snake_case; each `table:columns` description ends with
  `Source column: "<GEM header>"`. Lat/lon columns are dropped (they are the geometry).
- Tile attributes are a subset of the file; counts from tiles are not counts of rows.

## Tested queries

Run in DuckDB with `INSTALL httpfs; LOAD httpfs;`. Each was also run against the local
build (all returned rows when this page was built).

### 1. Operating capacity by fuel type

Sum nameplate capacity of operating units by GEM technology group.

```sql
SELECT type, count(*) AS units, round(sum(capacity_mw)) AS operating_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.parquet')
WHERE status = 'operating'
GROUP BY type
ORDER BY operating_mw DESC;
```

### 2. Units inside a bounding box (Iberia)

Filter on the `bbox` covering column so DuckDB can skip row groups, with no spatial extension needed.

```sql
SELECT type, status, count(*) AS units, round(sum(capacity_mw)) AS mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.parquet')
WHERE bbox.xmin >= -10 AND bbox.xmax <= 4
  AND bbox.ymin >= 36 AND bbox.ymax <= 44
GROUP BY type, status
ORDER BY mw DESC
LIMIT 10;
```

### 3. Exclude TransitionZero and wiki-solar sourced rows

Drop every row GEM flags as partly sourced from the two third-party datasets, using the derived boolean columns.

```sql
SELECT type, count(*) AS units
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.parquet')
WHERE NOT transitionzero_sourced AND NOT wikisolar_sourced
GROUP BY type
ORDER BY units DESC;
```

### 4. Plants rather than units

One row is a unit or phase. Roll up to the plant location with `gem_location_id`.

```sql
SELECT gem_location_id,
       any_value(plant_project_name) AS plant,
       any_value(country_area) AS country,
       count(*) AS units,
       sum(capacity_mw) AS total_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.parquet')
WHERE status = 'operating' AND type = 'nuclear'
GROUP BY gem_location_id
ORDER BY total_mw DESC
LIMIT 10;
```

### 5. Units with a data center PPA

GEM's `Data Center PPA` flag is populated only for nuclear and geothermal units.

```sql
SELECT type, country_area, plant_project_name, unit_phase_name, status, capacity_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.parquet')
WHERE data_center_ppa = 'yes'
ORDER BY capacity_mw DESC
LIMIT 10;
```

### 6. Largest parent companies by operating capacity

Parent names and IDs are `; `-separated lists in matching order, each with a `[share%]` suffix. Unnest both together and weight capacity by the ownership share.

```sql
WITH p AS (
  SELECT capacity_mw,
         unnest(string_split(parent_s_gem_entity_id, '; ')) AS id_part,
         unnest(string_split(parent_s, '; ')) AS name_part
  FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.parquet')
  WHERE status = 'operating' AND parent_s_gem_entity_id IS NOT NULL
)
SELECT regexp_extract(id_part, '(E[0-9]+)', 1) AS parent_entity_id,
       regexp_replace(name_part, '\s*\[[^]]*\]$', '') AS parent,
       round(sum(capacity_mw * coalesce(try_cast(regexp_extract(id_part, '\[([0-9.]+)%\]', 1) AS DOUBLE), 100) / 100)) AS attributable_mw
FROM p
GROUP BY 1, 2
ORDER BY attributable_mw DESC
LIMIT 10;
```

## Map styles

Six styles under `styles/`; the default is fuel type. Each is MapLibre style v8 reading
`pmtiles://../power-plants.pmtiles`, layer `power-plants`, with no basemap.

## How this was built

Source: `Global Integrated Power September 2026 V2.xlsx`, sheet "Power facilities", converted to Parquet and then rebuilt by one
script, `tools/collections/build_power-plants.py`. Steps: DuckDB reads the sheet, renames
columns to snake_case, casts whole-number year columns to integer, drops Latitude and
Longitude after building `ST_Point(Longitude, Latitude)`, adds the two derived booleans;
`gpio sort hilbert --add-bbox --geoparquet-version 1.1` writes the final file. No value is
changed, no row is dropped, and the workbook's report sheets are not included. Tiles:

```bash
tylertoo tiles tile-input.parquet power-plants.pmtiles \
  --layer-name power-plants \
  --max-zoom 10 \
  --drop-rate 1.3 \
  --memory-limit 700MB \
  --sort-key capacity_mw \
  --sort-direction desc \
  --entry-zoom tile_dc_ppa:1=2 \
  --spill-dir ./spill \
  --include-property type \
  --include-property status \
  --include-property capacity_mw \
  --include-property start_year \
  --include-property technology \
  --include-property plant_project_name \
  --include-property unit_phase_name \
  --include-property country_area \
  --include-property location_accuracy \
  --include-property data_center_ppa \
  --include-property gem_location_id \
  --include-property gem_unit_phase_id \
  --include-property tile_dc_ppa -f
```

where `tile-input.parquet` is the same file with one extra column,
`tile_dc_ppa` (1 where `data_center_ppa` = 'yes', else 0), which `--entry-zoom` needs so
those 32 rows become eligible from zoom 2 (the density budget can still omit some in a coarse tile).

Cite as: Global Energy Monitor, Global Integrated Power Tracker, September 2026 release.
