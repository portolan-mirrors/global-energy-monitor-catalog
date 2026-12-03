# AGENTS.md: Chemical plants, GEM November 2026

Guidance for agents and scripts using the `chemical-plants` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[Global Chemicals Tracker](https://globalenergymonitor.org/projects/global-chemicals-tracker/).
Public files: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/chemical-plants.parquet` and `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/chemical-plants.pmtiles`.

## What a row is

One row per **plant**: 1,320 rows in 97 countries and areas, from the
`Plant_Data` sheet. GEM tracks eight chemicals here: ethylene, propylene and butadiene ("olefins"),
benzene, toluene and xylene ("aromatics"), methanol, and ammonia. `gem_plant_id` is unique per row.
Geometry is a Point in OGC:CRS84 (longitude, latitude).

## Coordinates: parsed from one text column

GEM gives one `Coordinates` column, a `"lat, lon"` string (for example `"36.871878, 7.764556"`), not
separate latitude and longitude columns. This builder splits it on the comma and casts each half to a
double, publishing `latitude` and `longitude` as plain numeric columns alongside the point geometry. The
original `Coordinates` text is dropped. Every row is checked: a row whose `Coordinates` is missing, not
splittable, or casts to a value outside -90..90 / -180..180 is dropped from the file and counted, never
silently kept with a bad point. This release: 1,320 rows in the sheet,
**0 dropped** for a missing, unparseable, or out-of-range coordinate.

## The companion sheet: how product group and capacity are rolled up

GEM's capacity data lives in a second sheet, `Chemical_Capacities`, not in `Plant_Data`: 2,475
rows for the same 1,320 plants, one row per plant per chemical per development stage, because a
plant can produce more than one of the eight tracked chemicals, and can have separate operating and
developing capacity for the same chemical. It has no coordinates and no 1:1 relationship to `Plant_Data`'s
rows, so it cannot be a second map layer or simply appended as columns. Instead, this builder aggregates
it by `GEM Plant ID` into:

- `primary_product_group`: the plant's single Product Group (`ammonia`, `methanol`, `olefins`,
  `aromatics`) when every one of its Chemical_Capacities rows agrees, otherwise `mixed`
  (344 plants). Counts this release: ammonia 469, mixed 344, olefins 219, methanol 194, aromatics 94.
- `product_groups`: every distinct Product Group the plant has, semicolon-joined and sorted, for the
  344 mixed plants that need more than one value.
- `n_chemical_products` (498 plants have more than 1): count of distinct specific
  chemicals (GEM's `Product` column) tracked for the plant, any status.
- `total_capacity_ttpa`: sum of `Capacity (ttpa)` across every one of the plant's rows, any status.
- `operating_capacity_ttpa`: the same sum, restricted to rows whose `Capacity Status` is `operating`.

Chemical_Capacities' own per-product, per-status granularity (for example a plant's separate operating
and developing capacity for the same chemical, or its planned start date for new capacity) is not
republished row-for-row here. Only these five aggregates are. Query GEM's workbook directly if you need
that detail.

## Join keys

- `gem_plant_id` (GEM `GEM Plant ID`, e.g. `P100000140001`) is unique per row here, and is the join key
  into the Global Energy Ownership Tracker's `Asset_Ownership` sheet under `Asset Type = 'Chemicals'`.
- `owner_gem_entity_id` and `parent_gem_entity_id` hold company IDs of the form `E100002018329` in GEM's
  Global Energy Ownership Tracker. A cell can hold several IDs separated by `;`, with the share in
  brackets, so split before joining (1,320 of 1,320 rows have owner IDs).
  See the [energy-ownership collection](../../finance-and-corporates/energy-ownership/README.md).
- `sfi_id` cross-references the Spatial Finance Initiative's Global Ethylene Production Database. Only
  225 of 1,320 plants have one, since that database covers ethylene only.
- `gem_wiki_page` is the plant's GEM.wiki page.
- No GEM ID links this collection to [iron and steel plants](../iron-steel-plants/README.md),
  [cement plants](../cement-plants/README.md) or [iron ore mines](../iron-ore-mines/README.md);
  cross-reference by country and company name only. For energy and feedstock use at these plants, see
  [power plants](../../energy-transition/power-plants/README.md).

## Quirks that give silently wrong answers

- **A null capacity does not mean zero.** GEM leaves `Capacity (ttpa)` blank in `Chemical_Capacities`
  when a chemical is known to be produced but the tonnage could not be found. This mirror's
  `total_capacity_ttpa` sum inherits that caveat (null for 155 plants, quartiles
  300/660/1300 ttpa where known). Unlike several sibling GEM trackers, this release's
  capacity column has no literal "unknown" text sentinel mixed in. The raw column is purely numeric,
  so this mirror publishes it as a plain float with no companion text column.
- **Totals mix every development stage.** `total_capacity_ttpa` sums operating, announced, construction,
  developing, mothballed, cancelled, retired and pre-retirement rows together. Use
  `operating_capacity_ttpa` (491 plants null) or filter `operating_status = 'operating'`
  before totalling built capacity. Reference sum this release: operating capacity
  783,455.0 ttpa.
- **Status vocabulary** (GEM's own definitions, from the About sheet): operating 922, announced 226, construction 117, mothballed 24, retired 14, operating pre-retirement 8, cancelled 7, mothballed pre-retirement 2.
  `operating_status` reflects "the most recent verifiable status", including in active conflict zones.
  Cancelled, retired and mothballed plants are in the file, so filter before totalling.
- **CCS/CCUS, Electrified Process Heat, Low-Carbon Hydrogen Feedstock or Fuel and Bio- or Waste-Based
  Feedstock or Fuel are three-state text** (`no`/`developing`/`yes`), not boolean flags. Counts this
  release for `ccs_ccus`: no 1,242, developing 68, yes 10.
- **`Date | Year` columns carry a text sentinel.** `announced_date_year`, `construction_date_year`,
  `start_date_year`, `pre_retirement_announcement_date_year`, `mothballed_date_year` and
  `retired_date_year` are integers, but GEM writes the literal text `not found` where it could not
  determine the year. Those rows get a `*_text` companion column (e.g. `start_date_year_text`) holding
  that text instead of a number, never a guessed year. A `null` in the plain column with no `*_text`
  sibling value for that row means the date does not apply (GEM's own "N/A"), not "not found".
- **`Feedstock` and `Primary Products` are free-text lists**, semicolon-joined where a plant uses or
  makes more than one (not split into separate columns here).
- **Plant age can be large and is sometimes 0.** `plant_age_years` runs up to
  161 years in this release. Very old plants, for
  example legacy ammonia or soda works, are real. `plant_age_years_reason_empty` explains why it is
  blank for a given row when it is.

## Columns

All 59 columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`latitude`, `longitude`, `primary_product_group`, `product_groups`, `n_chemical_products`,
`total_capacity_ttpa`, `operating_capacity_ttpa`, `geometry` and `bbox`.

## Tested DuckDB queries
### 1. Plants by operating status and type

Cross-tabulate GEM's operating status and plant type.

```sql
SELECT operating_status, plant_type, count(*) AS plants
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/chemical-plants.parquet')
GROUP BY ALL
ORDER BY operating_status, plants DESC;
```

### 2. Operating capacity by country, for one product group

Sum operating_capacity_ttpa for ammonia plants, by country. Swap the product group to ask the same question for methanol, olefins or aromatics.

```sql
SELECT country_area, count(*) AS plants, round(sum(operating_capacity_ttpa)) AS operating_ttpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/chemical-plants.parquet')
WHERE primary_product_group = 'ammonia' AND operating_status = 'operating'
GROUP BY country_area
ORDER BY operating_ttpa DESC NULLS LAST
LIMIT 10;
```

### 3. Plants with carbon capture, operating or developing

CCS/CCUS is 'no', 'developing' or 'yes'. This excludes 'no'.

```sql
SELECT plant_name_english, country_area, ccs_ccus, plant_type, feedstock
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/chemical-plants.parquet')
WHERE ccs_ccus <> 'no'
ORDER BY ccs_ccus DESC, country_area
LIMIT 15;
```

### 4. Plants making more than one product group

primary_product_group is 'mixed' when a plant's Chemical_Capacities rows span more than one of GEM's four groups. product_groups lists which ones.

```sql
SELECT plant_name_english, country_area, product_groups, n_chemical_products, total_capacity_ttpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/chemical-plants.parquet')
WHERE primary_product_group = 'mixed'
ORDER BY total_capacity_ttpa DESC NULLS LAST
LIMIT 10;
```

### 5. Bounding-box filter with the bbox covering column (US Gulf Coast)

Filter on the bbox covering column so DuckDB can skip row groups, with no spatial extension needed.

```sql
SELECT plant_name_english, country_area, operating_status, primary_product_group, total_capacity_ttpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/chemical-plants.parquet')
WHERE bbox.xmin > -98 AND bbox.xmax < -88
  AND bbox.ymin > 27 AND bbox.ymax < 31
ORDER BY total_capacity_ttpa DESC NULLS LAST
LIMIT 10;
```

### 6. Plants within 100 km of a point (needs spatial)

Great-circle distance query using the spatial extension.

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT plant_name_english, country_area, operating_status,
       round(ST_Distance_Sphere(geometry, ST_Point(-95.0, 29.7)) / 1000) AS km_from_houston
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/chemical-plants.parquet')
WHERE bbox.xmin BETWEEN -97 AND -93 AND bbox.ymin BETWEEN 28 AND 31
  AND ST_Distance_Sphere(geometry, ST_Point(-95.0, 29.7)) < 100000
ORDER BY km_from_houston
LIMIT 10;
```

### 7. Join to the Global Energy Ownership Tracker (owner entity IDs)

owner_gem_entity_id can hold several IDs with percentages in brackets, so extract the `E...` IDs first. The Ownership Tracker's `Entity ID` column lives in GEM's separate workbook. This query only splits the IDs.

```sql
SELECT gem_plant_id, plant_name_english,
       regexp_extract_all(owner_gem_entity_id, 'E[0-9]+') AS owner_entity_ids
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/chemical-plants/chemical-plants.parquet')
WHERE owner_gem_entity_id IS NOT NULL AND operating_status = 'operating'
LIMIT 10;
```

## Map styles

See `catalog/chemical-plants/styles/`: one MapLibre style per question (operating status, plant type, CCS/CCUS,
primary product group, and total capacity). Each points at `pmtiles://../chemical-plants.pmtiles`. The palette
(`#30123b #4662d7 #36aaf9 #1ae4b6 #a4fc3c #fabc2a #ef7e32 #a52b19`) is assigned to this collection. A
neutral grey (`#9199a6`) is used only for "no"/no-data baseline classes, not part of that palette.
Tiles keep every point at every zoom (no thinning) and carry only these attributes: plant_name_english, gem_plant_id, country_area, operating_status, plant_type, ccs_ccus, primary_product_group, product_groups, total_capacity_ttpa, operating_capacity_ttpa, feedstock, gem_wiki_page.

## How this was built

`tools/collections/build_chemical-plants.py` reads the `Plant_Data` sheet of `Plant-level-data-Global-Chemicals-Tracker-November-2026-V1.xlsx` (converted to raw Parquet
by `tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, parses `Coordinates` into
`latitude`/`longitude`, rolls up `Chemical_Capacities` by `GEM Plant ID` into the product-group and
capacity columns above, builds point geometry, sorts by Hilbert curve with `gpio sort hilbert --add-bbox`
(GeoParquet 1.1, zstd) and tiles with:

```
tylertoo tiles chemical-plants.parquet chemical-plants.pmtiles --layer-name chemical-plants --max-zoom auto:12 --no-density-drop --point-thinning 0 --sort-key total_capacity_ttpa --sort-direction desc --feature-order total_capacity_ttpa:desc --name "GEM chemical plants" --description "Global Chemicals Tracker, November 2026 release, one point per chemical plant" --attribution "© Global Energy Monitor, CC BY 4.0" --spill-dir <tmp dir> --memory-limit 700MB -f --include-property plant_name_english --include-property gem_plant_id --include-property country_area --include-property operating_status --include-property plant_type --include-property ccs_ccus --include-property primary_product_group --include-property product_groups --include-property total_capacity_ttpa --include-property operating_capacity_ttpa --include-property feedstock --include-property gem_wiki_page
```

Tiles span z0 to z8. Rows dropped for missing, unparseable or out-of-range
coordinates: 0 of 1320.
Release mirrored: November 2026 (GEM file created 2026-11-01). License CC BY 4.0, attribution "Global
Energy Monitor".
