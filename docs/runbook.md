# Runbook

What to do when the basemap stops updating. Nothing here is urgent: the Worker keeps serving the last published build indefinitely, so a missed month means slightly older map data, not a broken map.

## How updates normally happen

1. At noon UTC on the 1st of each month, the `basemaps-trigger` Worker on Cloudflare starts the **Build tiles** workflow on GitHub (`region=us`, `dry_run=false`).
2. The workflow builds, verifies, uploads, promotes, smoke-tests the live site and prunes old builds (about 20 minutes).
3. Its last step pings Healthchecks.io. If no ping arrives within 2 days of the 1st, or the workflow reports a failure, Healthchecks emails you.

## When the alert fires

Open the [Actions tab](https://github.com/workspublic/basemaps/actions/workflows/build-tiles.yml) and find the run from the 1st.

**No run on the 1st:** the trigger didn't start it.

- In Cloudflare, open **Workers & Pages → basemaps-trigger → Logs** and look at the 1st around 12:00 UTC.
- `401 Bad credentials`, or a `GITHUB_TOKEN` error: the token expired or was revoked. [Renew it](#renew-the-trigger-token).
- `403` or `404`: the token lacks access to the repo, or the repo or workflow file was renamed. Check the token's repository and permissions, and `GITHUB_REPO`/`WORKFLOW` in `trigger/wrangler.toml`.
- No log entry at all: check the Worker still exists and its cron trigger is listed under **Settings → Triggers**. Redeploy with `pnpm run deploy` in `trigger/`.

**A run that failed:** open it and look at the first failed step.

| Step | Likely cause | What to do |
| --- | --- | --- |
| Check publishing settings | A secret or variable was deleted | Re-add it (see the README's setup checklist) |
| Find build | Protomaps' listing changed, its newest build is over 7 days old, or it moved to a new schema major version | Check [maps.protomaps.com/builds](https://maps.protomaps.com/builds). A new schema (v5) is a deliberate project: new tile paths and styles, not a quick fix |
| Extract | Protomaps' server was down or slow | [Start a build by hand](#start-a-build-by-hand) later |
| Verify | The build is missing expected tiles or metadata | Read the listed problems. An upstream bug usually clears in a day or two; otherwise update `regions/us.checks.json` if the check itself is wrong |
| Upload, Promote, Prune | R2 token revoked, or R2 trouble | Check the R2 API token in Cloudflare; replace the `R2_*` secrets if needed |
| Smoke test | The live site misbehaves after promote | Check the listed problems. If the new build is bad, [roll back](#roll-back) |

**A run that passed but no ping arrived:** the `HEALTHCHECKS_PING_URL` secret is missing or wrong, or the ping step failed. Fix the secret; the next run will ping.

## Renew the trigger token

The token expires after a year. GitHub emails a reminder before it does.

1. On GitHub: **Settings → Developer settings → Personal access tokens → Fine-grained tokens**. Regenerate `workspublic-basemaps-trigger`, or create a new one: resource owner `workspublic`, only the `basemaps` repository, **Actions: Read and write**, 1-year expiry.
2. From `trigger/`: `pnpm exec wrangler secret put GITHUB_TOKEN`, and paste it.
3. If the 1st has passed, [start a build by hand](#start-a-build-by-hand).
4. Set a reminder for a couple of weeks before the new expiry date.

## Start a build by hand

```sh
gh workflow run build-tiles.yml -f region=us -f dry_run=false
```

Or use **Run workflow** on the Actions tab, with region `us` and dry run unticked. This works even when the trigger token has lapsed, because it uses your own GitHub login.

## Roll back

If a published build is bad, swap latest and previous (needs the `R2_*` values in `.env`):

```sh
uv run --project pipeline basemaps rollback
```

Clients follow within about 6 minutes (`latest/` tiles within a day). The bad build stays in R2 as `previous` until the next promote replaces it.

## Worker request limit

The tile Worker is on Cloudflare's Workers Free plan: 100,000 requests a day, after which requests fail until midnight UTC (Error 1027). Check **Workers & Pages → basemaps → Metrics** now and then. If daily requests approach the limit, switch to Workers Paid ($5 a month).
