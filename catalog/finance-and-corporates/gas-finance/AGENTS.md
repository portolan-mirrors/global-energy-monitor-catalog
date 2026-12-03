# AGENTS.md: Gas Finance Tracker (July 2026)

Guidance for agents and scripts using the `gas-finance` collection. Every number here is measured from the
published files when this page was built. Public root: https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/

## Read this before counting or summing anything

This tracker has **no coordinates of its own**. Two files are published:

- `gas-finance-complete.parquet`: every row from both sheets (1,095 rows: 775
  Gas_Power_Plants, 320 LNG_Terminals). No geometry. Use this for any count or total.
- `gas-finance.parquet`: only the rows that joined to a point already published in this catalog
  (806 rows), with that point's geometry borrowed. Use this for the map.

**The join rate is very different for the two sheets:**

| Sheet | Join key | Target | Matched | Of | Rate |
|---|---|---|---|---|---|
| Gas_Power_Plants | `gem_unit_id` | [`power-plants.gem_unit_phase_id`](../../energy-transition/power-plants/README.md) | 729 | 775 | 94.1% |
| LNG_Terminals | `gem_combo_id`, then `gem_terminal_id` | [`lng-terminals.unitid`](../../oil-and-gas/lng-terminals/README.md), then `.projectid` | 77 | 320 | 24.1% |

LNG terminal rows match `gem_combo_id` against `lng-terminals.unitid` first (76 rows).
The 1 row whose Combo ID does not match but whose `gem_terminal_id` matches
`lng-terminals.projectid` is matched that way instead (`lng_geometry_match = 'terminal_id_fallback'`),
borrowing an arbitrary train's point at that terminal since no unit-level point exists for it.
243 LNG terminal rows match neither key and are absent from `gas-finance.parquet` entirely.

This is because the Gas Finance Tracker's LNG terminal IDs predate the lng-terminals collection's October
2026 GGIT release mirrored in this catalog: an ID-vintage mismatch, not a bug in this build. **Any count
of "LNG finance deals" taken from the map undercounts by roughly three-quarters.** Recipe 1 below gives
the true total from `gas-finance-complete.parquet`, with no join.

## Why one combined layer, not two

Both sheets are financier-level rows (one row per financier per transaction) sharing one schema. GEM's own
`Introduction_Terminology` sheet defines columns such as Status, Finance Type, Finance Status, FID Status,
Owner, Parent Company and the finance-amount columns once, covering both Gas_Power_Plants and
LNG_Terminals (noting per-asset-type status values inside the one Status definition). The two sheets
differ mainly in their GEM ID columns (Project/Unit IDs for gas, Terminal/Combo IDs for LNG) and their
capacity unit (MW vs mtpa), both kept as separate, asset-type-specific columns. One layer with an
`asset_type` column, rather than two layers, means one query and one set of styles cover both.

## Join keys

| Key | Sheet | Format |
|---|---|---|
| `gem_project_id`, `gem_unit_id` | Gas_Power_Plants only | GEM project/unit ID |
| `gem_terminal_id`, `gem_combo_id` | LNG_Terminals only | GEM terminal/combo ID |

`gem_unit_id` is the join key to `power-plants.gem_unit_phase_id`. `gem_combo_id` and `gem_terminal_id`
are the join keys to `lng-terminals.unitid` and `.projectid` respectively (see the table above).

## Category hygiene: what was normalised, and what was not

GEM's `status`, `finance_type`, `type_of_financier`, `finance_status`, `fid_status` and `public_private`
columns carry duplicate categories in this release. Case duplicates, for example LNG_Terminals' `Status`
has both `Proposed` and `proposed`. Trailing-whitespace duplicates, for example Gas_Power_Plants'
`Finance Type` has both `"Equity"` and `"Equity "`. **These raw columns are published unchanged**, exactly
as GEM entered them.

Four columns are derived from them, for map styling only, and are not GEM's:

- `status_norm`, `finance_status_norm`, `fid_status_norm`: `lower(trim(...))` of the matching raw column.
  On the mapped rows, `status_norm` holds: `announced` (253), `construction` (173), `pre-construction` (155), `shelved - inferred 2 y` (70), `proposed` (49), `operating` (45), `shelved` (34), `shelved-inferred` (26), `idled` (1).
