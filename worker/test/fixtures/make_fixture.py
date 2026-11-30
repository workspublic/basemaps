"""Rebuild tiny.pmtiles, a made-up two-tile archive for the Worker tests.

Needs the pmtiles CLI. From the repo root: python worker/test/fixtures/make_fixture.py
"""

import gzip
import sqlite3
import subprocess
import tempfile
from pathlib import Path



def tile(layer: bytes) -> bytes:
    """A gzipped vector tile holding one empty layer with a one-letter name."""
    return gzip.compress(bytes([0x1A, 0x05, 0x78, 0x02, 0x0A, 0x01]) + layer, mtime=0)


METADATA = {
    "format": "pbf",
    "minzoom": "0",
    "maxzoom": "1",
    "bounds": "-180,-85,180,85",
    "json": '{"vector_layers": [{"id": "t", "fields": {}}]}',
}

with tempfile.TemporaryDirectory() as folder:
    mbtiles = Path(folder) / "tiny.mbtiles"
    with sqlite3.connect(mbtiles) as db:
        db.execute("CREATE TABLE metadata (name TEXT, value TEXT)")
        db.execute(
            "CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, "
            "tile_row INTEGER, tile_data BLOB)"
        )
        db.executemany("INSERT INTO metadata VALUES (?, ?)", METADATA.items())
        # Tiles 0/0/0 and 1/0/0. MBTiles counts rows from the bottom. They must
        # differ: identical neighbors get merged and the header's maxzoom is lost.
        db.executemany(
            "INSERT INTO tiles VALUES (?, ?, ?, ?)",
            [(0, 0, 0, tile(b"t")), (1, 0, 1, tile(b"u"))],
        )
    output = Path(__file__).with_name("tiny.pmtiles")
    output.unlink(missing_ok=True)
    subprocess.run(["pmtiles", "convert", str(mbtiles), str(output)], check=True)
    print(f"Wrote {output} ({output.stat().st_size} bytes)")
