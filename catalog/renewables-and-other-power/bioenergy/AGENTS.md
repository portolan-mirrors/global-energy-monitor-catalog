# AGENTS.md: Bioenergy power units, GEM September 2026

Guidance for agents and scripts using the `bioenergy` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[Global Bioenergy Power Tracker](https://globalenergymonitor.org/projects/global-bioenergy-power-tracker/).
Public files: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/bioenergy.parquet` and `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/bioenergy.pmtiles`.

## What a row is

One row per **unit** of a bioenergy power project: 4,815 rows at 3,755 distinct
`gem_location_id`. A project with several units has several rows, often at the same point.
766 locations have more than one unit. Count projects with
`count(DISTINCT gem_location_id)`, and never sum `capacity_mw` across rows and call it a project total without
grouping (recipe 4).

## The fuel grouping: fuel_group, not fuel

GEM's `fuel` column holds a comma-separated list of "category: subtype" tokens
(e.g. `bioenergy: paper mill wastes, fossil gas: natural gas`), since GEM's own methodology states units can
cofire bioenergy alongside other fuel types. This release has 196 distinct raw `fuel`
values, far too many for a legend, and 846 rows list more than one token.

`fuel_group` collapses this into 8 classes, built only from the `bioenergy:` subtypes a
row holds (non-bioenergy cofiring tokens, such as `coal:` or `fossil gas:`, never change the group). If a row's
bioenergy subtypes map to exactly one class, that is its `fuel_group`. If they span more than one class, the
row is `mixed bioenergy`. Counts this release: municipal and industrial waste 1,734, agricultural residue 1,351, woody biomass 661, mixed bioenergy 658, black liquor 169, biogas 133, unknown 79, liquid biofuel 30.

The exact subtype-to-class mapping (also in `tools/collections/build_bioenergy.py`, `FUEL_GROUP`):

| GEM fuel subtype | fuel_group |
|---|---|
| bioenergy: wood & other biomass (solids) | woody biomass |
| bioenergy: wood & other biomass (biocoal) | woody biomass |
| bioenergy: wood & other biomass (syngas) | woody biomass |
| bioenergy: agricultural waste (solids) | agricultural residue |
| bioenergy: agricultural waste (unknown) | agricultural residue |
| bioenergy: agricultural waste (syngas) | agricultural residue |
| bioenergy: refuse (municipal and industrial wastes) | municipal and industrial waste |
| bioenergy: refuse (syngas) | municipal and industrial waste |
| bioenergy: agricultural waste (biogas) | biogas |
| bioenergy: refuse (landfill gas) | biogas |
| bioenergy: wastewater and sewage sludge (solids or biogas) | biogas |
| bioenergy: paper mill wastes | black liquor |
| bioenergy: biodiesel | liquid biofuel |
| bioenergy: bio-heavy oil | liquid biofuel |
| bioenergy: ethanol | liquid biofuel |
| bioenergy: unknown | unknown |

```sql
SELECT fuel_group, count(*) AS units
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/bioenergy.parquet')
GROUP BY 1
ORDER BY 2 DESC;
```

## Join keys

- `gem_phase_id` (GEM `GEM phase ID`) is unique per row here.
- `gem_location_id` (GEM `GEM location ID`) identifies the whole project and repeats across its units.
  It is the same ID GEM uses across its other trackers, including
  [power-plants](../../energy-transition/power-plants/README.md) (GEM's Global Integrated Power Tracker), and
  the [Global Energy Ownership Tracker](../../finance-and-corporates/energy-ownership/README.md)'s asset sheets.
- `operator_s_gem_entity_id`, `owner_s_gem_entity_id` and `parent_s_gem_entity_id` hold company IDs of the form
  `E100002004103` in the [Global Energy Ownership Tracker](../../finance-and-corporates/energy-ownership/README.md)
  (its `Entity ID`). A cell can hold several IDs separated by `;`, with the share in brackets, so split before
  joining (3,915 rows have owner IDs).
- `other_ids_location` lists cross-reference IDs from other systems (for example `REPD:`, `ANEEL:`, `ENTSO-E:`).
- `wiki_url` is the unit's GEM.wiki page.

## Quirks that give silently wrong answers

- **196 raw fuel strings; use `fuel_group` for any map or legend.** See the mapping above. `fuel` is kept
  verbatim for reference.
- **Status vocabulary** (lower case): operating 4,111, pre-construction 155, construction 137, cancelled - inferred 4 y 97, announced 91, shelved - inferred 2 y 74, retired 60, mothballed 41, cancelled 30, shelved 19. GEM infers `shelved - inferred 2 y` after
  2 years and `cancelled - inferred 4 y` after 4 years without updates. Cancelled, shelved and retired units
  are in the file, so filter on `status` before totalling capacity. Reference sum this release: operating
  capacity 119,988.0 MW.
- **Location accuracy**: `location_accuracy` values this release: exact 4,103, approximate 712.
- **Start year is often missing.** 917 of 4,815 rows have no `start_year`
  (range 1900-2039 where present); GEM does not give a start year for
  cancelled or shelved units. `start_era` buckets it for styling and mixes realised and planned starts.
- **State ownership is sparse and can exceed 100%.** `soe_status` is null for 3,021 of
  4,815 rows (GEM states no classification); where known, counts are
  Unknown 901, Partial 673, Full 220. `pct_state_ownership` is populated for
  3,914 rows and can read slightly above 100 (max 100.2 this release)
  from rounding of imputed shares. `pct_state_ownership_imputed`, `owner_share_imputed` and
  `parent_share_imputed` hold `Y` where any of the corresponding share rests on an imputed rather than reported
  percentage, and are null otherwise.
- **Conversion units.** `conversion_replacement` is non-null for 103 rows, naming which fossil
  fuel a unit was or will be converted from (`coal to bioenergy conversion` and similar); null means no
  conversion is recorded. `unit_conversion_year` is the year of that conversion where GEM gives one.
- **Owner/operator/parent names are free text**, not GEM entity IDs; the matching `*_gem_entity_id` columns
  carry the IDs.
- **Research dates.** `date_last_researched` runs 2022-08-04 00:00:00 to 2026-09-09 00:00:00; units
  are researched at different times.

## Columns

All 42 columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`fuel_group`, `start_era`, `geometry` and `bbox`.

## Tested DuckDB queries
### 1. Units by fuel group and status

The derived fuel_group column, not the 196-value raw Fuel column, is the legend-ready field.

```sql
SELECT fuel_group, status, count(*) AS units, round(sum(capacity_mw)) AS mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/bioenergy.parquet')
GROUP BY ALL
ORDER BY fuel_group, units DESC;
```

### 2. Operating capacity by country

Sum nameplate capacity of operating units by country.

```sql
SELECT country_area, count(*) AS units, round(sum(capacity_mw)) AS operating_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/bioenergy.parquet')
WHERE status = 'operating'
GROUP BY country_area
ORDER BY operating_mw DESC
LIMIT 10;
```

### 3. Cofired units: raw Fuel value behind each fuel_group

fuel_group collapses the raw, comma-separated Fuel string; this recipe shows a sample of what each group actually contains, including cofired units.

```sql
SELECT fuel_group, fuel, count(*) AS units
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/bioenergy.parquet')
WHERE fuel_group = 'mixed bioenergy'
GROUP BY ALL
ORDER BY units DESC
LIMIT 10;
```

### 4. Plants rather than units

One row is a unit. Roll up to the project location with gem_location_id.

```sql
SELECT gem_location_id,
       any_value(project_name) AS project,
       any_value(country_area) AS country,
       count(*) AS units,
       sum(capacity_mw) AS total_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/bioenergy.parquet')
WHERE status = 'operating'
GROUP BY gem_location_id
ORDER BY total_mw DESC
LIMIT 10;
```

### 5. Bounding-box filter with the bbox covering column (Southeast Asia)

Filter on the bbox covering column so DuckDB can skip row groups, with no spatial extension needed.

```sql
SELECT project_name, unit_name, status, fuel_group, capacity_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/bioenergy.parquet')
WHERE bbox.xmin > 95 AND bbox.xmax < 141
  AND bbox.ymin > -11 AND bbox.ymax < 21
ORDER BY capacity_mw DESC NULLS LAST
LIMIT 10;
```

### 6. Fully state-owned units, by start year

GEM's SOE status classifies the visible ultimate owners.

```sql
SELECT project_name, country_area, start_year, capacity_mw
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/bioenergy.parquet')
WHERE soe_status = 'Full'
ORDER BY start_year DESC NULLS LAST
LIMIT 15;
```

### 7. Units within 100 km of a point (needs spatial)

Great-circle distance query using the spatial extension.

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT project_name, unit_name, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(100.5, 13.75)) / 1000) AS km_from_bangkok
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/renewables-and-other-power/bioenergy/bioenergy.parquet')
WHERE bbox.xmin BETWEEN 98 AND 103 AND bbox.ymin BETWEEN 11 AND 16
  AND ST_Distance_Sphere(geometry, ST_Point(100.5, 13.75)) < 100000
ORDER BY km_from_bangkok
LIMIT 10;
```

## Map styles

See `catalog/bioenergy/styles/`: one MapLibre style per question (fuel group, status, capacity, start year and
state ownership). Each points at `pmtiles://../bioenergy.pmtiles`. The tiles keep every point at every zoom (no
thinning) and carry only these attributes: project_name, unit_name, country_area, status, capacity_mw, fuel_group, start_year, start_era, soe_status, gem_location_id, gem_phase_id.

## How this was built

`tools/collections/build_bioenergy.py` reads the `Data` sheet of `Global Bioenergy Power Tracker (GBPT) - v4.xlsx` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, derives `fuel_group` from `Fuel`
and `start_era` from `Start Year`, builds point geometry, sorts by Hilbert curve with
`gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
tylertoo tiles bioenergy.parquet bioenergy.pmtiles --layer-name bioenergy --max-zoom auto:12 --no-density-drop --point-thinning 0 --sort-key capacity_mw --sort-direction desc --feature-order capacity_mw:desc --name "GEM bioenergy power units" --description "Global Bioenergy Power Tracker, September 2026 release, one point per bioenergy power unit" --attribution "© Global Energy Monitor, CC BY 4.0" --spill-dir <tmp dir> --memory-limit 700MB -f --include-property project_name --include-property unit_name --include-property country_area --include-property status --include-property capacity_mw --include-property fuel_group --include-property start_year --include-property start_era --include-property soe_status --include-property gem_location_id --include-property gem_phase_id
```

Tiles span z0 to z6. Rows dropped for missing or invalid coordinates:
0. Release mirrored: September 2026 (GEM file created 2026-09-01). License CC BY 4.0,
attribution "Global Energy Monitor".