- `finance_type_group`: `finance_type` lower-cased, trimmed, and bucketed. The 7 most
  common values on the mapped rows (`not available`, `equity`, `loan`, `syndicated loan`, `fixed income`, `standby letter of credit`, `incentivized debentures`) are kept as their own class. Every rarer value, including
  a small number of garbled rows where GEM's Finance Type cell holds a URL instead of a finance type, is
  grouped into `other`.

No other normalisation is done. `terminal_type` (LNG_Terminals only) also carries a case duplicate
(`Export`/`export`, `Import`/`import`) in the raw data but is not used in a style here, so it is left as
GEM wrote it.

## Quirks that give silently wrong answers

- **The tracker's geography is a defined list, not global.** GEM's Gas Finance Tracker covers Australia,
  Canada, Latin America, the Caribbean, and parts of South, East and Southeast Asia. A country or project
  outside that list will never appear in either file here, regardless of whether gas or LNG financing
  exists there; absence is a scope limit GEM states, not evidence of no financing.
- **Capacity units differ by asset type and are not comparable.** `capacity_mw` (Gas_Power_Plants only) is
  megawatts. `capacity_mtpa` (LNG_Terminals only) is million tonnes per year. GEM's own glossary: "Capacity
  is given in million tonnes per year (mtpa) for LNG terminals and megawatts (MW) for gas power plants."
  GEM's `Capacity (MW)` cells carry a literal `" MW"` suffix (for example `"420.0 MW"`), stripped before
  casting to a number. Cells that are still not a number (GEM's `"Not available"` sentinel) are in the
  `capacity_mw_text` / `capacity_mtpa_text` companions. No style here sizes points by capacity, since the
  two units cannot be combined into one scale without assuming a conversion GEM does not give.
- **Most financial figures and dates are free text, not parsed.** `project_cost_usd_million`,
  `all_known_project_finance_usd_million`, `financier_total_usd_million`,
  `financier_unit_share_usd_million`, `expected_start_year`, `close_year` and `fid_date` mix plain numbers
  or years with GEM's text sentinels (`"Not available"`, `"Unknown"`, `"Unspecified"`), qualifiers (for
  example `"1200 including LNG terminal"`), ranges (for example `"140–160"`) and, for `fid_date`, full
  dates alongside bare years. Cast at your own risk. A `try_cast(... AS DOUBLE)` or a manual parse is left
  to the reader.
- **`financier_hq_country` is this mirror's alignment, not GEM's.** On Gas_Power_Plants, GEM's raw header
  repeats "Country" a second time. The second occurrence is renamed `financier_hq_country` here, matching
  LNG_Terminals' own "Financier HQ Country" column at the same position and GEM's glossary entry
  "Financier Country: Headquarters country of the financier." GEM's documentation does not confirm the two
  raw columns mean the same thing. Treat this column with that caveat.
- **A row is one financier's transaction, not one project.** GEM's own note: "Each unique financier of a
  project receives its own row in the database, meaning some projects/units will appear more than once."
  Count distinct `gem_unit_id` (gas) or `gem_combo_id` (LNG) for a project count, not `count(*)`.
- **`gas_unmatched` and `lng_unmatched` rows are not errors.** A finance row with no map match is still a
  real GEM record. It is simply for a plant or terminal this catalog cannot yet place on a map at its own
  ID vintage.

## Files

- Complete table (Parquet, no geometry): `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/gas-finance-complete.parquet`, 1,095 rows.
- Mapped layer (GeoParquet 1.1): `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/gas-finance.parquet`, 806 rows.
- PMTiles: `https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/gas-finance.pmtiles`, layer `gas-finance`, zoom 0 to 8. Carries only:
  `asset_type`, `country_area`, `project_name`, `unit_train_name`, `status`, `status_norm`, `capacity_mw`, `capacity_mtpa`, `finance_type`, `finance_type_group`, `finance_status`, `finance_status_norm`, `fid_status`, `fid_status_norm`, `owner`, `parent_company`, `financier`, `type_of_financier`, `financier_hq_country`, `gem_project_id`, `gem_unit_id`, `gem_terminal_id`, `gem_combo_id`, `lng_geometry_match`.

## How to read it

Every query below was run against the local copy of these files before it was written down.

### 1. True LNG terminal finance row counts, without the join

The map only shows the LNG terminal rows that joined to lng-terminals (see AGENTS.md). A count from the map undercounts. This recipe reads the complete table, no join needed, and reports both the true total and how much the map leaves out. Returned 1 rows when tested.

