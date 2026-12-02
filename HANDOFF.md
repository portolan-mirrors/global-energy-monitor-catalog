# HANDOFF — finish, publish, and keep going

Written 2026-12-01 at the end of the session that built this repo. Updated
2026-12-02 before the work moved to another computer. Read
`AGENTS.md` first (repo rules), then this file. Delete this file once every
box below is ticked and the catalog is live.

## State right now

- The repo is on GitHub at `portolan-mirrors/global-energy-monitor-catalog`
  (Step 1 is done). Nothing is published to Source Cooperative yet.
- The gitignored data does not come with a clone. The user moves it by zip:
  `sources/`, `staging/publish/` and `staging/raw/`. Unzip it into the repo
  root before you build or upload. Do not commit any of it.
- power-plants tiles use `DROP_RATE = "1.3"` (was 1.9) in
  `tools/collections/build_power-plants.py`. The user wanted more points at
  low zooms. The rebuilt `staging/publish/power-plants/power-plants.pmtiles`
  is 49.9 MB and matches the committed checksum.
- Four collections are built and pass every gate: `power-plants`, `coal-mines`,
  `gas-pipelines`, `lng-terminals`. Built data is in `staging/publish/`
  (gitignored, ~60 MB). GEM's original downloads are in `sources/` (gitignored,
  ~260 MB, **never upload**). Per-sheet raw Parquet is in `staging/raw/`.
- `python tests/run_all.py`: all gates pass, including rashid 0.4.0 (0 errors,
  0 warnings, 4 info PTL-PRO-002, which does not apply because GEM publishes no
  STAC), stac-check, links, the legend-vs-data check (`test_styles.py`), and 29
  documented SQL queries (`test_queries.py`).
- `tools/style_sheet.py` renders every style on light and dark grounds into
  `staging/style-sheet.png`. It is for review.

## Environment

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install "geoparquet-io>=1.8"   # first: one combined install fails to resolve
pip install -r requirements.txt
python tests/run_all.py          # should end "all gates passed"
```

`pip install -r requirements.txt` in one step ends in `ResolutionImpossible`.
Install `geoparquet-io` first, then the rest. `tests/test_conformance.py` runs
the first `rashid` on PATH, so activate the venv or put a global rashid 0.4.x
first.

To view the catalog locally in portolan-browser, serve one folder that holds
both `catalog/` and the `staging/publish/<id>/` data files. The asset hrefs are
relative, so the data must sit next to each `collection.json`. The server must
send CORS headers and support HTTP Range requests for PMTiles. Then run
`SB_catalogUrl=http://localhost:8000/catalog.json npm start` in the browser
checkout.

Tiling uses **tylertoo**, never tippecanoe (maintainer decision). The builders
find `tylertoo`/`gpio` next to `sys.executable`, so run them with the venv
python.

## Step 1: Create the GitHub repo and push (done 2026-12-02)

Ask the user before creating it. The planned home is
`portolan-mirrors/global-energy-monitor-catalog`. The hrefs already point
there: the root `vcs`/`issues` links, every README nav line, and
`tools/gemcommon.py:REPO`.

```bash
gh repo create portolan-mirrors/global-energy-monitor-catalog --public \
  --source . --remote origin --push \
  --description "Cloud-native Portolan mirror of Global Energy Monitor trackers (power plants, coal mines, gas pipelines, LNG terminals), git-backed, on Source Cooperative"
```

Before pushing, run `git status` and confirm that no `.parquet`, `.pmtiles`,
`.xlsx`, `.zip` or `sources/` path is tracked:
`git ls-files | grep -E '\.(parquet|pmtiles|xlsx|zip)$'` must print nothing.

If the repo lands somewhere else, change `REPO` in `tools/gemcommon.py`. Then
rerun all four builders and `tools/make_catalog.py`, because every link is
generated.

## Step 2: Source Cooperative setup

Destination: `s3://portolan-mirrors/global-energy-monitor` through the
gateway, served at `https://data.source.coop/portolan-mirrors/global-energy-monitor`.
Human page: `https://source.coop/portolan-mirrors/global-energy-monitor`.
These values live in `catalog.publish.yaml` and `tools/gemcommon.py`.

- The `global-energy-monitor` repository must exist in the
  `portolan-mirrors` org on source.coop, and the user must have write access.
  Create it in the Source Cooperative web UI. Use the `sourcecoop` skill from
  `portolan-sdi/portolan-skills` for login and auth (`source-coop login`, CLI
  0.3.0 or later). The config expects AWS profile `source-coop-svc` and
  endpoint `https://data.source.coop`.
- Check CORS and range support after the first upload (Step 3).

## Step 3: First publish (manual, local)

**Get explicit user confirmation before uploading.** It makes the data
public. The decision still open: power-plants keeps 22,342 solar rows that GEM
says were partly sourced from TransitionZero (CC BY-NC 4.0) or wiki-solar
(proprietary). They are flagged per row (`transitionzero_sourced`,
`wikisolar_sourced`) and documented. Ask the user whether to keep them flagged
(current) or drop them. Dropping them is a filter in
`tools/collections/build_power-plants.py` plus doc changes.

Order matters. Upload data first, then metadata:

