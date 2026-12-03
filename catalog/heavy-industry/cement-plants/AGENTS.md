# AGENTS.md: Cement and concrete plants, GEM July 2026

Guidance for agents and scripts using the `cement-plants` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[Global Cement and Concrete Tracker](https://globalenergymonitor.org/projects/global-cement-concrete-tracker/).
Public files: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/cement-plants.parquet` and `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/cement-plants.pmtiles`.

## What a row is

One row per **plant**: 3,884 plants in 171 countries and areas. `gem_plant_id`
is unique per row. Geometry is a Point in OGC:CRS84 (longitude, latitude).

## The Coordinates quirk

The source sheet has no separate latitude/longitude column. A single `Coordinates` column holds a "lat, lon"
text string (e.g. `"36.747413, 36.217330"`). This build parses it into `latitude` and `longitude` (float,
decimal degrees) and the point `geometry`, then drops `Coordinates` itself. All 3,884 rows parsed;
0 row(s) failed to parse or fell outside a valid range and were dropped from this file.

## Join keys

- `gem_plant_id` (GEM `GEM plant ID`, format `P10000012XXXX`) is unique per row here, and is the asset ID in
  the Global Energy Ownership Tracker's `Asset_Ownership` sheet under `Asset Type = 'Cement or Concrete Plant'`.
- `owner_gem_entity_id` and `parent_gem_entity_id` hold company IDs of the form `E100002004103` in GEM's
  Global Energy Ownership Tracker (its `Entity ID`). A cell can hold several IDs separated by `;`, each
  followed by its ownership share in brackets (3,884 rows have an owner ID). See the
  [energy-ownership collection](../../finance-and-corporates/energy-ownership/README.md).
- `sfi_id` and `leadit_project_id` are external cross-reference IDs (Spatial Finance Initiative, LeadIT Project),
  not GEM joins.
- `gem_wiki_page` is the plant's GEM.wiki page.
- No GEM ID links this collection to [iron and steel plants](../iron-steel-plants/README.md) or
  [iron ore mines](../iron-ore-mines/README.md); cross-reference by country and company name only. For fuel
  and energy use at these plants, see [power plants](../../energy-transition/power-plants/README.md).

## Quirks that give silently wrong answers

- **"unknown" and null mean different things in the capacity-like columns, and this build normalises both to
  null.** `cement_capacity_million_metric_tonnes_per_annum`, `clinker_capacity_million_metric_tonnes_per_annum`,
  `2024_2025_cement_production_million_metric_tonnes`, `plant_age`, `number_of_existing_kilns` and
  `number_of_developing_kilns` all mix numbers with the literal text "unknown" (not confirmed) and a true null
  (GEM's own "N/A": not applicable, for example clinker-only plants have no cement capacity, grinding plants
  have no clinker capacity). Both read as SQL `NULL` in the numeric column. The literal "unknown" text is kept
  verbatim in each column's `*_text` companion, so you can tell "not confirmed" from "not applicable" by
  checking `plant_type` and the `*_text` column together.
  493 of 3,884 plants have no numeric cement capacity, 3,838 of
  them the literal "unknown" (the rest are clinker-only plants, GEM's "N/A").
- **`cement_color` and `majority_cement_type` are null, not "unknown", for clinker-only plants** (they make no
  cement to have a colour or type). `cement_color` is null for 46 plants; the literal
  "unknown" (1,027 rows) is a separate, populated value meaning GEM could not
  confirm the colour.
- **`clinker_production_method` is null for grinding plants** (1,037 plants, which have no
  kiln), not "unknown". Status counts: dry 2,539, unknown 192, wet 92, semidry 13, mixed 11.
- **`ccs_ccus` is null for grinding plants** (1,037 rows), since there is no kiln to attach
  carbon capture to. 87 plants are flagged "yes", 2,760 "no"; GEM's own note is
  that CCS/CCUS projects are rare and well-publicised when real, so the absence of a report defaults to "no"
  rather than "unknown".
- **`start_date` mixes date formats** in this release: a bare year, a year-month, a full year-month-day, a
  full timestamp, a few rows with day and month swapped, and the literal "unknown"
  (907 rows). `start_year` is derived by taking the first four characters, which gives
  a comparable year (1833-2028 where present) regardless of the rest of the
  format.
- **`clay_calcination` carries one capitalised duplicate** ("Yes", 1 row, alongside many rows of
  "yes"), kept verbatim rather than merged, since this mirror changes no values.
- **Owner, parent and the entity-ID columns pack several values into one string**, each followed by its
  ownership share in square brackets.
- **Approximate coordinates.** `coordinate_accuracy` is `exact` or `approximate`
  (394 of 3,884 rows approximate).

## Columns

All 52 columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`latitude`, `longitude`, `start_year`, `geometry` and `bbox`.

## Tested DuckDB queries

### 1. Plants by status and type

```sql
SELECT plant_type, operating_status, count(*) AS plants
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/cement-plants.parquet')
GROUP BY ALL
ORDER BY plant_type, plants DESC;
```

### 2. Operating cement capacity by country

```sql
SELECT country_area, count(*) AS plants,
       round(sum(cement_capacity_million_metric_tonnes_per_annum), 1) AS mtpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/cement-plants.parquet')
WHERE operating_status = 'operating'
GROUP BY country_area
ORDER BY mtpa DESC NULLS LAST
LIMIT 10;
```

### 3. Exclude rows GEM could not confirm a capacity for

`cement_capacity_million_metric_tonnes_per_annum` is already null for both "unknown" and GEM's "N/A"; use the
`_text` column to separate them.

```sql
SELECT count(*) AS confirmed_capacity_rows
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/cement-plants.parquet')
WHERE cement_capacity_million_metric_tonnes_per_annum IS NOT NULL;
```

### 4. Plants with carbon capture (CCS/CCUS)

```sql
SELECT plant_name_english, country_area, operating_status, plant_type
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/cement-plants.parquet')
WHERE ccs_ccus = 'yes'
ORDER BY country_area;
```

### 5. White or mixed cement colour, by plant

```sql
SELECT plant_name_english, country_area, cement_color, plant_type
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/cement-plants.parquet')
WHERE cement_color IN ('white', 'both')
ORDER BY country_area
LIMIT 15;
```

### 6. Bounding-box filter with the bbox covering column (eastern China)

```sql
SELECT plant_name_english, operating_status, cement_capacity_million_metric_tonnes_per_annum
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/cement-plants.parquet')
WHERE bbox.xmin > 110 AND bbox.xmax < 123
  AND bbox.ymin > 28 AND bbox.ymax < 42
ORDER BY cement_capacity_million_metric_tonnes_per_annum DESC NULLS LAST
LIMIT 10;
```

### 7. Plants within 100 km of a point (needs spatial)

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT plant_name_english, country_area, operating_status,
       round(ST_Distance_Sphere(geometry, ST_Point(2.35, 48.86)) / 1000) AS km_from_paris
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/cement-plants.parquet')
WHERE bbox.xmin BETWEEN -1 AND 6 AND bbox.ymin BETWEEN 47 AND 51
  AND ST_Distance_Sphere(geometry, ST_Point(2.35, 48.86)) < 100000
ORDER BY km_from_paris;
```

### 8. Join to the Global Energy Ownership Tracker (owner entity IDs)

```sql
SELECT gem_plant_id, plant_name_english,
       regexp_extract_all(owner_gem_entity_id, 'E[0-9]+') AS owner_entity_ids
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/cement-plants/cement-plants.parquet')
WHERE owner_gem_entity_id IS NOT NULL AND operating_status = 'operating'
LIMIT 10;
```


## Map styles

See `catalog/cement-plants/styles/`: one MapLibre style per question (operating status, plant type, cement colour,
capacity, carbon capture, and clinker production method). Each points at `pmtiles://../cement-plants.pmtiles`.
The tiles keep every point at every zoom (no thinning) and carry only these attributes: gem_plant_id, plant_name_english, country_area, operating_status, plant_type, cement_color, cement_capacity_million_metric_tonnes_per_annum, clinker_production_method, ccs_ccus, start_year, coordinate_accuracy.

## How this was built

`tools/collections/build_cement-plants.py` reads the `Final_data` sheet of `Plant-level data - Global Cement and Concrete Tracker - July 2026 - Standard Copy V1.xlsx` (converted to raw Parquet by
`tools/extract_raw.py`), parses `Coordinates` into `latitude`/`longitude`, keeps GEM's values, renames columns
with `snake()`, builds point geometry, sorts by Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet
1.1, zstd) and tiles with:

```
tylertoo tiles cement-plants.parquet cement-plants.pmtiles --layer-name cement-plants --max-zoom auto:10 --no-density-drop --point-thinning 0 --sort-key cement_capacity_million_metric_tonnes_per_annum --sort-direction desc --feature-order cement_capacity_million_metric_tonnes_per_annum:desc --name "GEM cement and concrete plants" --description "Global Cement and Concrete Tracker, July 2026 release, one point per cement plant" --attribution "© Global Energy Monitor, CC BY 4.0" --spill-dir <tmp dir> --memory-limit 700MB -f --include-property gem_plant_id --include-property plant_name_english --include-property country_area --include-property operating_status --include-property plant_type --include-property cement_color --include-property cement_capacity_million_metric_tonnes_per_annum --include-property clinker_production_method --include-property ccs_ccus --include-property start_year --include-property coordinate_accuracy
```

Tiles span z0 to z7. Rows dropped for missing or invalid coordinates:
0.
Release mirrored: July 2026 (GEM file created 2026-07-01). License CC BY 4.0, attribution "Global Energy
Monitor".