```sql
SELECT asset_type,
       count(*)                          AS total_finance_rows,
       count(*) FILTER (WHERE on_map)    AS rows_on_map,
       count(*) FILTER (WHERE NOT on_map) AS rows_missing_from_map
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/gas-finance-complete.parquet')
WHERE asset_type = 'LNG terminal'
GROUP BY asset_type;
```

### 2. Same check for gas power plant rows

Gas power plant rows join far better (about 94%), but still not 100%. Use this table, not the map, for an exact count. Returned 1 rows when tested.

```sql
SELECT asset_type,
       count(*)                          AS total_finance_rows,
       count(*) FILTER (WHERE on_map)    AS rows_on_map,
       count(*) FILTER (WHERE NOT on_map) AS rows_missing_from_map
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/gas-finance-complete.parquet')
WHERE asset_type = 'Gas power plant'
GROUP BY asset_type;
```

### 3. Finance rows by status, both asset types, complete table

Status counts across every row, mapped or not. GEM's status vocabulary differs by asset type. Both are in the one `status` column. Returned 18 rows when tested.

```sql
SELECT asset_type, status, count(*) AS rows
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/gas-finance-complete.parquet')
GROUP BY asset_type, status
ORDER BY asset_type, rows DESC;
```

### 4. Financiers active in the most countries

Uses the complete table so no finance row is missed by the join. Returned 10 rows when tested.

```sql
SELECT financier, count(DISTINCT country_area) AS countries, count(*) AS rows
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/gas-finance-complete.parquet')
WHERE financier IS NOT NULL
GROUP BY financier
ORDER BY countries DESC, rows DESC
LIMIT 10;
```

### 5. Mapped gas power plant finance rows, by finance type

Reads the mapped layer directly. `finance_type_group` is this mirror's bucketed legend field. `finance_type` is GEM's own value. Returned 9 rows when tested.

```sql
SELECT finance_type_group, count(*) AS rows, count(DISTINCT finance_type) AS raw_values
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/gas-finance.parquet')
WHERE asset_type = 'Gas power plant'
GROUP BY finance_type_group
ORDER BY rows DESC;
```

### 6. Bounding-box filter with the bbox covering column

Filters the mapped layer on the bbox struct so a reader can skip row groups without decoding geometry. South and Southeast Asia is the example used here. Returned 10 rows when tested.

```sql
SELECT asset_type, project_name, country_area, status
FROM read_parquet('https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/gas-finance/gas-finance.parquet')
WHERE bbox.xmin > 68 AND bbox.xmax < 141 AND bbox.ymin > -11 AND bbox.ymax < 39
ORDER BY country_area, project_name
LIMIT 10;
```

## How this was built

`tools/collections/build_gas-finance.py` reads the `Gas_Power_Plants` and `LNG_Terminals` sheets of
`Gas-Finance-Tracker-Data-July-2026.xlsx`, stacks them into one finance table with an `asset_type` column, joins each row to this
catalog's own power-plants/lng-terminals geometry, and writes the matched rows as GeoParquet (tiled) and
the complete table as plain Parquet. Tiles:

```
.venv/bin/tylertoo tiles staging/publish/finance-and-corporates/gas-finance/gas-finance.parquet staging/publish/finance-and-corporates/gas-finance/gas-finance.pmtiles --layer-name gas-finance --max-zoom 8 --min-zoom 0 --attribution © Global Energy Monitor, CC BY 4.0 --name Gas Finance Tracker (mapped rows) --description Gas Finance Tracker, July 2026 release, rows joined to geometry in power-plants and lng-terminals --memory-limit 700MB --spill-dir staging/tmp/gas-finance/spill --force --include-property asset_type --include-property country_area --include-property project_name --include-property unit_train_name --include-property status --include-property status_norm --include-property capacity_mw --include-property capacity_mtpa --include-property finance_type --include-property finance_type_group --include-property finance_status --include-property finance_status_norm --include-property fid_status --include-property fid_status_norm --include-property owner --include-property parent_company --include-property financier --include-property type_of_financier --include-property financier_hq_country --include-property gem_project_id --include-property gem_unit_id --include-property gem_terminal_id --include-property gem_combo_id --include-property lng_geometry_match
```

Release mirrored: July 2026 (GEM file created 2026-07-01). License CC BY 4.0, attribution
"© Global Energy Monitor, CC BY 4.0".
