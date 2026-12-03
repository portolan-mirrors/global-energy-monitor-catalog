# AGENTS.md: Coal project finance (financier rows), GEM August 2026

Guidance for agents and scripts using the `coal-finance` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[Global Coal Project Finance Tracker](https://globalenergymonitor.org/projects/global-coal-project-finance-tracker/).
Public files: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/coal-finance.parquet` and `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/coal-finance.pmtiles`.

## The broken header in the source sheet

GEM's workbook puts five title rows and a blank row above the real header in the `Data` sheet.
`tools/extract_raw.py` reads row 0 as the header, so the raw parquet under `staging/raw/` has every column
named `Unnamed: N` and typed VARCHAR. The real header is **row index 6** of that raw parquet; real data
starts at **row index 7**. This builder reads the raw parquet, reads row 6 as the header, renames every
column by position, and drops rows 0-6. The raw sheet holds 6,752 rows including the preamble;
6,745 remain after dropping it. Fixed inside `tools/collections/build_coal-finance.py`, never in
`extract_raw.py`, which other collections depend on. If a future release moves the header, re-check this
before trusting the output.

## What a row is

One row per **financier, per transaction, per unit**: a unit financed by three lenders in two transactions
has up to six rows. There are 6,745 rows, 2,848 distinct units (`gem_unit_phase_id`)
and 1,283 distinct plants (`gem_location_id`). GEM's own scope note, quoted verbatim from the
About sheet:

> The Global Coal Project Finance Tracker (GCPFT) is a dataset of financial transactions to coal-fired power stations since January 2010 and currently proposed coal projects. This dataset only includes funding specifically earmarked for coal-fired power projects and does not include general corporate financing, such as loans given to companies operating in the coal-fired power sector. The database also excludes funding for Chinese coal-fired power stations due to a lack of public information. The coal plant data in this dataset is derived from GEM's Global Coal Plant Tracker (July 2026 update). Blanks in the finance data indicate data points that cannot be found or verified.

## Geometry

Geometry is a Point in OGC:CRS84 (longitude, latitude), built from GEM's own Latitude and Longitude on this
sheet (joined in by GEM from its Global Coal Plant Tracker). Those two columns are not kept in the file.

**6 of 6,745 rows have NULL `geometry` and NULL `bbox`.** GEM's cell for
Latitude or Longitude on these rows is text or blank instead of a number: approximate/(blank) 3, unknown/unknown 3.
Plant status of the null-geometry rows: announced 3, pre-construction 3. They are kept, with GEM's original
cell in `latitude_text` or `longitude_text`, so `table:row_count` matches GEM's own 6,745-row
sheet; the PMTiles carry only the 6,739 rows that have a point (tylertoo skips a null
geometry with a warning). GeoParquet 1.1, gpio and tylertoo all accept null-geometry rows. Rows dropped for
missing or invalid coordinates: **0** (none; the 6 null-geometry rows above are kept, not
dropped).

## Join keys

- `gem_unit_phase_id` (GEM `GEM unit/phase ID`) is the join key to
  [**power-plants**](../../energy-transition/power-plants/README.md)' `gem_unit_phase_id`.
  Matched 99.8% (2,843 of
  2,848 distinct IDs) at build time (recipe 3
  below runs the join). The unmatched handful share a `gem_location_id` that mostly does exist in
  power-plants, so they are specific units missing from power-plants' snapshot rather than a different ID
  scheme; GEM's About sheet says this tracker's plant data comes from the Global Coal Plant Tracker, July
  2026 update, one release behind the September 2026 Global Integrated Power Tracker that power-plants
  mirrors, which is the likely reason a few units differ.
- `gem_location_id` identifies the plant and repeats across every unit, financier and transaction of it.
- `owner_gem_entity_id` and `parent_gem_entity_id` hold one company ID of the form `E100000120023`, with the
  ownership share in square brackets, matching the [Global Energy Ownership
  Tracker](../energy-ownership/README.md)'s `Entity ID`.

## Quirks that give silently wrong answers

- **Three money columns are plant- or transaction-level totals that GEM repeats on every row they cover.**
  `total_closed_financing_at_plant_all_financiers_all_transactions` repeats across every row of the plant;
  `this_financier_s_total_financing_per_transaction` repeats across every unit row of the same multi-unit
  transaction. Summing either across rows double counts. `this_financier_s_unit_share_per_transaction` is
  the one column built to divide across a transaction's unit rows, so summing it per unit (recipe 4) is safe.
  All three keep non-numeric text ("Unknown") in a companion `_text` column.
- **Case-duplicate categories.** This release has duplicate spellings differing only in letter case:
  `status` ("Pre-construction" vs "pre-construction"; 4 rows capitalized),
  `financing_status` ("unknown" vs "Unknown"; 3 rows lowercase, all 3 for
  one unnamed Siberian plant that also has no usable coordinates, so they are among the null-geometry rows
  above), and `type_of_finance` (47 rows this release differ from their
  normalized spelling: "bond", "equity", "reFinancing loan", "reFinancing bond" and "unknown"). The published
  columns keep GEM's spelling exactly. `status_norm`, `financing_status_norm` and `type_of_finance_norm` map
  every spelling to whichever variant has more rows this release, computed at build time, and are what the
  map styles use. Other columns (`repaid`, `domestic_international`, `financier_public_or_private`,
  `financier_type`, `insurance`, `equity_partnership`) show the same "Unknown"/"unknown" pattern but are not
  normalized here; group them yourself with `lower(trim(...))` if you need one class.
- **One garbled row in combustion technology.** A single row's `combustion_technology` value is several
  tab-separated fields pasted into one cell. `combustion_technology_norm` keeps only the text before the
  first tab, then case-normalizes, so it reads as a plain `subcritical` row like the rest.
- **Close Date mixes date formats.** Some rows use `DD/MM/YYYY`, others a full timestamp. Kept as text,
  not parsed, since the format is not consistent enough to cast safely.
- **Status counts.** operating 4,650, cancelled 902, construction 353, pre-permit 242, announced 194, permitted 146, shelved 118, retired 90, mothballed 37, pre-construction 13.
- **Nulls mean "not found", by GEM's own words.** Quoted verbatim from the About sheet:

  > Blanks in the finance data indicate data points that cannot be found or verified.
- **China is out of scope.** The tracker excludes Chinese coal-fired power stations for lack of public data;
  do not read a low China count as GEM finding no Chinese coal financing.
- **Financing status and type of finance.** Closed 4,293, Unknown 1,318, None 510, Financing 340, Stopped 284. Top finance types:
  Loan 3,573, Unknown 1,875, Equity 859, Refinancing loan 270, Bond 115, Insurance 20, Refinancing bond 13, Grant 8, Retirement refinancing loan 5, TBD 4, None 3.
- **Combustion technology.** subcritical 3,078, supercritical 1,654, unknown 1,105, ultra-supercritical 837, IGCC 59, unknown/CCS 6, None 3, subcritical/CCS 2, supercritical/CCS 1.

## Columns

All 82 columns, with types and descriptions, are in `table:columns` of
[collection.json](collection.json). GEM's About sheet carries no per-column data dictionary for this release
(unlike some other trackers), so descriptions are written from the column name and GEM's project
description. Columns whose description begins with `Derived.` are not GEM's: `status_norm`,
`financing_status_norm`, `type_of_finance_norm`, `combustion_technology_norm`, `geometry` and `bbox`.
`latitude_text` and `longitude_text` are not derived; they hold GEM's own Latitude/Longitude cell verbatim,
present only for the 6 rows where that cell is not a usable coordinate.

## Tested DuckDB queries

### 1. Rows by plant status and financing status

```sql
SELECT status_norm, financing_status_norm, count(*) AS rows
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/coal-finance.parquet')
GROUP BY ALL
ORDER BY status_norm, rows DESC;
```

### 2. Closed financing by type of finance

```sql
SELECT type_of_finance_norm, count(*) AS rows,
       count(DISTINCT gem_unit_phase_id) AS units
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/coal-finance.parquet')
WHERE financing_status_norm = 'Closed'
GROUP BY type_of_finance_norm
ORDER BY rows DESC;
```

### 3. Join finance rows to plant attributes in power-plants

`gem_unit_phase_id` is the shared join key; it matched 99.8% of distinct IDs in this release
(see the quirks section below for what the rest represents).

```sql
SELECT f.plant_name, f.financier, f.type_of_finance_norm,
       f.this_financier_s_unit_share_per_transaction AS unit_share_usd,
       p.status AS power_plants_status, p.technology, p.owner_s
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/coal-finance.parquet') f
JOIN read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/energy-transition/power-plants/power-plants.parquet') p
  ON f.gem_unit_phase_id = p.gem_unit_phase_id
WHERE f.financing_status_norm = 'Closed'
ORDER BY unit_share_usd DESC NULLS LAST
LIMIT 10;
```

### 4. Per-unit financing summed correctly (no double counting)

```sql
SELECT gem_unit_phase_id, any_value(plant_name) AS plant, any_value(country_area) AS country,
       count(*) AS financier_rows,
       round(sum(this_financier_s_unit_share_per_transaction)) AS total_unit_share_usd
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/coal-finance.parquet')
GROUP BY gem_unit_phase_id
ORDER BY total_unit_share_usd DESC NULLS LAST
LIMIT 10;
```

### 5. Combustion technology of financed units, by country

```sql
SELECT country_area, combustion_technology_norm, count(DISTINCT gem_unit_phase_id) AS units
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/coal-finance.parquet')
GROUP BY ALL
ORDER BY country_area, units DESC;
```

### 6. Bounding-box filter with the bbox covering column (South Asia)

```sql
SELECT plant_name, unit_name, status_norm, this_financier_s_unit_share_per_transaction
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/coal-finance.parquet')
WHERE bbox.xmin > 68 AND bbox.xmax < 92
  AND bbox.ymin > 6 AND bbox.ymax < 36
ORDER BY this_financier_s_unit_share_per_transaction DESC NULLS LAST
LIMIT 10;
```

### 7. Units within 200 km of a point (needs spatial)

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT plant_name, unit_name, status_norm, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(107.0, 16.0)) / 1000) AS km_from_point
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/coal-finance.parquet')
WHERE bbox.xmin BETWEEN 95 AND 120 AND bbox.ymin BETWEEN 5 AND 25
  AND ST_Distance_Sphere(geometry, ST_Point(107.0, 16.0)) < 200000
ORDER BY km_from_point
LIMIT 10;
```

### 8. Rows GEM tracks without a usable coordinate

These rows are kept with NULL `geometry` and `bbox`, so they appear in this query and in the GeoParquet but
not in the PMTiles.

```sql
SELECT plant_name, financier, status_norm, latitude_text, longitude_text
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/coal-finance.parquet')
WHERE geometry IS NULL;
```


## Map styles

See `catalog/coal-finance/styles/`: plant status (default), financing status, type of finance, combustion
technology, and the financier's per-unit share of each transaction as a step ramp. Each points at
`pmtiles://../coal-finance.pmtiles`. The tiles keep every point at every zoom (no thinning) and carry only these
attributes: plant_name, unit_name, country_area, status, status_norm, financing_status, financing_status_norm, type_of_finance, type_of_finance_norm, combustion_technology, combustion_technology_norm, capacity_mw, financier, financier_type, this_financier_s_unit_share_per_transaction, start_year, gem_unit_phase_id, gem_location_id.

## How this was built

`tools/collections/build_coal-finance.py` reads the `Data` sheet of `Global Coal Project Finance Tracker_August 2026_Global Energy Monitor.xlsx` (converted to raw Parquet by
`tools/extract_raw.py`), fixes the header (see above), keeps GEM's values, renames columns with `snake()`,
derives the three case-normalized columns and the combustion-technology fix, builds point geometry, sorts by
Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
tylertoo tiles coal-finance.parquet coal-finance.pmtiles --layer-name coal-finance --max-zoom auto:10 --no-density-drop --point-thinning 0 --sort-key capacity_mw --sort-direction desc --feature-order capacity_mw:desc --name "GEM coal project finance (financier rows)" --description "Global Coal Project Finance Tracker, August 2026 release, one point per financier/transaction/unit row" --attribution "© Global Energy Monitor, CC BY 4.0" --spill-dir <tmp dir> --memory-limit 700MB -f --include-property plant_name --include-property unit_name --include-property country_area --include-property status --include-property status_norm --include-property financing_status --include-property financing_status_norm --include-property type_of_finance --include-property type_of_finance_norm --include-property combustion_technology --include-property combustion_technology_norm --include-property capacity_mw --include-property financier --include-property financier_type --include-property this_financier_s_unit_share_per_transaction --include-property start_year --include-property gem_unit_phase_id --include-property gem_location_id
```

Tiles span z0 to z7; tylertoo reads all 6,745 rows and tiles the
6,739 that have a point, skipping the 6 null-geometry rows with a warning.
Rows dropped for missing or invalid coordinates: **0** (see Geometry above; every row is kept).
Release mirrored: August 2026 (GEM file created 2026-08-01). License CC BY 4.0, attribution "Global Energy
Monitor", quoted verbatim from the About sheet:

> Distributed under a Creative Commons Attribution 4.0 International License.
