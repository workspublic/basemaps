# trigger

Cloudflare Worker that starts the monthly basemap build. At noon UTC on the 1st it asks GitHub to run the **Build tiles** workflow with `region=us` and `dry_run=false`.

GitHub disables `schedule` triggers in public repos after 60 days without activity, so the schedule lives here instead. It is a separate Worker from the tile server so the public-facing Worker never holds a GitHub token. It has no URL.

Settings are in [wrangler.toml](wrangler.toml), except the token, which is a Worker secret.

## Token

A fine-grained personal access token (GitHub **Settings → Developer settings → Personal access tokens → Fine-grained tokens**):

- Name: `workspublic-basemaps-trigger`
- Resource owner: `workspublic`
- Expiration: 1 year
- Repository access: only `workspublic/basemaps`
- Permissions: **Actions: Read and write** (Metadata: Read is added automatically)

If the organization requires approval for fine-grained tokens, approve it under the organization's **Settings → Personal access tokens → Pending requests**.

## Deploy

From `trigger/`:

```sh
pnpm install
pnpm run deploy
pnpm exec wrangler secret put GITHUB_TOKEN   # paste the token
```

## Test

`pnpm test` checks the request it sends, with GitHub faked.

To test the real thing with your token, run it locally. With the values in `.dev.vars.example` it starts a DC dry run, which publishes nothing:

```sh
cp .dev.vars.example .dev.vars    # then paste the token into GITHUB_TOKEN
pnpm run dev
curl "http://localhost:8787/__scheduled?cron=0+12+1+*+*"   # in another terminal
gh run list --workflow build-tiles.yml --limit 1           # a new run should appear
rm .dev.vars
```

When it fails, see [docs/runbook.md](../docs/runbook.md).
