# dataviz-dark

A dark basemap that stays out of the way of data drawn on top of it.

- `style.json` is the style. Edit it directly, in Maputnik, or by asking Claude.
- `upstream.json` is where it started: stock Protomaps `black` from `@protomaps/basemaps` 5.7.2, rendered by `scripts/materialize.ts`. Don't edit it. `git diff --no-index upstream.json style.json` shows everything changed since.

Labels are IBM Plex Sans, in English (`name:en`, falling back to `name`).

Published at `/styles/dataviz-dark/v1/style.json`.
