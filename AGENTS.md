<!-- ops-sync:begin — synced from portolan-sdi/portolan-ops. Edit there, not here. -->
# Portolan agent norms

All agents MUST read this document before starting work, with no exceptions, ever. (Claude Code does not read `AGENTS.md` but imports this file via a one-line `CLAUDE.md`.) Most of this content is synced downstream from `portolan-ops`. Put repo-specific instructions in `AGENTS.md`, never in `CLAUDE.md`, which the sync overwrites.

## Ground rules

Agents MUST read the complete contents of [norms](https://github.com/portolan-sdi/portolan-ops/blob/main/norms) and [policies](https://github.com/portolan-sdi/portolan-ops/blob/main/policies/) before starting work, with no exceptions, ever.

The [portolan-spec](https://github.com/portolan-sdi/portolan-spec) repo is the absolute ground truth for the Portolan spec. All other tools are downstream of it.

Before documenting any command, flag, or API, verify that it exists.

Use conventional commits always.

All tickets and PRs MUST follow the [templates](https://github.com/portolan-sdi/portolan-ops/blob/main/templates/).

GitHub applies issue forms only in the web UI. With `gh issue create`, write each form field as a `### <field label>` heading, in the form's order. Include `### Priority` with one of `P0` to `P3` from the [priority rubric](https://github.com/portolan-sdi/portolan-ops/blob/main/norms/repos.md#priority). Pass the form's type label with `--label`, and pass the body with `--body-file`. The writing hook denies a body that skips its form, and issue governance flags one.

## Org-wide facts

The canonical homepage is <https://www.portolan-sdi.org/>. Canonical URLs live in [copy/urls.md](https://github.com/portolan-sdi/portolan-ops/blob/main/copy/urls.md). Do not hardcode variants.

Community discussion happens in the [Portolan Google Group](https://groups.google.com/g/portolan) and the [Portolan channel](https://cloudnativegeo.slack.com/archives/C0A1JBH9529) in Cloud-Native Geo Slack. Planning happens in [org-level GitHub projects](https://github.com/orgs/portolan-sdi/projects/1).

Files between `ops-sync` markers are synced from [portolan-ops](https://github.com/portolan-sdi/portolan-ops). They are overwritten on every sync run. To change one, edit it in portolan-ops.

One canonical home per fact. If a value like a color, URL, or policy line exists in portolan-ops, link to it rather than copying it.
<!-- ops-sync:end -->

> **Unfinished work: read [HANDOFF.md](HANDOFF.md) before anything else.** It
> lists what remains (push, Source Cooperative publish, CI credentials, gas
> refresh, next collections) and the decisions not to undo. Delete HANDOFF.md
> and this note when it is done.

## This Repository

The git-backed Portolan mirror of Global Energy Monitor tracker releases,
published to `s3://portolan-mirrors/global-energy-monitor` and served at
https://data.source.coop/portolan-mirrors/global-energy-monitor.

### The publish boundary

`catalog/` is the published catalog. Everything in it is published, and
nothing outside it ever is. Data is staged in `staging/publish/` and uploaded
by `tools/upload_data.py`, whose suffix allow-list admits only `.parquet` and
`.pmtiles`. Never move a file into `catalog/` to make it publish.

### GEM's original files are never published

The user decided that collections link to GEM's tracker pages and never
rehost the xlsx or zip downloads. Do not add a `source`-role asset pointing at
a GEM file, do not upload anything from `sources/`, and do not widen the
upload allow-list. `sources/` is gitignored.

### How metadata reaches the bucket: publish on merge

`.github/workflows/publish.yml` runs `tools/publish.py --confirm` on every
push to `main` that changes `catalog/**`, using Source Cooperative OIDC (repo
variable `SOURCE_SA_ID`, environment `source-coop`). Before uploading it runs
`tools/check_sync.py --data-only`, which refuses to publish metadata whose data
assets are not already in the bucket. Data uploads are manual
(`tools/upload_data.py --confirm`), because GEM downloads are form-gated and CI
cannot fetch them. This repository publishes with `tools/publish.py`, not
`portolan push`.

### Generated files: edit the generator

Every file under `catalog/` is generated. Edit the generator, never the output:

- `catalog/catalog.json`, `catalog/README.md`, `catalog/AGENTS.md`:
  `tools/make_catalog.py`
- `catalog/<id>/**`: `tools/collections/build_<id>.py`, using shared code in
  `tools/gemcommon.py` (providers, links, checksums, README skeleton)
- the tracker registry: `tools/sources.json`

### Builders must not hardcode data

A builder computes every number its docs quote at build time and reads
release names from `tools/sources.json`, so `tools/refresh.py` can rebuild a
new GEM release with no edits. `tests/test_styles.py` fails when a legend class
has no rows; `tests/test_queries.py` runs every ```sql fence in the published
docs (locally against `staging/publish/`, or live with `GEM_QUERY_REMOTE=1`).

### Tiling

Use tylertoo for PMTiles, not tippecanoe (maintainer decision). Record the
command in the collection's AGENTS.md.

### Adding a collection

1. Set `"built": true` and fill in `release_date`, `file_pattern` and `citation`
   in `tools/sources.json`.
2. Copy the closest builder (points: `build_lng-terminals.py`; lines:
   `build_gas-pipelines.py`; two layers: `build_coal_mines.py`) to
   `tools/collections/build_<id>.py`.
3. Give it at least 3 styles (5 or more when the data supports them), a palette
   distinct from its siblings, and a `match` or `step` colour on a circle or fill
   layer for the browser legend.
4. Run the builder, `tools/make_catalog.py` and `tests/run_all.py`.

### Licensing carve-outs

All data here is CC BY 4.0, with two notes GEM itself makes. TransitionZero
(CC BY-NC 4.0) and wiki-solar (proprietary) derived solar rows are flagged in
power-plants. The Global Methane Emitters Tracker "Plumes" tab is CC
BY-NC-SA 4.0 plus Carbon Mapper terms: never mirror that tab.

### The conformance allow-list

`ACCEPTED` in `tests/test_conformance.py` ships empty. Never add an entry
without a row in `docs/conformance.md` and a tracking issue.
