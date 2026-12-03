# AGENTS.md: Coal terminals, GEM December 2024

Guidance for agents and scripts using the `coal-terminals` collection. Every statement is quoted from Global Energy
Monitor's documentation or measured from the data in this release. Source:
[Global Coal Terminals Tracker](https://globalenergymonitor.org/projects/global-coal-terminals-tracker/).
Public files: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/coal-terminals.parquet` and `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/coal-terminals.pmtiles`.

## What a row is

One row per **unit or phase** of a coal terminal of 1 million tonnes capacity or more. There are
521 rows and 468 terminals. 48 terminals have
more than one row, sharing `gem_terminal_id`. `gem_unit_phase_id` is unique per row. Geometry is a Point in
OGC:CRS84 (longitude, latitude), built from GEM's Latitude and Longitude. Those two columns are not kept in
the file.

## Join keys

- `gem_unit_phase_id` (GEM `GEM Unit/Phase ID`) is unique per row here.
- `gem_terminal_id` (GEM `GEM Terminal ID`) identifies the whole terminal and repeats across its rows.
- `wiki_url` is the terminal's GEM.wiki page. `owner`, `parent_port_name` and `coal_source` are free text,
  not GEM entity IDs. This release has no owner GEM entity ID column, unlike several newer trackers, so
  joining to the Global Energy Ownership Tracker by name only is name-matching, not an ID join. This
  catalog's [`energy-ownership`](../../finance-and-corporates/energy-ownership/README.md) collection
  carries that tracker's entity IDs.
- This collection does not join by ID to this catalog's [`coal-mines`](../coal-mines/README.md) or
  [`methane-emitters`](../methane-emitters/README.md) collections; each is a separate GEM tracker with its
  own ID scheme. Coal-fired power plants are not a separate collection here: GEM's Global Coal Plant
  Tracker is mirrored as the coal rows of
  [`power-plants`](../../energy-transition/power-plants/README.md). Project financing for terminals and
  the mines and plants behind them is in
  [`coal-finance`](../../finance-and-corporates/coal-finance/README.md).

## Quirks that give silently wrong answers

- **This is the oldest release in the catalog** (December 2024). Check `tools/check_releases.py` before
  assuming a newer release exists. Do not add release-monitoring logic in this builder.
- **Two rows have no coordinates.** GEM recorded its own sentinel `-` for both Latitude and Longitude for
  2 rows (Prime Coal Terminal, Southern Vietnam Coal Terminal). Following the precedent of gas-pipelines
  and oil-ngl-pipelines, they are **kept** with NULL `geometry` and NULL `bbox` rather than dropped, so the
  row count matches GEM's workbook (521). GeoParquet 1.1 and gpio accept NULL geometry. tylertoo
  skips these rows with a warning, so they are in the GeoParquet but not in the tiles.
- **Capacity uses a `*` sentinel.** `capacity_mt` is NULL for 69 of 521 rows
  where GEM recorded `*` instead of a number (median 10.0, max 298 Mt where
  reported). Reference sum this release: operating capacity 6,228.6 Mt. No other non-numeric
  text appears in this column, so there is no `capacity_mt_text` companion.
- **Start Year and Retired Year use a `-` sentinel**, the same way. `-` becomes NULL on cast.
  322 of 521 rows have no `start_year`. Only 14
  rows have a `retired_year` (most terminals in this release are not retired).
- **`coal_source` keeps its own `-` sentinel verbatim**, because it is a text column, not cast to a number
  (5 rows). This mirror changes no values in text columns, so `-` reads as a
  literal string there, meaning "not reported" per GEM, not NULL.
- **Terminal type needs normalizing before use as a legend field.** `terminal_type`
  (13 distinct raw values) writes the same combination of Exports, Imports and
  Domestic in different word orders, with a trailing comma, or with a trailing space.
  `terminal_type_combo` splits, trims, dedupes and alphabetically sorts the parts, collapsing this to
  7 normalized values ("Exports" 234, "Imports" 201, "Domestic" 36, "Exports, Imports" 23, "Domestic, Imports" 12, null 8, "Domestic, Exports" 4, "Domestic, Exports, Imports" 3). Use it, not
  `terminal_type`, for grouping or styling.
- **`project_type` is a flag, not a full classification.** The only value in this release is `Expansion`
  (62 rows). NULL means GEM did not flag the row as an expansion, not that GEM confirmed a
  new terminal.
- **Locations are partly approximate**: `location_accuracy` is `Exact` or `Approximate`
  (Exact 483, Approximate 38).
- **Status Definitions are GEM's own**, quoted in full in the `status` column description in
  `table:columns` of [collection.json](collection.json): Proposed, Construction, Shelved, Cancelled,
  Operating, Mothballed, Retired. Cancelled, shelved and retired rows are included, so filter on `status`
  before totalling capacity.

## Columns

All 24 columns, with types and GEM's own definitions where it gives one, are in
`table:columns` of [collection.json](collection.json). Columns whose description begins with `Derived.` are
not GEM's: `terminal_type_combo`, `geometry` and `bbox`.

## Tested DuckDB queries

### 1. Rows by status and product type

```sql
SELECT status, product_type, count(*) AS rows
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/coal-terminals.parquet')
GROUP BY ALL
ORDER BY status, rows DESC;
```

### 2. Operating capacity by country

```sql
SELECT country_area, count(DISTINCT gem_terminal_id) AS terminals,
       round(sum(capacity_mt), 1) AS operating_mt
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/coal-terminals.parquet')
WHERE status = 'Operating'
GROUP BY country_area
ORDER BY operating_mt DESC
LIMIT 10;
```

### 3. Terminal type, normalized

`terminal_type` writes the same mix of flows in different word orders. `terminal_type_combo` collapses
that to one value per combination.

```sql
SELECT terminal_type_combo, count(*) AS rows
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/coal-terminals.parquet')
GROUP BY 1
ORDER BY rows DESC;
```

### 4. Terminals with more than one row, rolled up

```sql
SELECT gem_terminal_id, any_value(coal_terminal_name) AS terminal, any_value(country_area) AS country,
       count(*) AS rows, round(sum(capacity_mt), 1) AS mt_all_rows,
       string_agg(DISTINCT status, ', ') AS statuses
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/coal-terminals.parquet')
GROUP BY gem_terminal_id
HAVING count(*) > 1
ORDER BY mt_all_rows DESC NULLS LAST
LIMIT 10;
```

### 5. The two rows with no coordinates

```sql
SELECT coal_terminal_name, country_area, status
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/coal-terminals.parquet')
WHERE geometry IS NULL;
```

### 6. Bounding-box filter with the bbox covering column (China coast)

```sql
SELECT coal_terminal_name, status, product_type, capacity_mt
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/coal-terminals.parquet')
WHERE bbox.xmin > 110 AND bbox.xmax < 125
  AND bbox.ymin > 20 AND bbox.ymax < 42
ORDER BY capacity_mt DESC NULLS LAST
LIMIT 10;
```

### 7. Terminals within 300 km of a point (needs spatial)

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT coal_terminal_name, status, country_area,
       round(ST_Distance_Sphere(geometry, ST_Point(103.8, 1.3)) / 1000) AS km_from_singapore
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-terminals/coal-terminals.parquet')
WHERE geometry IS NOT NULL
  AND bbox.xmin BETWEEN 95 AND 115 AND bbox.ymin BETWEEN -10 AND 10
  AND ST_Distance_Sphere(geometry, ST_Point(103.8, 1.3)) < 300000
ORDER BY km_from_singapore
LIMIT 10;
```


## Map styles

See `catalog/coal-terminals/styles/`: status (default), terminal type, product type and capacity. Each points at
`pmtiles://../coal-terminals.pmtiles`. The tiles keep every point at every zoom (no thinning, 521 rows) and carry only
these attributes: coal_terminal_name, parent_port_name, gem_terminal_id, gem_unit_phase_id, country_area, status, terminal_type, terminal_type_combo, product_type, capacity_mt, location_accuracy.

## How this was built

`tools/collections/build_coal-terminals.py` reads the `Terminals` sheet of `Global-Coal-Terminals-Tracker-December-2024.xlsx` (converted to raw Parquet by
`tools/extract_raw.py`), casts `Latitude`/`Longitude` and the sentinel-bearing numeric columns with
`try_cast`, renames columns with `snake()`, builds point geometry (NULL where no coordinate exists), sorts
by Hilbert curve with `gpio sort hilbert --add-bbox` (GeoParquet 1.1, zstd) and tiles with:

```
tylertoo tiles coal-terminals.parquet coal-terminals.pmtiles --layer-name coal-terminals --max-zoom auto:12 --no-density-drop --point-thinning 0 --sort-key capacity_mt --sort-direction desc --feature-order capacity_mt:desc --name "GEM coal terminals" --description "Global Coal Terminals Tracker, December 2024 release, one point per coal terminal unit or phase" --attribution "© Global Energy Monitor, CC BY 4.0" --spill-dir <tmp dir> --memory-limit 700MB -f --include-property coal_terminal_name --include-property parent_port_name --include-property gem_terminal_id --include-property gem_unit_phase_id --include-property country_area --include-property status --include-property terminal_type --include-property terminal_type_combo --include-property product_type --include-property capacity_mt --include-property location_accuracy
```

Tiles span z0 to z6. Rows kept with NULL geometry (not dropped):
2. Release mirrored: December 2024 (GEM file created 2024-12-01). License CC BY
4.0, attribution "Global Energy Monitor".
