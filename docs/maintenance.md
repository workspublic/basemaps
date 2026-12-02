# Maintenance

Routine upkeep. For what to do when something breaks, see the [runbook](runbook.md).

The project is built to run unattended: monthly builds start themselves, the missed-build alert emails you if one doesn't publish, and the last good build keeps serving meanwhile. So no email means nothing needs doing.

## Calendar

| When | Task | Effort |
| --- | --- | --- |
| Every few months | [Check usage and costs](#check-usage-and-costs) | 5 minutes |
| Late November each year | Renew the trigger's GitHub token before it expires on December 3 ([steps](runbook.md#renew-the-trigger-token)) | 5 minutes |
| Once a year | [Update dependencies](#update-dependencies) | about an hour |
| Once a year | [Check for upstream changes](#check-for-upstream-changes) | 15 minutes |
| Rarely | [Refresh the region boundaries](#refresh-the-region-boundaries) | 15 minutes |

Things that need no upkeep: the R2 API token (no expiry), the Healthchecks.io check, and the DC test tileset (it only changes when you publish it).

## Check usage and costs

- **Worker requests:** Cloudflare, **Workers & Pages → basemaps → Metrics**. The Free plan allows 100,000 a day; above that, requests fail until midnight UTC. If busy days get past about half of that, switch to Workers Paid ($5 a month).
- **R2:** Cloudflare, **R2 → Overview**. Expect about 37 GB stored (two US builds plus two small DC builds), about $0.40 a month. More than that suggests `prune` isn't running. The account's budget alert (**Billing → Billable Usage**) emails if spend passes its threshold.
- **Build history:** `uv run --project pipeline basemaps history` should show one successful `protomaps-us` run a month.

## Update dependencies

Nothing breaks if this is skipped for a while; versions are pinned, so builds stay reproducible. Updating once a year keeps the jumps small.

1. **Tools** in `mise.toml` (pmtiles, rclone, duckdb, node, pnpm, python, uv): bump versions, `mise install`.
2. **Pipeline:** `uv lock --upgrade --directory pipeline`, then `uv run --directory pipeline pytest`.
3. **Workers:** in `worker/` and `trigger/`, `pnpm update --latest`, bump `compatibility_date` in `wrangler.toml`, then `pnpm run check`.
4. **GitHub Actions:** update the pinned commits of `actions/checkout` and `jdx/mise-action` in `.github/workflows/build-tiles.yml` (keep the version comment beside each), and mise-action's `version`. Lint with `mise exec actionlint@latest shellcheck@latest -- actionlint .github/workflows/build-tiles.yml`.
5. Commit, push, deploy both Workers (`pnpm run deploy` in each), then run a DC publish to test the whole path: `gh workflow run build-tiles.yml -f region=dc -f dry_run=false`.

## Check for upstream changes

- **Protomaps tile schema:** builds are pinned to schema major version 4. When Protomaps announces v5, the pipeline stops at **Find build** with a schema error rather than publishing it. Moving to v5 is a deliberate project: a new `tiles/protomaps-us/v5/` path, new style major versions, and a transition period serving both.
- **Protomaps build listing:** if its format or location changes, **Find build** fails with a "listing format changed" error. Fix `pipeline/src/basemaps/builds.py`.
- **Stock Protomaps Worker:** compare the vendored commit in [worker/vendor/protomaps/UPSTREAM.md](../worker/vendor/protomaps/UPSTREAM.md) with upstream's `serverless/` folder. Re-copy only for a fix or feature worth having; the file explains how.

## Refresh the region boundaries

`regions/us.geojson` comes from the Census Bureau's 2025 cartographic state boundaries, buffered by 50 km. State and territory outlines barely change, and the buffer absorbs small edits, so a refresh is only worth doing for a real boundary change.

1. Change the year in the Census URL and folder names in `mise.toml`'s `region` task (and the shapefile name in `regions/build_region.sql`).
2. `mise run region`, then compare the new `regions/us.geojson` with the old one: the polygon count and size should be close.
3. Commit; the next build uses it.
