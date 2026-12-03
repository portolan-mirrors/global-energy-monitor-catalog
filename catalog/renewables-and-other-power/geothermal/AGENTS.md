# AGENTS.md: Geothermal power units, GEM March 2026

Guidance for agents and scripts using the `geothermal` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[Global Geothermal Power Tracker](https://globalenergymonitor.org/projects/global-geothermal-power-tracker/).
Public files: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/geothermal/geothermal.parquet` and `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/geothermal/geothermal.pmtiles`.

## What a row is

One row per **unit** of a geothermal power plant: 835 rows at 484 distinct
`gem_location_id`. A plant with several units has several rows, often at the same point
(178 locations have more than one unit). Count plants with
`count(DISTINCT gem_location_id)`, and never sum `unit_capacity_mw` across rows and call it a plant total
without grouping (recipe 3). Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's
Latitude and Longitude. Those two columns are not kept in the file.

## Join keys

- `gem_unit_id` (GEM `GEM unit ID`) is unique per row here.
- `gem_location_id` (GEM `GEM location ID`) identifies the whole plant and repeats across its units. It is
  the same ID GEM uses across its other trackers, including
  [power-plants](../../energy-transition/power-plants/README.md) (GEM's Global Integrated Power Tracker), and
  the [Global Energy Ownership Tracker](../../finance-and-corporates/energy-ownership/README.md)'s asset sheets.
- `owner_gem_entity_id` and `operator_gem_entity_id` hold company IDs of the form `E100000137790` in the
  [Global Energy Ownership Tracker](../../finance-and-corporates/energy-ownership/README.md) (its `Entity ID`).
  A cell can hold several IDs separated by `;`, with the share in brackets (706 rows
  have an owner ID).
- `parent_gem_entity_id` is the same kind of join key in other GEM trackers, but **every row is null here**
  (0 of 835 non-null); the workbook types the empty column as a
  number, so this file casts it to text for consistency with the other ID columns.
- `wiki_url` is the unit's GEM.wiki page.

## Quirks that give silently wrong answers

- **Status vocabulary** (GEM's definitions are in the `status` column description): operating 505, pre-construction 120, announced 82, construction 53, cancelled - inferred 4 y 25, cancelled 17, shelved - inferred 2 y 13, retired 11, shelved 6, mothballed 3.
  GEM infers `shelved - inferred 2 y` after 2 years and `cancelled - inferred 4 y` after 4 years without
  updates. Cancelled, shelved and retired units are in the file, so filter on `status` before totalling
  capacity. Reference sum this release: operating capacity 16,627 MW.
- **Technology is GEM's own column name "Technology", not the "Type" header used in the About sheet's
  Columns block.** The ten values and their GEM definitions are quoted in the `technology` column
  description, taken from the About sheet's Definitions block instead. By count: unknown type 337, binary cycle 234, flash steam - single 124, flash steam - double 50, dry steam 50, flash steam - unknown 14, enhanced geothermal systems (EGS) 14, flash steam - triple 5, advanced geothermal systems (AGS) 5, geopressured geothermal system (GGS) 2.
- **Start year is often missing.** 222 of 835 rows have no `start_year`
  (range 1958-2045 where present); GEM does not give a start year for
  cancelled or shelved units. `start_era` buckets it for styling and mixes commissioned and planned starts:
  no start year 222, 2010-2019 157, 2020-2026 106, before 1990 102, 2027 or later 94, 1990-1999 77, 2000-2009 77.
- **Retired year is rare.** Only 22 of 835 rows carry a `retired_year`;
  GEM's definition covers mothballed units too, whenever a unit stops operating.
- **Three-state flags, not booleans.** `green_hydrogen_producing` holds `yes`, `no`, `not found` or null
  (no 18, yes 7, not found 59), and `data_center_ppa` holds `yes` or null (18 rows `yes`); neither
  is a true/false column.
- **Locations are partly approximate.** `location_accuracy` is `exact` or `approximate`
  (280 of 835 rows not exact). Units of the same plant often share one point.
- **`parent_gem_entity_id` is always null this release.** Use `owner_gem_entity_id` or
  `operator_gem_entity_id` for ownership joins instead.
- **Owner/operator free text.** `owner` and `operator` are company names, not IDs; use the matching
  `*_gem_entity_id` column to join the Global Energy Ownership Tracker.
- **Research dates.** `date_last_researched` runs 2023-05-01 to 2026-02-12;
  units are researched at different times.

## Columns

All 35 columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`start_era`, `geometry` and `bbox`.

## Tested DuckDB queries
### 1. Operating capacity by country

Sum nameplate capacity of operating units by country.

```sql
SELECT country_area, count(*) AS units, round(sum(unit_capacity_mw)) AS operating_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/geothermal/geothermal.parquet')
WHERE status = 'operating'
GROUP BY country_area
ORDER BY operating_mw DESC
LIMIT 10;
```

### 2. Units by status and technology

Cross-tabulate GEM's status and technology.

```sql
SELECT status, technology, count(*) AS units
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/geothermal/geothermal.parquet')
GROUP BY ALL
ORDER BY status, units DESC;
```

### 3. Plants rather than units

One row is a unit. Roll up to the plant location with gem_location_id.

```sql
SELECT gem_location_id,
       any_value(project_name) AS project,
       any_value(country_area) AS country,
       count(*) AS units,
       sum(unit_capacity_mw) AS total_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/geothermal/geothermal.parquet')
WHERE status = 'operating'
GROUP BY gem_location_id
ORDER BY total_mw DESC
LIMIT 10;
```

### 4. Bounding-box filter with the bbox covering column (East African Rift)

Filter on the bbox covering column so DuckDB can skip row groups, with no spatial extension needed.

```sql
SELECT project_name, unit_name, status, unit_capacity_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/geothermal/geothermal.parquet')
WHERE bbox.xmin > 33 AND bbox.xmax < 42
  AND bbox.ymin > -4 AND bbox.ymax < 5
ORDER BY unit_capacity_mw DESC NULLS LAST
LIMIT 10;
```

### 5. Units planned for 2027 or later, by technology

start_era buckets the actual or planned start year for styling and quick filtering.

```sql
SELECT technology, country_area, start_year, unit_capacity_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/geothermal/geothermal.parquet')
WHERE start_era = '2027 or later'
ORDER BY unit_capacity_mw DESC NULLS LAST
LIMIT 15;
```

### 6. Units within 200 km of a point (needs spatial)

Great-circle distance query using the spatial extension.

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT project_name, unit_name, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(-155.3, 19.4)) / 1000) AS km_from_point
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/geothermal/geothermal.parquet')
WHERE bbox.xmin BETWEEN -158 AND -153 AND bbox.ymin BETWEEN 17 AND 22
  AND ST_Distance_Sphere(geometry, ST_Point(-155.3, 19.4)) < 200000
ORDER BY km_from_point
LIMIT 10;
```

## Map styles

See `catalog/geothermal/styles/`: one MapLibre style per question (status, technology, capacity, commissioning
era). Each points at `pmtiles://../geothermal.pmtiles`. The tiles keep every point at every zoom (no thinning,
835 units total) and carry only these attributes: project_name, unit_name, country_area, status, technology, unit_capacity_mw, start_year, start_era, location_accuracy, gem_location_id, gem_unit_id.

## How this was built

`tools/collections/build_geothermal.py` reads the `Data` sheet of `Geothermal-Power-Tracker-March-2026-Final.xlsx` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, builds point geometry, sorts by
Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
tylertoo tiles geothermal.parquet geothermal.pmtiles --layer-name geothermal --max-zoom auto:12 --no-density-drop --point-thinning 0 --sort-key unit_capacity_mw --sort-direction desc --feature-order unit_capacity_mw:desc --name "GEM geothermal power units" --description "Global Geothermal Power Tracker, March 2026 release, one point per geothermal power unit" --attribution "© Global Energy Monitor, CC BY 4.0" --spill-dir <tmp dir> --memory-limit 700MB -f --include-property project_name --include-property unit_name --include-property country_area --include-property status --include-property technology --include-property unit_capacity_mw --include-property start_year --include-property start_era --include-property location_accuracy --include-property gem_location_id --include-property gem_unit_id
```

Tiles span z0 to z10, with no point thinning: at 835 units the full set renders
at every zoom. Rows dropped for missing or invalid coordinates: 0.
Release mirrored: March 2026 (GEM file created 2026-03-01). License CC BY 4.0, attribution "Global
Energy Monitor".
