# worker

Cloudflare Worker that serves tiles, styles and fonts from R2. Not built yet (phase 1, step 8).

- `vendor/protomaps/`: the stock Protomaps Worker sources, copied unmodified from a pinned commit
- `src/router.ts`: resolves `latest.json`, gates requests to known builds, serves styles and fonts
