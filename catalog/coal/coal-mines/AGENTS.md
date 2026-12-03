# AGENTS.md: Global Coal Mine Tracker (August 2026)

Guidance for AI agents and automated clients using the `coal-mines` collection.
Every claim here is quoted from GEM or measured from the published files when this
page was built. Public root: https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/

## What a row is

One row is one **mine or mine project phase** from GEM's workbook, not necessarily one mine:
7,138 rows, 6,908 distinct `gem_mine_id`. 5,390 rows come from the
"Non-closed mines" sheet (5,179 distinct mines) and 1,748 from the "Closed mines" sheet; the
derived column `sheet` says which. 200 mines have more than one row on the Non-closed sheet
(for example an operating row and a proposed expansion row of the same mine, 136 mines have both), and
19 mine IDs appear on both sheets. Count mines with `count(DISTINCT gem_mine_id)`.

Rows by `mine_status` (GEM's `status`, with `Closed` for every row of the Closed sheet):
`Operating` (3,744), `Closed` (1,748), `Proposed` (835), `Mothballed` (562), `Shelved` (142), `Cancelled` (107).

Geometry is a point per row in WGS84 (OGC:CRS84, longitude then latitude) built from GEM's
"Latitude" and "Longitude" without change; those two columns are not repeated. 347 coordinates
are shared by more than one row, so points can overlap. GEM's `location_accuracy`: `Exact` (4,877), `Approximate` (2,259), `null` (2).
GEM defines "Approximate" as based on "nearest city or inferred from contextual information in the data source".

The second file, `coal-mine-boundaries.parquet`, holds 2,116 features for 250 mines:
`degasification system` (819), `ventilation system` (606), `other` (358), `mine boundary` (333). Geometry types: POINT (1,782), POLYGON (333), MULTILINESTRING (1).

## Files

- GeoParquet 1.1: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mines.parquet` (Hilbert-sorted, zstd, with a `bbox` covering column), 7,138 rows.
- GeoParquet 1.1: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mine-boundaries.parquet`, 2,116 rows, `bbox` covering column.
- PMTiles: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mines.pmtiles`, layers `coal-mine-boundaries`, `coal-mines`, zoom 0 to 12.
  `coal-mines` tiles carry only: `gem_mine_id`, `mine_name`, `country_area`, `mine_status`, `sheet`, `owners`, `parent_company`, `capacity_mtpa`, `production_mtpa`, `mine_type`, `mining_method`, `coal_type`, `coal_grade`, `opening_year`, `closing_year`, `location_accuracy`, `gem_coal_mine_methane_emissions_estimate_mcm_yr`, `gem_wiki_page_eng`.
  `coal-mine-boundaries` tiles carry only: `id`, `gem_mine_id`, `mine_name`, `mine_feature_category`, `mine_feature_subcategory`, `coordinates_precision`, `description`, `coal_grade`.
  Both layers list the same attribute names in the tile metadata because they were tiled from one joined
  file; a layer's own attributes are the ones it fills. Use the Parquet for everything else. No feature is
  dropped at any zoom (density dropping is off), and every row is present at zoom 12. The largest tile at zoom 0 to 3 is
  59,028 bytes.

## Join keys

| Key | Where | Format | Unique here |
|---|---|---|---|
| `gem_mine_id` | both files | `M` + digits, for example `M0005` | no, a mine can have several rows in the mines file |
| `id` | boundaries file | mine ID plus a feature suffix, for example `M6708.P1` | yes |
| `msha_id` | mines file | US Mine Safety and Health Administration ID, integer | no |
| `owners_gem_entity_id` | mines file | `E` + digits with a `[share%]` suffix, `; `-separated | no |

- Global Energy Ownership Tracker (November 2026 release, a separate GEM workbook): its `Coal_Mine_Ownership` sheet (27,191 rows, 2,248 distinct mines) has a `GEM Mine ID` column that joins to `gem_mine_id`; 2,248 of the 6,908 distinct mine IDs here are found there. The entity IDs inside `owners_gem_entity_id` resolve through its `All_Entities` sheet (`Entity ID`): 2,632 of 3,736 distinct IDs used in this file are found there. That workbook is not published in this catalog yet, so recipe 7 stops at the entity ID.
- The same workbook's `Historic_Production_2018-2025` sheet (not published here) is keyed by `GEM Mine ID` and covers 3,707 mines, 3,707 of which match `gem_mine_id` in this file.
- GEM's Global Methane Emitters Tracker (`Coal_Mines_-_Non-closed` sheet) also carries `GEM Mine ID`.
  `has_associated_plume_data` is `Y` on 238 rows here, `has_associated_cmm_mitigation_data` on
  173, and `has_mine_boundary_and_methane_emissions_sources_data` on 265.
  The `has_associated_plume_data` flag is GEM's own (CC BY 4.0), but the plume observations it points to
  are not: GEM's methane tracker states its "Plumes" tab is CC BY-NC-SA 4.0 and also subject to Carbon
  Mapper's terms of use. This catalog does not mirror that tab.
- This catalog's [`coal-terminals`](../coal-terminals/README.md) and
  [`methane-emitters`](../methane-emitters/README.md) collections are separate GEM trackers with their own
  ID schemes; they do not share `gem_mine_id` directly, except where noted above for the Methane Emitters
  Tracker's coal-mine sheet. Coal-fired power plants are not a separate collection in this catalog: GEM's
  Global Coal Plant Tracker is mirrored as the coal rows of
  [`power-plants`](../../energy-transition/power-plants/README.md). Project financing for coal mines and
  plants is in [`coal-finance`](../../finance-and-corporates/coal-finance/README.md); mine and plant owners
  are in [`energy-ownership`](../../finance-and-corporates/energy-ownership/README.md); coal used for
  steelmaking is in [`iron-steel-plants`](../../heavy-industry/iron-steel-plants/README.md).

## Licensing: read before redistributing

All of GEM's data is CC BY 4.0 ([license](https://creativecommons.org/licenses/by/4.0/), [GEM's license page](https://globalenergymonitor.org/creative-commons-license)).
GEM's own README sheet says:

> Copyright © Global Energy Monitor. Global Coal Mine Tracker, August 2026 release. Distributed under a Creative Commons Attribution 4.0 International License.

The boundaries file comes from GEM's separate boundaries download. The About sheet of each of its
250 per-mine workbooks carries this line, and 250 of 250 were
checked when this page was built:

> Copyright © Global Energy Monitor 2025, 2026. Distributed under a Creative Commons Attribution 4.0 International License.

Attribute as "© Global Energy Monitor, CC BY 4.0". GEM's wiki pages, which the `gem_wiki_page_eng` columns link to, carry a
footer that says CC BY-NC-SA "unless otherwise noted"; that footer concerns the wiki text, not these tables, but
check it before reusing wiki text.

## Quirks that produce silently wrong answers

- Grain: mine or phase, see above. `capacity_mtpa` is per row, so summing it over all rows counts a mine's
  operating and proposed rows together. Filter on `mine_status` first (recipe 2).
- `mine_status` is derived. The Closed mines sheet has no Status column; GEM's `status` is null for those rows
  and `mine_status` reads `Closed`. Columns present only on the Non-closed sheet, so null on every closed row:
  `complex_name`, `gem_wiki_page_eng`, `gem_wiki_page_non_eng`, `status`, `status_detail`, `project_type`, `project_phase`, `owners_gem_entity_id`, `coal_output_annual_mst`, `percentage_of_met_coal`, `percentage_of_thermal_coal`, `accuracy_rating`, `reported_year_of_percentage_split`, `total_reserves_proven_and_probable_mt`, `year_of_total_reserves_recorded`, `total_resource_inferred_indicated_measured`, `reserve_to_production_ratio_r_p`, `reported_life_of_mine`, `reported_year_of_mine_life`, `location_non_eng`, `gas_level_rating`, `gas_level_rating_appraisal_year`, `gem_coal_mine_methane_emissions_estimate_mcm_yr`, `gem_coal_mine_methane_emissions_estimate_m_tonnes_yr`, `methane_gas_content_m3_tonne`, `methane_emissions_factor`, `cmm_emissions_co2e_20_years`, `cmm_emissions_co2e_100_years`, `iso_code`. Columns present only on the Closed sheet: `reason_for_closure`, `mine_site_status`. Columns on both sheets can still
  be sparse on one of them (for example `capacity_mtpa` is filled on 261 closed rows).
- Numbers stored as text: these columns are numbers here, and any cell that was not a number is kept in a `_text`
  companion column. Non-numeric text counts:
  - `year_of_production_text` (3 rows), for example `2017-2019`, `unknown`
  - `mine_size_km2_text` (6 rows), for example `10. 0433`, `2026-10-24 00:00:00`, `5. 0435`
  - `workforce_size_text` (2 rows), for example `2026-01-20 00:00:00`, `50-99`
  - `reported_year_of_percentage_split_text` (2 rows), for example `https://www.mongolianminingjournal.com/a/74845`, `https://www.toutiao.com/article/7298340507334607400/?&source=m_redirect`
  - `year_of_total_reserves_recorded_text` (2 rows), for example `https://m.sohu.com/a/557935432_120144564/?pvid=000115_3w_a`, `https://web.archive.org/web/20250315040117/https://pdf.dfcfw.com/pdf/H3_AP202408151639284294_1.pdf`
  - `opening_year_text` (3 rows), for example `1864 (UG), 2012 (OC)`, `1970s`, `TBD`
  - `closing_year_text` (6 rows), for example `2014/2015`, `2015/2016`, `2016/2017`
  - `reported_year_of_mine_life_text` (2 rows), for example `https://archive.org/download/p-020231110338852619102`, `https://environmentclearance.nic.in/DownloadPfdFile.aspx?FileName=3gL0Jc2zbttDCveCQH6/TrLaDtweAYQn62pz5EA25iVayUeF7WGszLwNkvWDijJvOexKDyovb0nqbTtojjWnBQ1F/XGKMGcJzQCn+f2U5JM=&FilePath=93ZZBm8LWEXfg+HAlQix2fE2t8z/pgnoBhDlYdZCxzWF1OLE6RXe5MiAhSH8vdQ1`
  - `year_of_reported_coal_mine_methane_emissions_text` (64 rows), for example `2024-25`
- `opening_year` runs 1806 to 2039 (including planned years for proposed mines); closing years above 2100: Peak Downs Coal Mine (`M0087`) closing 2116.
- `mine_type` is `Underground` (3,710), `Surface` (3,216), `Underground & Surface` (198), `null` (8), `Not found` (4), `Not Found` (2). GEM's README defines only `Surface`, `Underground` and
  `Underground & Surface`; `Not found` and `Not Found` are GEM's two spellings, kept as published.
- `mining_method` is `null` (2,720), `Open Pit` (2,207), `Longwall` (1,850), `Mixed` (204), `Bord and Pillar` (134), `Strip` (12), `Not Found` (11). The README spells one value "Board and Pillar"; the data holds `Bord and Pillar`.
- `coal_type` is `Bituminous` (4,512), `Subbituminous` (1,298), `Anthracite` (793), `Lignite` (452), `null` (83); `coal_grade` is `Thermal` (3,605), `null` (1,816), `Met` (989), `Thermal & Met` (494), `Thermal & Chemical` (175), `Chemical` (59).
- `gas_level_rating` is in Chinese and exists only for China: `null` (5,009), `低瓦斯` (1,193), `突出矿井` (498), `高瓦斯` (438). GEM's README names the
  levels "Low-gas, High-gas, and Outburst".
- Methane: `gem_coal_mine_methane_emissions_estimate_mcm_yr` is filled on 5,355 rows (maximum
  531.92 MCM per year). GEM says it "is based on the Model for Calculating Coal Mine Methane (MC2M)" and that for
  Chinese mines it uses a 72.8% capacity utilisation rate; the CO2e columns use GWP 82.5 (20 years) and 29.8 (100 years).
  `methane_gas_content_m3_tonne` and `methane_emissions_factor` are not defined in GEM's README.
- `iso_code` is a number (for example 156 for China, which matches the ISO 3166-1 numeric code); it is null on
  1,748 rows.
- Coordinates were not corrected. Non-closed rows that sit where the sign looks flipped: United States with positive longitude: Eight-Kay Deep Coal Mine (`M6787`), Hurricane Creek Mine #2 (`M7235`); Australia with positive latitude: Jellinbah Coal Mine (`M0056`).
- Rows dropped from the published file because the source has no usable coordinate (6 of 7,144 source rows):
  - `M5576` Anglesea Coal Mine (Closed mines): latitude `144.1699617`, longitude `-38.39175093`
  - `M5660` Konyukhtinskaya-South Coal Mine (Closed mines): latitude `None`, longitude `None`
  - `M5688` Mi Viña Coal Mine (Closed mines): latitude `40.85820686573206,`, longitude `-0.6435419215`
  - `M5693` Santa Maria Coal Mine (Closed mines): latitude `41.02985051408915, -0.5964618077206504`, longitude `-0.5964618077`
  - `M5695` Sierra de Arcos Coal Mine (Closed mines): latitude `41.02985051408915, -0.5964618077206504`, longitude `-0.5964618077`
  - `M7107` Knox Creek Jawbone Mine (Closed mines): latitude `None`, longitude `None`
- `owners_gem_entity_id` has more than one entity on 48 of 5,363 filled rows.
- `accuracy_rating` should read Exact or Estimated; other values: `Reported` (79), `Reported, Estimated` (2), `15.99` (1).
- Boundaries: `coordinates_precision` is `extracted` (1,825), `reported` (222), `estimated` (69). 10 mines in the boundaries file are
  not flagged `Y` in `has_mine_boundary_and_methane_emissions_sources_data` (M0034, M0305, M0864, M1152, M1531, M1846, M2127, M2339, M2347, M4354);
  3 flagged mines have no boundary features (M1997, M4025, M5131).
  `data_source_date` is free text exactly as GEM supplies it, not a date.

## How to read it

Every query below was run against the local copy of these files before it was written down, and each
returned rows. DuckDB reads the public URLs directly.

### Recipe 1: Rows, mines and capacity by status

Status counts across both sheets. `mine_status` is the derived status column (closed rows read `Closed`). A mine can have several rows, so the mine count is a distinct count. Returned 6 rows when tested.

```sql
SELECT mine_status,
       count(*)                       AS row_count,
       count(DISTINCT gem_mine_id)    AS mines,
       round(sum(capacity_mtpa), 1)   AS capacity_mtpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mines.parquet')
GROUP BY mine_status
ORDER BY row_count DESC;
```

### Recipe 2: Operating capacity by country

Operating rows only, so closed and proposed rows are not added in. `capacity_mtpa` is null for some rows, which `sum` skips. Returned 10 rows when tested.

```sql
SELECT country_area,
       count(DISTINCT gem_mine_id)    AS mines,
       count(capacity_mtpa)           AS rows_with_capacity,
       round(sum(capacity_mtpa), 1)   AS capacity_mtpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mines.parquet')
WHERE mine_status = 'Operating'
GROUP BY country_area
ORDER BY capacity_mtpa DESC NULLS LAST
LIMIT 10;
```

### Recipe 3: Mines in a bounding box (uses the `bbox` covering column)

The Powder River Basin area of Wyoming and Montana. Filtering on the `bbox` struct lets a reader skip row groups without decoding geometry; no spatial extension is needed. Returned 10 rows when tested.

```sql
SELECT gem_mine_id, mine_name, mine_status, mine_type, capacity_mtpa
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mines.parquet')
WHERE bbox.xmin >= -108 AND bbox.xmax <= -104
  AND bbox.ymin >= 43    AND bbox.ymax <= 46
ORDER BY capacity_mtpa DESC NULLS LAST
LIMIT 10;
```

### Recipe 4: Largest estimated methane sources among operating mines

GEM's modelled estimate and its 20-year CO2-equivalent, side by side with GEM's reported figure, which is null for most mines. Returned 10 rows when tested.

```sql
SELECT gem_mine_id, mine_name, country_area,
       gem_coal_mine_methane_emissions_estimate_mcm_yr AS estimate_mcm_yr,
       cmm_emissions_co2e_20_years,
       reported_coal_mine_methane_emissions_thousand_tonnes_ch4 AS reported_kt_ch4
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mines.parquet')
WHERE mine_status = 'Operating'
ORDER BY estimate_mcm_yr DESC NULLS LAST
LIMIT 10;
```

### Recipe 5: Mines within 50 km of a point (needs the spatial extension)

A `bbox` prefilter first, then exact great-circle distance. The point is Newcastle, New South Wales. Returned 10 rows when tested.

```sql
INSTALL spatial; LOAD spatial;
SET geometry_always_xy = true;
SELECT gem_mine_id, mine_name, mine_status,
       round(ST_Distance_Sphere(geometry, ST_Point(151.78, -32.93)) / 1000, 1) AS km
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mines.parquet')
WHERE bbox.xmin BETWEEN 151.2 AND 152.4 AND bbox.ymin BETWEEN -33.5 AND -32.3
  AND ST_Distance_Sphere(geometry, ST_Point(151.78, -32.93)) < 50000
ORDER BY km
LIMIT 10;
```

### Recipe 6: Join the mines to their boundary and methane-source features

Both files carry `gem_mine_id`. Features per category for mines on the Non-closed sheet; the second file has no mine status, so this is how to bring status onto a boundary. Returned 4 rows when tested.

```sql
SELECT b.mine_feature_category,
       count(*)                      AS features,
       count(DISTINCT b.gem_mine_id) AS mines
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mine-boundaries.parquet') AS b
JOIN (SELECT DISTINCT gem_mine_id
      FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mines.parquet')
      WHERE sheet = 'Non-closed mines') AS m USING (gem_mine_id)
GROUP BY b.mine_feature_category
ORDER BY features DESC;
```

### Recipe 7: Ownership-weighted capacity by owner entity

`owners_gem_entity_id` holds `Exxxxxxxxxxxxx [share%]` items separated by `; `. Split it, then weight capacity by the share. Resolve the entity IDs to names in the Global Energy Ownership Tracker's `All_Entities` sheet. Returned 10 rows when tested.

```sql
WITH parts AS (
  SELECT gem_mine_id, capacity_mtpa,
         unnest(string_split(owners_gem_entity_id, '; ')) AS part
  FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/coal/coal-mines/coal-mines.parquet')
  WHERE mine_status = 'Operating' AND owners_gem_entity_id IS NOT NULL
)
SELECT regexp_extract(part, '(E[0-9]+)', 1) AS owner_entity_id,
       count(*) AS rows,
       round(sum(capacity_mtpa * try_cast(regexp_extract(part, '\[([0-9.]+)%\]', 1) AS DOUBLE) / 100), 1)
         AS attributable_mtpa
FROM parts
GROUP BY owner_entity_id
ORDER BY attributable_mtpa DESC NULLS LAST
LIMIT 10;
```

## How this was built

`tools/collections/build_coal_mines.py` rebuilds everything from GEM's workbook and boundaries zip. The tiles
come from a single joined Hilbert-sorted file with a `layer` column, so both layers are in one archive:

```
tylertoo tiles staging/tmp/coal-mines/tiles_input.parquet staging/publish/coal/coal-mines/coal-mines.pmtiles --layer-column layer --max-zoom 12 --min-zoom 0 --attribution "© Global Energy Monitor, CC BY 4.0" --name "Global Coal Mine Tracker" --description "Global Coal Mine Tracker, August 2026 release, with mine boundaries and methane sources" --memory-limit 700MB --sort-key capacity_mtpa --force --spill-dir staging/tmp/coal-mines --no-density-drop
```

The workbook is Global Coal Mine Tracker, August 2026.xlsx, release date 2026-08-01. The boundaries file is version
`Coal Mine Boundaries and Methane Sources - version 1.0.2 (built on May 12 2026 09.50 EST)`.
