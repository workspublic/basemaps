# styles

MapLibre styles for the basemap, one folder per style. Each style is a plain style JSON file, edited directly.

- `dataviz-dark/`: dark style for data visualization, started from Protomaps `black`
- `scripts/`: shared tooling

## Starting a new style from a Protomaps flavor

```sh
pnpm install
pnpm materialize --flavor black --name <style> --host basemaps.workspublic.co --out <style>/upstream.json
cp <style>/upstream.json <style>/style.json
```

Commit both files unchanged first, so the first real edit has a clean diff. `upstream.json` stays as it is; it's the base for comparing and for merging in a later Protomaps release.

Stock Protomaps styles use Noto Sans; change the fonts to the IBM Plex Sans names (see Publishing) if the new style should match. `--host` defaults to `$BASEMAPS_HOST`. The style uses full URLs rather than a placeholder so that Maputnik and QGIS can load the file as it is.

## Editing a style

```sh
pnpm maputnik dataviz-dark   # then open http://localhost:8888
```

This runs [Maputnik](https://maplibre.org/maputnik/) in Docker on the style. Every change in Maputnik is saved to `style.json`, and Maputnik reloads when `style.json` changes on disk. So you can edit in Maputnik's UI, or ask Claude (or any editor) to change `style.json`, and both see each other's changes. Avoid doing both at the same moment: whichever saves last wins.

How it works: Maputnik's own file watching stops working when an editor replaces the file instead of writing into it, as many do. So Maputnik edits a copy in a temporary folder, and `scripts/maputnik.ts` syncs the copy and `style.json` both ways. Maputnik's saves reach `style.json` in the canonical format. Set `MAPUTNIK_PORT` to use a port other than 8888.

Each style has an `id` matching its folder name; Maputnik saves by it, and would make up a random one without it.

## Checking a style

```sh
pnpm check   # validates every style and checks its formatting
pnpm fmt     # rewrites files into the canonical formatting
```

Formatting is the style spec's own `format()`: keys in a fixed order, short arrays on one line. Maputnik and editors save JSON their own way, so run `pnpm fmt` before committing to keep diffs to real changes.

## Publishing

From the repo root, with the R2 settings in `.env`:

```sh
uv run --project pipeline basemaps publish-fonts                # once, or when the pinned fonts change
uv run --project pipeline basemaps publish-style dataviz-dark   # after each change
```

`publish-style` runs `pnpm check` first, then uploads `style.json` and everything in `sprites/` to `styles/<style>/v1/`, replacing what's there. The Worker serves it at `/styles/<style>/v1/style.json` with a 5-minute cache. `upstream.json` stays local.

Fonts are IBM Plex Sans (Regular, Medium and Italic), from a pinned release of [IBM/plex](https://github.com/IBM/plex) under the SIL Open Font License, published as `/fonts/LICENSE-IBM-Plex-Sans.txt`. MapLibre can't use font files directly, so `publish-fonts` converts them to glyph files with `build_pbf_glyphs` (installed by `mise install`; on Apple silicon it runs under Rosetta). The release and its checksum are in `pipeline/src/basemaps/assets.py`; the download is kept in `$DATA_DIR/80_fonts/`. QGIS draws labels with installed fonts instead, so install IBM Plex Sans locally to see them there.