```bash
python tools/upload_data.py              # dry run: expect 9 files (.parquet/.pmtiles only)
python tools/upload_data.py --confirm
python tools/check_sync.py --data-only   # every data asset live, sizes match
python tools/publish.py                  # dry run of catalog/
python tools/publish.py --confirm
python tools/check_sync.py               # bucket == checkout
GEM_QUERY_REMOTE=1 python tests/test_queries.py   # docs' SQL against the live URLs
rashid check catalog/ --live --live-base-url https://data.source.coop/portolan-mirrors/global-energy-monitor
```

Then open the catalog in the data browser
(`https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/global-energy-monitor/catalog.json`)
and look at every collection. Check that each style renders, that legends
match, and that the thumbnails show data. Run the `catalog-grader` skill on the
published URL. An independent review graded the local catalog about B. It
cited the missing logo, the lack of a live check, and gas being behind.

## Step 4: CI publish on merge

`.github/workflows/publish.yml` publishes `catalog/**` on push to `main` via
Source Cooperative OIDC. To enable it:

- Create the GitHub environment `source-coop` and the repo variable
  `SOURCE_SA_ID`. Get the account ID and role from Source Cooperative, as for
  the other portolan-mirrors repos. See `nlebovits/pergamino-ide-catalog`
  `docs/refresh.md`, Credentials section.
- The workflow writes the real bucket
  (`s3://us-west-2.opendata.source.coop/portolan-mirrors/global-energy-monitor`)
  with no gateway endpoint. This follows the geoboundaries-catalog pattern but
  has **not been run yet**. Watch its first run. The role ARN form
  `arn:aws:iam::<id>:role/FullAccess` is copied from pergamino and is unverified
  for portolan-mirrors.
- The first push (2026-12-02) started Publish. That run failed at
  `check_sync.py --data-only`, because the bucket has no data yet. It
  uploaded nothing. Expect the same failure until Step 3 is done and the
  credentials exist.
- Action SHAs were copied from the template and pergamino. The `setup-python`
  pin `6d4fd22b…` came from the template's ci.yml, labelled v7. Confirm it
  resolves on the first CI run.

`.github/workflows/release-watch.yml` runs weekly. It opens one issue when GEM
lists a newer release than `tools/sources.json` records, and it checks bucket
drift and the live documented queries.

## Step 5: Known follow-ups (rough priority)

1. **gas-pipelines is behind.** It mirrors November 2025, but GEM's page lists
   October 2026, which was not in the user's download bundle. Ask the user to
   download it. Put the zip and xlsx in `sources/`, delete
   `page_release_at_build` and `page_release_note` from its entry in
   `tools/sources.json`, run `python tools/refresh.py gas-pipelines`, upload,
   and open a PR.
2. **Logo** (blocks grade A): ask the user whether the catalog may show GEM's
   logo. If yes, add `catalog/_assets/` and a root `rel: icon` link via
   `tools/make_catalog.py`. Otherwise use a neutral mark.
3. **Register** the catalog with the `register-catalog` skill after it is live.
4. Collection `summaries` (stac-check notes), and real temporal extents. Each
   is currently the single release date.
5. `tests/test_styles.py` and `tools/thumbnail.py` read only the main
   GeoParquet. The coal-mines boundaries layer works around this. Generalise
   them to read a per-layer data asset.
6. `tools/refresh.py` ignores coal-mines `extra_files` (the boundaries zip)
   and sets `release_date` to the first of the month. Handle both when that
   tracker next updates.
7. CI's `CI_LIGHT` run skips the data-dependent style and query checks. The
   weekly drift job covers queries live. Consider a style check against live
   GeoParquet too.
8. The "top 25 values" lists in `collection.json` column descriptions order
   tied counts differently on each run. Add a secondary sort key so a rebuild
   gives no diff.
9. Gas tiles stop at z9 and LNG tiles at z7, set by tylertoo `auto`. Fine for
   now; revisit if people zoom in on routes.

## Step 6: Next collections

The user wants more layers after trying these four. Candidates and notes are
in `tools/sources.json` (`"built": false`). To add one, follow "Adding a
collection" in `AGENTS.md`. Licensing traps to respect:

- **Global Methane Emitters Tracker:** never mirror the "Plumes" tab (CC
  BY-NC-SA 4.0 plus Carbon Mapper terms). The other tabs are CC BY 4.0.
- **Solar tracker:** the same TransitionZero and wiki-solar caveat as
  power-plants.
- The oil-gas extraction tracker has WKT field outlines for 1,110 of 7,673
  fields. That makes a good polygon layer.
- The ownership tracker and LNG carriers have no geometry. They become
  table-only collections, with joins documented in each AGENTS.md.

Use Sonnet subagents for builders where possible (user preference). Give each
one the full brief. The pattern used here is one builder per collection with
shared code in `tools/gemcommon.py`. Each builder must pass `test_styles.py` and
`test_queries.py`, have at least 3 styles (5 or more when the data supports
them), and use a palette distinct from its siblings.

## Context on decisions (so you don't undo them)

- Link to GEM tracker pages only. **Never** add a `source` asset for a GEM
  file, and never upload anything from `sources/`. The user asked for this
  explicitly.
- GEM's license is CC BY 4.0. The user checked: the website, the download
  form checkbox and the workbook About sheets all agree. Downloads need GEM's
  registration form, so CI cannot fetch them. Refresh stays human-in-the-loop
  by design.
- The template's stac-check dialect-crash exemption was removed because it
  expired: upstream is fixed. `test_links.py` resolves data hrefs against
  `data_dir`. `test_upload_data.py` bars `.tif`, `.xlsx`, `.zip` and `.gpkg`.
