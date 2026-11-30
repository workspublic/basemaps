# regions

Extraction regions passed to `pmtiles extract --region`. Rebuild with `mise run region`; the outputs are committed.

- `build_region.sql`: DuckDB spatial script that derives the regions from Census cartographic state boundaries
- `us.geojson`: **not the U.S. boundary.** It is a coverage area: states, DC and territories buffered by 50 km, with interior holes filled, then simplified. The buffer distance is `buffer_m` in `build_region.sql`.
- `dc.geojson`: the DC boundary (simplified, unbuffered), for local test runs
- `*.checks.json`: tiles that a build of that region must or must not contain, and its minimum size. Used by `basemaps verify`; edited by hand.
