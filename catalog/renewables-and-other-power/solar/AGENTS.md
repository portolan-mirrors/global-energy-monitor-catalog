# AGENTS.md: Utility-scale solar (phases), GEM February 2026

Guidance for agents and scripts using the `solar` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[Global Solar Power Tracker](https://globalenergymonitor.org/projects/global-solar-power-tracker/).
Public files: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/solar.parquet` and `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/solar.pmtiles`.

## What a row is

One row per **phase** of a utility-scale (1 MW and above) solar project: 103,940 rows at
94,491 distinct `gem_location_id`. A project with several phases has several rows, often at
the same point. Count projects with `count(DISTINCT gem_location_id)`, and never sum `capacity_mw` across
rows and call it a project total without grouping (recipe 4).

## The other sheet: why Distributed_1_MW is not published

The source workbook has a second sheet, `Distributed_1_MW`: 31 rows, one per country, holding
below-1-MW rooftop and distributed solar aggregated at the national level (new in the February 2026 release, for
31 countries and areas). It has no `Latitude`/`Longitude`, no WKT, and no `GEM location ID`
or any other GEM ID column. There is no boundary layer in this catalog to map a country aggregate against,
and no key to join it to this collection's point rows. Publishing it as a second layer would mean a 31-row
table with no geometry and no join key, not a usable map layer, so it is left out. The country totals
(roughly 896,150 MW combined) are visible directly in GEM's own workbook; this mirror only
republishes geometry-bearing, asset-level data.

## Join keys

- `gem_phase_id` (GEM `GEM phase ID`, e.g. `G100002116801`) is unique per row here.
- `gem_location_id` (GEM `GEM location ID`) identifies the whole project and repeats across its phases.
  It is the same ID GEM uses across its other trackers and the Global Energy Ownership Tracker's asset sheets.
  It joins this collection to [power plants](../../energy-transition/power-plants/README.md), which carries
  this same solar capacity merged with every other fuel GEM tracks, and to
  [energy ownership](../../finance-and-corporates/energy-ownership/README.md) for owner and parent-company
  detail beyond the free-text `owner` column here.
- `other_ids_location` and `other_ids_unit_phase` hold comma-separated external IDs from other datasets,
  including the `TZ:` and `WKSL:` prefixes the licensing flags below are derived from.

## Licensing: read this before any commercial use

Global Solar Power Tracker is licensed CC BY 4.0 by Global Energy Monitor, quoted verbatim from this release's About
sheet:

> Copyright © Global Energy Monitor. Distributed under a Creative Commons Attribution 4.0 International License.

GEM also states, quoted verbatim, that some records are sourced in part from two third parties under their
own, more restrictive terms:

> Please note records with a “TZ ID” in the Other IDs (unit/phase) column were partially or fully sourced from the TransitionZero, Solar Asset Mapper, August 2025. 
> Copyright © TransitionZero, Solar Asset Mapper, August 2025. Distributed under a Creative Commons Attribution-Non-Commercial 4.0 International License (CC BY-NC 4.0).

> Records with a WKSL ID in the Other IDs (unit/phase) column were partially or fully sourced from the wiki-solar.org April, 2023 proprietary dataset.

**Every row is kept.** No row is dropped or filtered for this reason. Instead, two derived boolean columns
flag which rows carry a third-party ID, mirroring the approach already used for the solar rows mixed into
`power-plants`:

- `transitionzero_sourced`: 18,763 rows (Other IDs contain `TZ:`).
- `wikisolar_sourced`: 4,854 rows (Other IDs contain `WKSL:`).
- `third_party_source` combines both into one field for map styling: none 81,601, transitionzero 17,485, wikisolar 3,576, both 1,278.

1,278 rows carry both IDs. 81,601 of 103,940 rows carry neither and are GEM's
own research only. Whether the CC BY-NC 4.0 terms or the wiki-solar terms restrict your use is for you to
assess; this mirror only flags the rows, quotes GEM's notices verbatim, and changes no license terms.

```sql
SELECT count(*) AS clean_rows
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/solar.parquet')
WHERE NOT transitionzero_sourced AND NOT wikisolar_sourced;
```

## Quirks that give silently wrong answers

- **Two incompatible capacity conventions.** `capacity_rating` is `MWac`, `MWp/dc` or `unknown`
  (MWac 46,601, unknown 34,071, MWp/dc 23,268); `unknown` is GEM's own value meaning the convention was not stated, not a
  missing row. `capacity_mw` (median 3.9, max 32,000 MW) is comparable in
  magnitude but mixes both conventions; do not treat MWac and MWp/dc figures as the same unit.
- **Status vocabulary** (GEM's definitions are in the `status` column description): operating 81,377, pre-construction 12,715, announced 3,092, construction 2,844, cancelled 1,401, shelved - inferred 2 y 1,118, cancelled - inferred 4 y 859, shelved 470, retired 46, mothballed 18.
  GEM infers `shelved - inferred 2 y` after 2 years and `cancelled - inferred 4 y` after 4 years without
  updates. Cancelled, shelved and retired phases are in the file, so filter on `status` before totalling
  capacity. Reference sum this release: operating capacity 1,267,799.0 MW.
- **Location accuracy has a casing duplicate.** `location_accuracy` values in this release:
  `Approximate`, `approximate`, `exact`. `Approximate` (71 rows) and `approximate`
  (48,592 rows) carry the same meaning but are kept as separate values, since this mirror
  changes no values; group them yourself if you need one approximate class.
- **Flags are 1 or null.** `hydrogen` and `associated_storage` hold integer 1 where GEM flags the phase and
  null otherwise; null is "not flagged", not "no". 489 rows flag hydrogen, 2,144
  flag associated storage.
- **Start year is often missing.** 30,230 of 103,940 rows have no `start_year`
  (range 1983-2045 where present); GEM does not give a start year for
  cancelled or shelved phases. `start_era` buckets it for styling and mixes realised and planned starts.
- **Owner/operator are free text**, not GEM entity IDs; 24,141 rows have an `owner` value.
  There is no `owner GEM entity ID` column on this sheet (unlike several other trackers), so joining to the
  Global Energy Ownership Tracker by owner name only is name-matching, not an ID join.

## Columns

All 36 columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`transitionzero_sourced`, `wikisolar_sourced`, `third_party_source`, `start_era`, `geometry` and `bbox`.

## Tested DuckDB queries
### 1. Operating capacity by country

Sum nameplate capacity of operating phases by country.

```sql
SELECT country_area, count(*) AS phases, round(sum(capacity_mw)) AS operating_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/solar.parquet')
WHERE status = 'operating'
GROUP BY country_area
ORDER BY operating_mw DESC
LIMIT 10;
```

### 2. Phases by status and technology

Cross-tabulate GEM's status and technology type.

```sql
SELECT status, technology_type, count(*) AS phases
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/solar.parquet')
GROUP BY ALL
ORDER BY status, phases DESC;
```

### 3. Exclude TransitionZero and wiki-solar sourced rows

Drop every row GEM flags as partly sourced from the two third-party datasets, using the derived boolean columns, before any commercial use.

```sql
SELECT count(*) AS clean_rows, round(sum(capacity_mw)) AS clean_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/solar.parquet')
WHERE NOT transitionzero_sourced AND NOT wikisolar_sourced;
```

### 4. Plants rather than phases

One row is a phase. Roll up to the project location with gem_location_id.

```sql
SELECT gem_location_id,
       any_value(project_name) AS project,
       any_value(country_area) AS country,
       count(*) AS phases,
       sum(capacity_mw) AS total_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/solar.parquet')
WHERE status = 'operating'
GROUP BY gem_location_id
ORDER BY total_mw DESC
LIMIT 10;
```

### 5. Bounding-box filter with the bbox covering column (California)

Filter on the bbox covering column so DuckDB can skip row groups, with no spatial extension needed.

```sql
SELECT project_name, phase_name, status, capacity_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/solar.parquet')
WHERE bbox.xmin > -124.5 AND bbox.xmax < -114
  AND bbox.ymin > 32.5 AND bbox.ymax < 42
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;
```

### 6. Phases with associated storage, by start year

GEM's Associated Storage flag marks phases with existing or planned co-located storage.

```sql
SELECT project_name, country_area, start_year, capacity_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/solar.parquet')
WHERE associated_storage = 1
ORDER BY start_year DESC NULLS LAST
LIMIT 15;
```

### 7. Units within 100 km of a point (needs spatial)

Great-circle distance query using the spatial extension.

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT project_name, phase_name, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(-115.5, 35.0)) / 1000) AS km_from_point
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/solar/solar.parquet')
WHERE bbox.xmin BETWEEN -118 AND -113 AND bbox.ymin BETWEEN 33 AND 37
  AND ST_Distance_Sphere(geometry, ST_Point(-115.5, 35.0)) < 100000
ORDER BY km_from_point
LIMIT 10;
```

## Map styles

See `catalog/solar/styles/`: one MapLibre style per question (status, capacity, technology type, capacity
rating convention, start year and third-party source). Each points at `pmtiles://../solar.pmtiles`.
Tiles carry only these attributes: project_name, phase_name, country_area, status, capacity_mw, capacity_rating, technology_type, start_year, start_era, third_party_source, gem_location_id, gem_phase_id.

## How this was built

`tools/collections/build_solar.py` reads the `Utility-Scale_1_MW` sheet of `Global-Solar-Power-Tracker-February-2026.xlsx` (converted to raw
Parquet by `tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, derives the licensing
flags from `Other IDs (location)`/`Other IDs (unit/phase)`, builds point geometry, sorts by Hilbert curve with
`gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
tylertoo tiles solar.parquet solar.pmtiles --layer-name solar --max-zoom 10 --drop-rate 1.3 --sort-key capacity_mw --sort-direction desc --feature-order capacity_mw:desc --name "GEM utility-scale solar (phases)" --description "Global Solar Power Tracker, February 2026 release, one point per utility-scale solar phase" --attribution "© Global Energy Monitor, CC BY 4.0" --spill-dir <tmp dir> --memory-limit 700MB -f --include-property project_name --include-property phase_name --include-property country_area --include-property status --include-property capacity_mw --include-property capacity_rating --include-property technology_type --include-property start_year --include-property start_era --include-property third_party_source --include-property gem_location_id --include-property gem_phase_id
```

Tiles span z0 to z10, with `--drop-rate 1.3` and
`--sort-key capacity_mw --sort-direction desc` so the largest phases survive thinning at low zooms, following
the same settings as `power-plants`, the other 100,000-plus-row point collection in this catalog.
Rows dropped for missing or invalid coordinates: 0.
Release mirrored: February 2026 (GEM file created 2026-02-01). License CC BY 4.0, attribution "Global Energy
Monitor", with the TransitionZero and wiki-solar caveats above.
