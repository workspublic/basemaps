"""Checks a merged archive must pass before it can be published.

Each region has a `<name>.checks.json` beside its GeoJSON listing tiles that
must be present or absent and the smallest believable file size. A passing
archive is hard-linked into `30_verified/`, which is what `upload` reads.
"""

import json
import math
import os
import subprocess
from pathlib import Path

from basemaps import tiles
from basemaps.builds import SCHEMA_MAJOR, Build


def checks_path(region: Path) -> Path:
    return region.with_suffix(".checks.json")


def tile_xy(lon: float, lat: float, zoom: int) -> tuple[int, int]:
    """Web Mercator tile containing a point."""
    n = 2**zoom
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return x, y


def _capture(*args: str) -> bytes:
    """Run the pmtiles CLI and return its output.

    A failed command is an error, never an empty result: otherwise a broken
    archive would satisfy every "tile is absent" check.
    """
    try:
        return subprocess.run(["pmtiles", *args], check=True, capture_output=True).stdout
    except FileNotFoundError as error:
        raise tiles.TileError("pmtiles not found on PATH (run `mise install`)") from error
    except subprocess.CalledProcessError as error:
        # pmtiles logs errors to stdout in some cases and stderr in others
        output = (error.stderr or b"") + (error.stdout or b"")
        detail = output.decode(errors="replace").strip()[-500:]
        raise tiles.TileError(f"pmtiles {args[0]} failed: {detail}") from error


def header_problems(header: dict, metadata: dict, build: Build) -> list[str]:
    problems = []
    expected = {
        "tile_type": "mvt",
        "tile_compression": "gzip",
        "minzoom": 0,
        "maxzoom": tiles.SOURCE_MAX_ZOOM,
    }
    for key, want in expected.items():
        if header.get(key) != want:
            problems.append(f"header {key} is {header.get(key)!r}, expected {want!r}")
    west, south, east, north = header.get("bounds") or (0, 0, 0, 0)
    if not (west <= -179 and east >= 179 and south <= -85 and north >= 85):
        problems.append(f"bounds {header.get('bounds')} do not cover the planet")
    version = str(metadata.get("version", ""))
    if version.split(".")[0] != str(SCHEMA_MAJOR):
        problems.append(f"schema version {version!r} is not major {SCHEMA_MAJOR}")
    if version != build.version:
        problems.append(
            f"schema version {version!r} differs from build {build.date} ({build.version})"
        )
    if "OpenStreetMap" not in str(metadata.get("attribution", "")):
        problems.append("attribution does not credit OpenStreetMap")
    return problems


def find_problems(archive: Path, build: Build, checks: dict) -> list[str]:
    """Return every failed check, so one run reports all of them."""
    _capture("verify", str(archive))
    header = json.loads(_capture("show", str(archive), "--header-json"))
    metadata = json.loads(_capture("show", str(archive), "--metadata"))
    problems = header_problems(header, metadata, build)

    size_mb = archive.stat().st_size / 1e6
    if size_mb < checks["min_size_mb"]:
        problems.append(
            f"file is {size_mb:,.0f} MB, expected at least {checks['min_size_mb']:,} MB"
        )
    for check in checks["tiles"]:
        zoom = check["zoom"]
        x, y = tile_xy(check["lon"], check["lat"], zoom)
        found = bool(_capture("tile", str(archive), str(zoom), str(x), str(y)))
        if found != check["present"]:
            state = "present" if found else "missing"
            problems.append(f"{check['name']} z{zoom} tile is {state}")
    return problems


def verify(data_dir: Path, build: Build, region: Path) -> Path:
    files = tiles.outputs(data_dir, build, region)
    # Drop any earlier pass first, so a failure never leaves one behind
    files.verified.unlink(missing_ok=True)
    if not files.merged.is_file():
        raise tiles.TileError(f"Missing {files.merged.name}; run `merge` first")
    try:
        checks = json.loads(checks_path(region).read_text())
    except FileNotFoundError as error:
        raise tiles.TileError(f"No checks file: {checks_path(region)}") from error

    problems = find_problems(files.merged, build, checks)
    if problems:
        listing = "\n".join(f"  - {p}" for p in problems)
        raise tiles.TileError(f"{files.merged.name} failed verification:\n{listing}")

    files.verified.parent.mkdir(parents=True, exist_ok=True)
    os.link(files.merged, files.verified)  # no extra disk space
    return files.verified
