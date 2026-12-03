# AGENTS.md: Oil and gas power plants (units), GEM August 2026

Guidance for agents and scripts using the `oil-gas-plants` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[Global Oil and Gas Plant Tracker](https://globalenergymonitor.org/projects/global-oil-gas-plant-tracker/).
Public files: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/oil-gas-plants.parquet` and `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/oil-gas-plants.pmtiles`.

## What a row is

One row per **unit** of an oil or gas-fired plant: 14,099 rows at 6,300 plants;
2,981 plants have more than one unit. Geometry is a Point in OGC:CRS84 (longitude,
latitude), built from GEM's Latitude and Longitude. Those two columns are not kept in the file.

GEM applies a capacity cutoff before a unit is even in this sheet: *This database only includes oil and gas-fired generating units 20 MW and larger for the European Union and United Kingdom, and units 50 MW and larger elsewhere globally.* Minimum capacity
in this file is 20 MW, median 156 MW, max 9,200 MW.

## The two companion sheets this collection does not publish

The source workbook carries two more sheets with the identical 46-column schema, kept separate by GEM and not
unioned into this collection:

- **`Sub-Threshold_Units`** (1,104 rows): units below the capacity cutoff above. Measured at
  build time: 1,104 of its 1,104 distinct GEM unit IDs (100.0%)
  already appear in `power-plants`' oil/gas rows. Publishing it again here would duplicate power-plants, not
  add a new mappable layer, so it is left out.
- **`IRP_Units`** (151 rows): early-stage US gas proposals found only in utility integrated
  resource plans. GEM's own About sheet states these "do not have wiki pages and are not included in the
  summary table analysis, dashboard, or map". Measured at build time: 0 of its 151 distinct GEM
  unit IDs appear in `power-plants` either. Not a mappable asset layer by GEM's own account, so it is left out.

## Relationship to `power-plants`: which collection to prefer

These same units are also inside this catalog's
[power-plants](../../energy-transition/power-plants/README.md) collection (the Global Integrated Power
Tracker), re-coded into its schema that spans every fuel type (coal, solar, wind, hydropower, nuclear,
geothermal, bioenergy and oil/gas). Measured at build time, joining on GEM unit ID against `power-plants`
rows where `type = 'oil/gas'` (15,203 rows there):

- This collection's 14,099 units: **14,099 matched (100.0%)**.
- `Sub-Threshold_Units`' 1,104 units: **1,104 matched (100.0%)**.
- `IRP_Units`' 151 units: **0 matched (0.0%)**.

In other words, `power-plants`' entire oil/gas universe is this collection's units plus `Sub-Threshold_Units`'
units; `IRP_Units` is excluded from both. The two collections carry the same units under the same IDs, so pick
by question, not by coverage:

- **Use this collection (`oil-gas-plants`)** for anything specific to the oil/gas tracker itself: `chp`,
  `ccs_attachment`, `turbine_engine_technology`, `equipment_manufacturer_model`, the conversion/replacement
  chain columns, `captive_industry_use`/`captive_industry_type`, or `fuel` in GEM's own free-text form.
- **Use `power-plants`** when you need a single schema across fuel types (comparing oil/gas against coal,
  solar, wind, and so on), or need the below-threshold units that only `power-plants` carries (via
  `Sub-Threshold_Units`).

See recipe 8 below for a tested join between the two collections.

## Join keys

- `gem_unit_id` (GEM `GEM unit ID`) is unique per row here, and is the same ID
  [power-plants](../../energy-transition/power-plants/README.md) uses as `gem_unit_phase_id` for the units each
  collection shares (see above).
- `gem_location_id` (GEM `GEM location ID`) identifies the whole plant and repeats across its units. Non-unique
  by design; it is the same ID used across GEM's other trackers and the
  [energy ownership](../../finance-and-corporates/energy-ownership/README.md) collection's asset-level sheets.
- `owner_s_gem_entity_id` and `parent_gem_entity_id` hold company IDs of the form `E100002004103` in GEM's
  [Global Energy Ownership Tracker](../../finance-and-corporates/energy-ownership/README.md) (its
  `Entity ID`). A cell can hold several IDs separated by `;` (13,940 rows have owner IDs).
- `conversion_from_replacement_of_gem_unit_id` and `conversion_to_gem_unit_id` are self-referential: each holds
  another row's `gem_unit_id` within this same collection, where GEM records a conversion or replacement chain
  (626 and 9 rows respectively).

## Quirks that give silently wrong answers

- **Fuel is messy; fuel_classification is not.** `fuel` is GEM's free-text fuel mix (hundreds of distinct
  combinations, sometimes with a percentage in brackets). Never style or group by it directly; use
  `fuel_classification` (Gas 8,177, Multi Fuel 3,674, Oil 1,312, LNG only 936).
- **CHP and CCS attachment are three states, not boolean.** `chp` (not found 5,697, yes 3,648, no 3,171, null 1,583) and
  `ccs_attachment` (null 7,360, not found 6,246, no 306, yes 187) hold `yes`, `no` or the literal text `not found`; a true null is
  a fourth, distinct meaning (GEM recorded nothing at all for that unit).
- **Status vocabulary** (lower case): operating 9,780, pre-construction 1,085, announced 738, construction 637, cancelled - inferred 4 y 468, retired 395, mothballed 326, shelved - inferred 2 y 297, cancelled 281, shelved 92. GEM infers `shelved` after 2 years and
  `cancelled` after 4 years without development updates (see the `status` column's description in
  `table:columns` for GEM's own definitions). Cancelled, shelved and retired units are in the file, so filter
  before totalling capacity. Reference sum this release: operating capacity 2,237,900 MW.
- **Captive and backup flags are null-means-no.** `captive_industry_use` is null for non-captive plants
  (2,939 rows are captive); `backup_power` holds `yes` for 21 rows and null
  otherwise, not "no".
- **Share-imputed flags.** `owner_share_imputed`/`parent_share_imputed` hold `Y` where GEM estimated rather
  than found the ownership share (1,518 and 3,510 rows
  respectively); null means not imputed.
- **Approximate coordinates.** `location_accuracy` is `approximate`, `exact`
  (2,134 rows not exact).
- **Start year is often missing.** 2,134 of 14,099 rows have no `start_year`
  (range 1924-2041 where present); GEM does not give a start year for
  cancelled or shelved units. `start_era` buckets it for styling and mixes realised and planned starts.

## Columns

All 47 columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). The column whose description begins with `Derived.` is not GEM's:
`start_era` (plus `geometry` and `bbox`).

## Tested DuckDB queries

### 1. Units by status and fuel classification

```sql
SELECT fuel_classification, status, count(*) AS units,
       round(sum(capacity_mw)) AS mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/oil-gas-plants.parquet')
GROUP BY ALL
ORDER BY fuel_classification, units DESC;
```

### 2. Operating capacity by country

```sql
SELECT country_area, count(DISTINCT gem_location_id) AS plants,
       round(sum(capacity_mw)) AS operating_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/oil-gas-plants.parquet')
WHERE status = 'operating'
GROUP BY country_area
ORDER BY operating_mw DESC
LIMIT 10;
```

### 3. Plants as units rolled up (largest by summed unit capacity, not a GEM total)

```sql
SELECT gem_location_id, any_value(plant_name) AS plant, any_value(country_area) AS country,
       count(*) AS units, round(sum(capacity_mw)) AS mw_all_units,
       string_agg(DISTINCT status, ', ') AS statuses
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/oil-gas-plants.parquet')
GROUP BY gem_location_id
ORDER BY mw_all_units DESC
LIMIT 10;
```

### 4. Bounding-box filter with the bbox covering column (US Gulf Coast)

```sql
SELECT plant_name, unit_name, status, fuel_classification, capacity_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/oil-gas-plants.parquet')
WHERE bbox.xmin > -98 AND bbox.xmax < -88
  AND bbox.ymin > 26 AND bbox.ymax < 31
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;
```

### 5. Combined heat and power (CHP) units by turbine technology

```sql
SELECT turbine_engine_technology, count(*) AS chp_units, round(sum(capacity_mw)) AS mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/oil-gas-plants.parquet')
WHERE chp = 'yes'
GROUP BY ALL
ORDER BY chp_units DESC;
```

### 6. Units within 100 km of a point (needs spatial)

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT plant_name, unit_name, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(-95.4, 29.3)) / 1000) AS km_from_houston
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/oil-gas-plants.parquet')
WHERE bbox.xmin BETWEEN -98 AND -93 AND bbox.ymin BETWEEN 27 AND 31
  AND ST_Distance_Sphere(geometry, ST_Point(-95.4, 29.3)) < 100000
ORDER BY km_from_houston;
```

### 7. Join to the Global Energy Ownership Tracker (owner entity IDs)

`owner_s_gem_entity_id` can hold several IDs separated by semicolons, so extract the `E...` IDs first. The
Ownership Tracker's `Entity ID` column lives in GEM's separate workbook; this query only splits the IDs.

```sql
SELECT gem_unit_id, plant_name,
       regexp_extract_all(owner_s_gem_entity_id, 'E[0-9]+') AS owner_entity_ids
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/oil-gas-plants.parquet')
WHERE owner_s_gem_entity_id IS NOT NULL AND status = 'operating'
LIMIT 10;
```

### 8. Join to power-plants by GEM unit ID (richer cross-fuel attributes, same units)

Every `gem_unit_id` here matches `power-plants.gem_unit_phase_id` (14,099 of 14,099
measured at build time). Use this to bring in power-plants' cross-fuel-type fields for the same units, or to
confirm a unit also appears there.

```sql
SELECT a.gem_unit_id, a.plant_name, a.fuel_classification, a.turbine_engine_technology,
       b.type AS power_plants_type, b.status AS power_plants_status
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/oil-and-gas/oil-gas-plants/oil-gas-plants.parquet') a
JOIN read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.parquet') b ON a.gem_unit_id = b.gem_unit_phase_id
WHERE a.status = 'operating'
LIMIT 10;
```


## Map styles

See `catalog/oil-gas-plants/styles/`: one MapLibre style per question (fuel classification, status, capacity, turbine
or engine technology, commissioning era and CHP). Each points at `pmtiles://../oil-gas-plants.pmtiles`. The tiles keep
every point at every zoom (no thinning) and carry only these attributes: plant_name, unit_name, country_area, status, capacity_mw, fuel_classification, turbine_engine_technology, chp, ccs_attachment, start_year, start_era, gem_location_id, gem_unit_id.

## How this was built

`tools/collections/build_oil-gas-plants.py` reads the `Gas_Oil_Units` sheet of `Global Oil and Gas Plant Tracker (GOGPT) - August 2026.xlsx` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, builds point geometry, sorts by
Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
tylertoo tiles oil-gas-plants.parquet oil-gas-plants.pmtiles --layer-name oil-gas-plants --max-zoom auto:12 --no-density-drop --point-thinning 0 --sort-key capacity_mw --sort-direction desc --feature-order capacity_mw:desc --name "GEM oil and gas plants (units)" --description "Global Oil and Gas Plant Tracker, August 2026 release, one point per oil or gas generating unit" --attribution "© Global Energy Monitor, CC BY 4.0" --spill-dir <tmp dir> --memory-limit 700MB -f --include-property plant_name --include-property unit_name --include-property country_area --include-property status --include-property capacity_mw --include-property fuel_classification --include-property turbine_engine_technology --include-property chp --include-property ccs_attachment --include-property start_year --include-property start_era --include-property gem_location_id --include-property gem_unit_id
```

Tiles span z0 to z8. Rows dropped for missing or invalid coordinates:
0. Release mirrored: August 2026 (GEM file created 2026-08-01). License CC BY 4.0,
attribution "Global Energy Monitor".
