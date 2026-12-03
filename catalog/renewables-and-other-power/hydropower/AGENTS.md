# AGENTS.md: Hydropower projects (units), GEM March 2026

Guidance for agents and scripts using the `hydropower` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[Global Hydropower Tracker](https://globalenergymonitor.org/projects/global-hydropower-tracker/).
Public files: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/hydropower.parquet` and `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/hydropower.pmtiles`.

## What a row is

One row per **unit** of a hydropower project: 6,772 rows at 6,709 distinct
`gem_location_id`. A project with several units (phases, powerhouses) has several rows, often at the same
point (62 locations have more than one unit). Count projects with
`count(DISTINCT gem_location_id)`, and never sum `capacity_mw` across rows and call it a project total without
grouping (recipe 5).

## The other sheet: why Below_Threshold is not published

The source workbook has a second sheet, `Below_Threshold`: 251 rows, with the same columns and
its own Latitude/Longitude, covering projects from 10 to 29 MW. GEM's
own release notes state a capacity cut-off of 30 MW for this sheet (`Data`) and 10 MW for `Below_Threshold`,
so the two sheets are deliberately separate capacity bands, not a single population split at random. Merging
them into one layer would hide that distinction without adding a reliable way to tell the bands apart after
the merge (both sheets use the same columns and ID scheme), so only `Data` is published.

## Join keys

- `gem_unit_id` (GEM `GEM unit ID`) is unique per row here.
- `gem_location_id` (GEM `GEM location ID`) identifies the whole project and repeats across its units
  (62 locations do). It is the same ID GEM uses across its other trackers and the Global
  Energy Ownership Tracker's asset sheets. It joins this collection to
  [power plants](../../energy-transition/power-plants/README.md), which carries this same hydropower capacity
  merged with every other fuel GEM tracks, and to
  [energy ownership](../../finance-and-corporates/energy-ownership/README.md) for owner and parent-company
  detail beyond the free-text `owner` column here.
- `wiki_url` is the unit's GEM.wiki page.

## Inclusion threshold: tracker page vs. this release's workbook

GEM's public [tracker page](https://globalenergymonitor.org/projects/global-hydropower-tracker/) states no minimum capacity threshold for the Global
Hydropower Tracker, unlike the Global Wind Power Tracker (10 MW+) and Global Solar Power Tracker (1 MW+)
pages. That is a statement about the tracker's public web page, not about this release's workbook: the
workbook's own release notes, quoted above in "The other sheet", do split `Data` from `Below_Threshold` at
specific MW cutoffs. Do not read "no threshold stated on the tracker page" as "this file has no size floor."

## Quirks that give silently wrong answers

- **Binational projects split capacity across two columns.** 72 rows have `binational` =
  'Yes'; for these, `country_area_1_capacity_mw` and `country_area_2_capacity_mw` hold each country's share
  and `country_area_2` names the second country. For the remaining rows `country_area_2` is null and
  `country_area_2_capacity_mw` is 0, not null. `capacity_mw` is always the project total, in both cases.
- **Technology type mixes pure and combined classes.** Values this release: conventional storage 3,312, run-of-river 1,581, pumped storage 1,044, unknown 699, conventional and run-of-river 116, conventional and pumped storage 20.
  `conventional and pumped storage` and `conventional and run-of-river` combine two of the pure types on the
  same project; match pumped storage with `technology_type LIKE '%pumped storage%'`, not `=`, to catch all
  1,064 pumped-storage units (recipe 3).
- **Status vocabulary** (GEM's definitions are in the `status` column description): operating 4,746, pre-construction 604, announced 528, construction 345, shelved - inferred 2 y 170, cancelled - inferred 4 y 167, cancelled 92, shelved 84, mothballed 23, retired 13.
  GEM infers `shelved - inferred 2 y` after 2 years and `cancelled - inferred 4 y` after 4 years without
  updates. Cancelled, shelved and retired units are in the file, so filter on `status` before totalling
  capacity. Reference sum this release: operating capacity 1,275,000 MW.
- **Location accuracy**: `location_accuracy` values in this release: `approximate`, `exact`
  (4,942 exact, 1,830 approximate).
- **Start year is often missing.** 1,549 of 6,772 rows have no `start_year`
  (range 1896-2045 where present); GEM does not give a start year for every
  cancelled or shelved unit. `start_era` buckets it for styling and mixes realised and planned starts.
  `retired_year` is set for 14 rows only.
- **Owner/operator are free text**, not GEM entity IDs; 5,899 rows have an `owner` value,
  with a `[X%]` share where GEM gives one. There is no `owner GEM entity ID` column on this sheet, so joining
  to the Global Energy Ownership Tracker by owner name only is name-matching, not an ID join.
- **`complex` groups related but physically distinct plants**: 411 rows carry a complex
  name; GEM's own note says it links projects that are geographically separate or differently owned, so do
  not treat a shared `complex` value as one plant.
- **Research dates.** `date_last_researched` runs 2022-04-20 to 2026-03-03;
  units are researched at different times.

## Columns

All 40 columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). The only column not GEM's own is `start_era` (and `geometry`, `bbox`,
both marked `Derived.`).

## Tested DuckDB queries
### 1. Operating capacity by country

Sum nameplate capacity of operating projects by country.

```sql
SELECT country_area_1, count(*) AS projects, round(sum(capacity_mw)) AS operating_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/hydropower.parquet')
WHERE status = 'operating'
GROUP BY country_area_1
ORDER BY operating_mw DESC
LIMIT 10;
```

### 2. Projects by status and technology

Cross-tabulate GEM's status and technology type.

```sql
SELECT status, technology_type, count(*) AS projects
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/hydropower.parquet')
GROUP BY ALL
ORDER BY status, projects DESC;
```

### 3. Pumped storage capacity under construction or planned

Technology type holds two combined classes ('conventional and pumped storage'), so match with LIKE, not equality, to include them.

```sql
SELECT country_area_1, project_name, status, capacity_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/hydropower.parquet')
WHERE technology_type LIKE '%pumped storage%' AND status IN ('construction', 'pre-construction', 'announced')
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;
```

### 4. Binational projects with their two countries and shares

Binational = 'Yes' projects carry both Country/Area columns and a capacity split.

```sql
SELECT project_name, country_area_1, country_area_1_capacity_mw, country_area_2, country_area_2_capacity_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/hydropower.parquet')
WHERE binational = 'Yes'
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;
```

### 5. Projects rolled up by location (multi-unit projects)

One row is a unit. Roll up to the project location with gem_location_id.

```sql
SELECT gem_location_id,
       any_value(project_name) AS project,
       any_value(country_area_1) AS country,
       count(*) AS units,
       sum(capacity_mw) AS total_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/hydropower.parquet')
WHERE status = 'operating'
GROUP BY gem_location_id
ORDER BY total_mw DESC
LIMIT 10;
```

### 6. Bounding-box filter with the bbox covering column (Mekong basin)

Filter on the bbox covering column so DuckDB can skip row groups, with no spatial extension needed.

```sql
SELECT project_name, country_area_1, status, capacity_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/hydropower.parquet')
WHERE bbox.xmin > 97 AND bbox.xmax < 107
  AND bbox.ymin > 10 AND bbox.ymax < 23
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;
```

### 7. Projects within 100 km of a point (needs spatial)

Great-circle distance query using the spatial extension.

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT project_name, status, country_area_1,
       round(ST_Distance_Sphere(geometry, ST_Point(85.3, 27.7)) / 1000) AS km_from_point
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/hydropower/hydropower.parquet')
WHERE bbox.xmin BETWEEN 84 AND 87 AND bbox.ymin BETWEEN 26 AND 29
  AND ST_Distance_Sphere(geometry, ST_Point(85.3, 27.7)) < 100000
ORDER BY km_from_point
LIMIT 10;
```

## Map styles

See `catalog/hydropower/styles/`: one MapLibre style per question (status, technology type, binational, capacity
and commissioning era). Each points at `pmtiles://../hydropower.pmtiles`. The tiles keep every point at every zoom
(no thinning) and carry only these attributes: project_name, country_area_1, country_area_2, status, technology_type, binational, capacity_mw, start_year, start_era, location_accuracy, complex, gem_location_id, gem_unit_id, river_watercourse, wiki_url.

## How this was built

`tools/collections/build_hydropower.py` reads the `Data` sheet of `Global-Hydropower-Tracker-March-2026.xlsx` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, builds point geometry, sorts by
Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
tylertoo tiles hydropower.parquet hydropower.pmtiles --layer-name hydropower --max-zoom auto:10 --no-density-drop --point-thinning 0 --sort-key capacity_mw --sort-direction desc --feature-order capacity_mw:desc --name "GEM hydropower projects (units)" --description "Global Hydropower Tracker, March 2026 release, one point per hydropower unit" --attribution "© Global Energy Monitor, CC BY 4.0" --spill-dir <tmp dir> --memory-limit 700MB -f --include-property project_name --include-property country_area_1 --include-property country_area_2 --include-property status --include-property technology_type --include-property binational --include-property capacity_mw --include-property start_year --include-property start_era --include-property location_accuracy --include-property complex --include-property gem_location_id --include-property gem_unit_id --include-property river_watercourse --include-property wiki_url
```

Tiles span z0 to z6. Rows dropped for missing or invalid coordinates: 0.
Release mirrored: March 2026 (GEM file created 2026-03-01). License CC BY 4.0, attribution "Global Energy
Monitor".
