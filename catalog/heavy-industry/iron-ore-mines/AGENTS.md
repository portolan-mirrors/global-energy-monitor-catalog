# AGENTS.md: Iron ore mines, GEM September 2026

Guidance for agents and scripts using the `iron-ore-mines` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[Global Iron Ore Mines Tracker](https://globalenergymonitor.org/projects/global-iron-ore-mines-tracker/).
Public files: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/iron-ore-mines.parquet` and `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/iron-ore-mines.pmtiles`.

## What a row is

One row per **mine**: 980 rows, 77 countries and areas. Geometry is a Point
in OGC:CRS84 (longitude, latitude). Status counts: operating 701, proposed 174, mothballed 70, retired 22, shelved 6, unknown 6, cancelled 1.

### GEM's status definitions, quoted verbatim

- **Proposed**: A mine is considered “proposed” if it is at any stage of being “under development” (announced, leasing, permitting, construction, etc.).
- **Operating**: A mine is considered “operating” if it is actively extracting iron ore for commercial purposes.
- **Shelved**: A mine is considered “shelved” if there are no updates or evidence of the proposed project developing for more than 2 years.
- **Retired**: A mine is considered "retired" if it is either permanently closed or non-operational for more than one year.
- **Mothballed**: A mine is considered "mothballed" if the mine is not operating, but not officially retired and has operated within the past year.
- **Cancelled**: A mine is considered “cancelled” if the project has been officially cancelled or there are no updates or evidence of the proposed project developing for more than 3 years.

`unknown` (6 rows) is not in GEM's own definitions above; it is GEM's
literal value for a mine whose status could not be determined.

## Quirk 1: coordinates parsed from a single text column

GEM does not give this tracker separate Latitude/Longitude columns. A single `Coordinates` column holds a
`"lat, lon"` text string (for example `"34.422161, 61.106877"`). This mirror splits it into clean numeric
`latitude` and `longitude` columns and builds `geometry` from them; the original `Coordinates` text column
is dropped. Of 980 source rows, **0 failed to parse**
into two numbers in range (rows with no usable coordinate are dropped from the published file, never
silently kept with a bad point). `coordinate_accuracy` values: exact 744, approximate 236.

## Quirk 2: capacity and production mix numbers with the text "unknown"

`design_capacity_ttpa`, `production_2025_ttpa` through `production_2022_ttpa`,
`total_reserves_proven_and_probable_thousand_metric_tonnes` and
`total_resource_inferred_indicated_and_measured_thousand_metric_tonnes` are VARCHAR in GEM's workbook and mix
real numbers with the literal text `unknown` in the same column, plus (for the production columns) true
blank cells. Each is normalised here to a numeric column (both `unknown` and blank become null) plus a
`*_text` companion column that keeps GEM's literal `unknown` text verbatim, so no value is silently dropped
or confused with a true gap. Usable-numeric counts this release: design capacity 754 of
980 (median 2000, max 145,000 ttpa); production
2025 100, 2024 282, 2023 332, 2022 344; total reserves 535;
total resource 595.

```sql
SELECT count(*) FILTER (WHERE design_capacity_ttpa_text = 'unknown') AS gem_says_unknown,
       count(*) FILTER (WHERE design_capacity_ttpa IS NULL AND design_capacity_ttpa_text IS NULL) AS blank_cell
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/iron-ore-mines.parquet');
```

## Join keys

- `gem_asset_id` (GEM `GEM asset ID`, e.g. `P1000001xxxx`) is unique per row here. It is the same ID the
  Global Energy Ownership Tracker's `Asset_Ownership` and `Iron_Mine_Ownership` sheets use under
  `Asset Type = 'Iron Ore Mine'`.
- `owner_gem_entity_id` and `parent_gem_entity_id` hold company IDs of the form `E100002004103` in GEM's
  Global Energy Ownership Tracker (its `Entity ID`). A cell can hold several IDs separated by `;`, with the
  share in brackets, so split before joining (980 rows have owner IDs,
  28 have more than one). See the
  [energy-ownership collection](../../finance-and-corporates/energy-ownership/README.md).
- `gem_wiki_page` is the mine's GEM.wiki page (not a join key, a URL).
- No GEM ID links this collection to [iron and steel plants](../iron-steel-plants/README.md); cross-reference
  by country and company name only, since GEM does not record which mine supplies which plant.

## Other quirks

- **`start_date`/`stop_date` mix granularities.** GEM gives a plain year, a full date, or the literal text
  `unknown` (332 rows read `unknown` in `start_date`); some full dates were read back
  as a midnight timestamp (`YYYY-MM-DD 00:00:00`). Both columns are kept as text, not cast to a date type,
  because the formats mix. `stop_date` is filled on 121 of 980 rows (most
  mines have not stopped).
- **`asset_name_other_language` and `owner_other_language`** hold a name in the mine's or owner's local
  language where GEM recorded one; both are often null.
- **Region** (`region`) is GEM's own WEO region grouping, not a country: Asia Pacific 667, Africa 91, Central & South America 78, Europe 48, Eurasia 46, North America 32, Middle East 18.

## Licensing

All of GEM's data is CC BY 4.0 ([license](https://creativecommons.org/licenses/by/4.0/),
[GEM's license page](https://globalenergymonitor.org/creative-commons-license)). GEM's own About sheet says,
quoted verbatim:

> Copyright © Global Energy Monitor. Global Iron Ore Mines Tracker, September 2026 (V1) release. Distributed under a Creative Commons Attribution 4.0 International License.

## Columns

All 35 columns, with types and GEM's own definitions, are in `table:columns` of
[collection.json](collection.json). Columns whose description begins with `Derived.` are not GEM's:
`latitude`, `longitude`, `geometry` and `bbox`.

## Tested DuckDB queries

### 1. Mines by operating status and design capacity

```sql
SELECT operating_status, count(*) AS mines,
       count(design_capacity_ttpa) AS with_known_capacity,
       round(sum(design_capacity_ttpa), 1) AS design_capacity_ttpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/iron-ore-mines.parquet')
GROUP BY operating_status
ORDER BY mines DESC;
```

### 2. Operating design capacity by country

```sql
SELECT country_area, count(*) AS mines,
       round(sum(design_capacity_ttpa), 1) AS operating_design_capacity_ttpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/iron-ore-mines.parquet')
WHERE operating_status = 'operating'
GROUP BY country_area
ORDER BY operating_design_capacity_ttpa DESC NULLS LAST
LIMIT 10;
```

### 3. Mines in a bounding box (uses the `bbox` covering column)

The Pilbara region of Western Australia.

```sql
SELECT gem_asset_id, asset_name_english, operating_status, design_capacity_ttpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/iron-ore-mines.parquet')
WHERE bbox.xmin >= 116 AND bbox.xmax <= 121
  AND bbox.ymin >= -23 AND bbox.ymax <= -20
ORDER BY design_capacity_ttpa DESC NULLS LAST
LIMIT 10;
```

### 4. Mines with no numeric design capacity, "unknown" vs truly missing

```sql
SELECT count(*) FILTER (WHERE design_capacity_ttpa_text = 'unknown') AS gem_says_unknown,
       count(*) FILTER (WHERE design_capacity_ttpa IS NULL AND design_capacity_ttpa_text IS NULL) AS blank_cell
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/iron-ore-mines.parquet');
```

### 5. Largest mines by total resource, with reserves alongside

```sql
SELECT gem_asset_id, asset_name_english, country_area,
       total_resource_inferred_indicated_and_measured_thousand_metric_tonnes AS resource_kt,
       total_reserves_proven_and_probable_thousand_metric_tonnes AS reserves_kt
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/iron-ore-mines.parquet')
WHERE total_resource_inferred_indicated_and_measured_thousand_metric_tonnes IS NOT NULL
ORDER BY resource_kt DESC
LIMIT 10;
```

### 6. Mines within 100 km of a point (needs spatial)

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT asset_name_english, operating_status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(118.6, -22.6)) / 1000) AS km_from_point
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/iron-ore-mines.parquet')
WHERE bbox.xmin BETWEEN 115 AND 122 AND bbox.ymin BETWEEN -25 AND -19
  AND ST_Distance_Sphere(geometry, ST_Point(118.6, -22.6)) < 100000
ORDER BY km_from_point
LIMIT 10;
```

### 7. Join to the Global Energy Ownership Tracker (owner entity IDs)

`owner_gem_entity_id` can hold several IDs with percentages in brackets, so extract the `E...` IDs first.
The Ownership Tracker's `Entity ID` column lives in GEM's separate workbook; this query only splits the IDs.

```sql
SELECT gem_asset_id, asset_name_english,
       regexp_extract_all(owner_gem_entity_id, 'E[0-9]+') AS owner_entity_ids
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/heavy-industry/iron-ore-mines/iron-ore-mines.parquet')
WHERE owner_gem_entity_id IS NOT NULL AND operating_status = 'operating'
LIMIT 10;
```


## Map styles

See `catalog/iron-ore-mines/styles/`: one MapLibre style per question (operating status, region, design capacity,
coordinate accuracy). Each points at `pmtiles://../iron-ore-mines.pmtiles`. The tiles keep every point at every zoom
(no thinning, 980 rows) and carry only these attributes: gem_asset_id, asset_name_english, country_area, region, operating_status, coordinate_accuracy, design_capacity_ttpa, design_capacity_ttpa_text, owner_english, start_date.

## How this was built

`tools/collections/build_iron-ore-mines.py` reads the `Main_Data` sheet of `Global Iron Ore Mines Tracker - September 2026 - Standard Copy (V1).xlsx` (converted to raw Parquet by
`tools/extract_raw.py`), keeps GEM's values, renames columns with `snake()`, parses `Coordinates` into
`latitude`/`longitude`, builds point geometry, normalises the mixed number/text capacity columns, sorts by
Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
tylertoo tiles iron-ore-mines.parquet iron-ore-mines.pmtiles --layer-name iron-ore-mines --max-zoom auto:12 --no-density-drop --point-thinning 0 --sort-key design_capacity_ttpa --sort-direction desc --feature-order design_capacity_ttpa:desc --name "GEM iron ore mines" --description "Global Iron Ore Mines Tracker, September 2026 release, one point per iron ore mine" --attribution "© Global Energy Monitor, CC BY 4.0" --spill-dir <tmp dir> --memory-limit 700MB -f --include-property gem_asset_id --include-property asset_name_english --include-property country_area --include-property region --include-property operating_status --include-property coordinate_accuracy --include-property design_capacity_ttpa --include-property design_capacity_ttpa_text --include-property owner_english --include-property start_date
```

Tiles span z0 to z8. Rows dropped for a `Coordinates` value that failed to parse:
0.
Release mirrored: September 2026 (GEM file created 2026-09-01). License CC BY 4.0, attribution "Global Energy
Monitor".
