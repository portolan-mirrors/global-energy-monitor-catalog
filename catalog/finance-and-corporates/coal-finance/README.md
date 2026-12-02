# Coal project finance (financier rows): Global Coal Project Finance Tracker, August 2026

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/collection.json) · [Source repository](https://github.com/portolan-mirrors/global-energy-monitor-catalog) · [Report a problem](https://github.com/portolan-mirrors/global-energy-monitor-catalog/issues) · [Hosting repository](https://source.coop/portolan-mirrors/global-energy-monitor-catalog)

Who is financing coal power, and where? GEM's [Global Coal Project Finance Tracker](https://globalenergymonitor.org/projects/global-coal-project-finance-tracker/)
tracks financing earmarked specifically for a coal-fired power project, not a lender's general corporate
financing, for operating and proposed plants worldwide from 2010 to the present wherever financing
information is available. **The tracker excludes Chinese coal-fired power stations by design, because GEM
has no public financing data for them**; a low or missing China count below reflects that scope decision,
not an absence of Chinese coal financing.

This collection holds every financier/transaction/unit row in Global
Energy Monitor's August 2026 release of the Global Coal Project Finance Tracker: 6,745 rows covering
2,848 units at 1,283 plants in 91 countries and areas. Countries with the
most rows are India (2,359), Indonesia (968) and Vietnam (455).

**A row is one financier's part in one transaction for one unit**, not one plant and not one deal. The same
unit can appear many times, once per financier and transaction. `gem_unit_phase_id` identifies the unit and
repeats; `gem_location_id` identifies the plant and repeats further. Plant status counts:
operating 4,650, cancelled 902, construction 353, pre-permit 242, announced 194, permitted 146, shelved 118, retired 90, mothballed 37, pre-construction 13.

This collection joins to the [power-plants](../../energy-transition/power-plants/README.md) collection by
`gem_unit_phase_id`
(matched 99.8% of distinct IDs this release; see AGENTS.md for a tested join and what the rest represents).
`owner_gem_entity_id` and `parent_gem_entity_id` match the
[energy-ownership](../energy-ownership/README.md) collection's `entity_id`; see also
[gas-finance](../gas-finance/README.md) for the equivalent financing data for gas power and LNG.

Caveats worth knowing before you map or sum anything:

- **6 of 6,745 rows have NULL `geometry` and NULL `bbox`.** GEM's own cell for Latitude
  or Longitude on these rows holds text ("unknown" or "approximate") instead of a number, or is blank. They
  are kept, with the original text in `latitude_text`/`longitude_text`, so the row count matches GEM's own
  sheet; the tiles carry only the 6,739 rows that have a point. See AGENTS.md for exactly what
  the cells contain and their plant status.
- **Three money columns repeat across rows**, so summing them naively double counts. Use
  `this_financier_s_unit_share_per_transaction`, the only one of the three that divides cleanly across a
  transaction's unit rows. See AGENTS.md for which column is safe to sum and which is not.
- **Several category columns carry a case-only duplicate** of the same value (`financing_status`,
  `type_of_finance`, `status`). The published columns keep GEM's spelling exactly; `status_norm`,
  `financing_status_norm` and `type_of_finance_norm` merge the duplicates for map styles and grouping.
- **GEM states plainly**: "Blanks in the finance data indicate data points that cannot be found or
  verified." A null is a gap in GEM's research, not a zero.
- `capacity_mw` ranges 30-5280 MW (median 380).

Tiles carry only the attributes the map styles and popups need; the GeoParquet has every column.
See the [agent guide](AGENTS.md) for join keys, quirks and tested DuckDB queries.

## More from GEM

- [Global Coal Project Finance Tracker](https://globalenergymonitor.org/projects/global-coal-project-finance-tracker/), GEM's project page for this tracker
- [Finance and Corporates](https://globalenergymonitor.org/finance-and-corporates), GEM's theme page for
  this and the other finance and ownership trackers
- Summary-table spreadsheets (Google Sheets):
  [summary tables, by country and by region](https://docs.google.com/spreadsheets/d/1nCG_EzpyT9iXlTuQdOlqmQFiuF4XVyLZwCf8PALm3GQ/edit?usp=sharing),
  [top financiers by country/area](https://docs.google.com/spreadsheets/d/1YP1Op5zZHsWkKtJMFTRi-csBVobCjsiGoaDzYyk3374/edit?usp=sharing),
  [top financiers by MW by country](https://docs.google.com/spreadsheets/d/1KaOPGQuHYt-ye-rD-9rVsHwaXtLxa5JNNKGC8BURf1A/edit?usp=sharing),
  [total closed coal plant project financing](https://docs.google.com/spreadsheets/d/1xQZS0PlbqsuxcTb3k11TYvaHqNXflEYHGg-jZ_c7fHo/edit?usp=sharing),
  [financing by finance type and financier type](https://docs.google.com/spreadsheets/d/1xynauLliBPGREuBRrceLYyTfqdW1B3k4T4PKkfvuRZI/edit?usp=sharing)
- [GEM.Wiki](https://www.gem.wiki/), GEM's per-asset and per-entity wiki pages
- Related GEM trackers: [Global Energy Ownership Tracker](https://globalenergymonitor.org/projects/global-energy-ownership-tracker/),
  [Private Equity Tracker](https://globalenergymonitor.org/projects/private-equity-tracker),
  [Global Gas Finance Tracker](https://globalenergymonitor.org/projects/global-gas-finance-tracker/)

## Files

| Asset | File | Size |
|---|---|---|
| GeoParquet | [`coal-finance.parquet`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/coal-finance.parquet) | 0.5 MB |
| PMTiles | [`coal-finance.pmtiles`](https://data.source.coop/portolan-mirrors/global-energy-monitor-catalog/finance-and-corporates/coal-finance/coal-finance.pmtiles) | 1.4 MB |

Row count: see `table:row_count` in [collection.json](collection.json).
Column meanings: `table:columns` in the same file, and the
[agent guide](AGENTS.md) for join keys, quirks and tested queries.

## Map styles

| Style | What it shows |
|---|---|
| Plant status (default) | Colour is the unit's status, darkest for operating and lightest for early-stage or dead deals; case-duplicate status spellings are merged first. Size follows capacity in MW. |
| Financing status | Colour is whether the financing is closed, still being arranged, stopped, or unknown; case-duplicate spellings are merged first. |
| Type of finance | Colour is the financing instrument: loan, equity, refinancing loan, bond, or unknown; every other instrument and the case-duplicate spellings fall back to a pale tone. |
| Combustion technology | Colour is the boiler's combustion technology: subcritical, supercritical, ultra-supercritical, IGCC, or unknown; the handful of CCS variants and the one garbled row share one muted tone. |
| Financier's unit share (US$) | Darker, larger brown dots are rows with a bigger per-unit financing share, on quantile bands computed from this release; pale grey dots have no usable amount. |

## Source and license

This is a **mirror**. [Global Energy Monitor](https://globalenergymonitor.org/) produces the
Global Coal Project Finance Tracker and is the authoritative source. Get the original
workbook from the [tracker page](https://globalenergymonitor.org/projects/global-coal-project-finance-tracker/), which also links
GEM's methodology, summary tables and wiki pages. The original download is
not redistributed here.

Mirrored release: **August 2026** (source file `Global Coal Project Finance Tracker_August 2026_Global Energy Monitor.xlsx`).

License: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/),
as stated in the workbook's About sheet and on GEM's
[license page](https://globalenergymonitor.org/creative-commons-license).

Cite as: *Global Energy Monitor, Global Coal Project Finance Tracker, August 2026 release.*

Changes from the source: this mirror converts GEM's release to GeoParquet 1.1
and PMTiles. It renames every column to snake_case. Each column description
names its source header. Geometry comes from GEM's own coordinates, from GEM's
own GeoPackage or outline data, or from another collection in this catalog. The
agent guide for this collection states which one, and names any derived column.
Text such as `--` or `unknown` in a numeric column moves to a companion text
column where noted. This mirror adds no records and changes no source values.
GEM does not endorse this mirror.
