"""Extract from the remote planet build and merge, using the pmtiles CLI.

`pmtiles extract` takes one region and one zoom range at a time, so the
basemap is two disjoint extracts merged together: the whole planet at low
zooms, and the region at high zooms.
"""

import subprocess
from dataclasses import dataclass
from pathlib import Path

from basemaps.builds import Build

# Highest zoom that covers the whole planet; the region takes over above it.
WORLD_MAX_ZOOM = 7
SOURCE_MAX_ZOOM = 15

# A coverage area (U.S. plus a 50 km buffer), not the boundary: see regions/README.md
DEFAULT_REGION = Path(__file__).resolve().parents[3] / "regions" / "us.geojson"
DEFAULT_DOWNLOAD_THREADS = 8


class TileError(Exception):
    pass


@dataclass(frozen=True)
class Outputs:
    """File locations for one build and region.

    The region is part of every name that depends on it, so a test build can't
    be mistaken for the real one.
    """

    world: Path
    region: Path
    merged: Path
    verified: Path


def outputs(data_dir: Path, build: Build, region: Path) -> Outputs:
    extract_dir = data_dir / "10_extract"
    return Outputs(
        world=extract_dir / f"{build.date}-world-z0-{WORLD_MAX_ZOOM}.pmtiles",
        region=extract_dir
        / f"{build.date}-{region.stem}-z{WORLD_MAX_ZOOM + 1}-{SOURCE_MAX_ZOOM}.pmtiles",
        merged=data_dir / "20_merged" / f"{build.date}-{region.stem}.pmtiles",
        verified=data_dir / "30_verified" / f"{build.date}-{region.stem}.pmtiles",
    )


def run_pmtiles(*args: str) -> None:
    """Run the pmtiles CLI, letting its progress output through."""
    try:
        subprocess.run(["pmtiles", *args], check=True)
    except FileNotFoundError as error:
        raise TileError("pmtiles not found on PATH (run `mise install`)") from error
    except subprocess.CalledProcessError as error:
        raise TileError(f"pmtiles {args[0]} failed (exit {error.returncode})") from error


def _write_atomically(output: Path, *args: str) -> None:
    """Run a pmtiles command whose last argument is the output file.

    The file appears under its real name only if the command succeeds.
    """
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_name(f"{output.stem}.partial{output.suffix}")
    partial.unlink(missing_ok=True)
    output.unlink(missing_ok=True)
    run_pmtiles(*args, str(partial))
    partial.replace(output)


def extract(
    data_dir: Path,
    build: Build,
    region: Path,
    download_threads: int = DEFAULT_DOWNLOAD_THREADS,
) -> Outputs:
    if not region.is_file():
        raise TileError(f"Region file not found: {region}")
    files = outputs(data_dir, build, region)
    threads = f"--download-threads={download_threads}"

    print(f"Extracting the planet, z0-{WORLD_MAX_ZOOM}...", flush=True)
    _write_atomically(
        files.world,
        "extract",
        f"--maxzoom={WORLD_MAX_ZOOM}",
        threads,
        build.url,
    )
    print(f"Extracting {region.stem}, z{WORLD_MAX_ZOOM + 1}-{SOURCE_MAX_ZOOM}...", flush=True)
    # pmtiles takes <input> <output>, so flags go first and the output is appended
    _write_atomically(
        files.region,
        "extract",
        f"--region={region}",
        f"--minzoom={WORLD_MAX_ZOOM + 1}",
        threads,
        build.url,
    )
    return files


def merge(data_dir: Path, build: Build, region: Path) -> Outputs:
    files = outputs(data_dir, build, region)
    missing = [p for p in (files.world, files.region) if not p.is_file()]
    if missing:
        names = ", ".join(p.name for p in missing)
        raise TileError(f"Missing {names}; run `extract` with the same region first")
    files.verified.unlink(missing_ok=True)  # it was a pass for the old file
    print("Merging...", flush=True)
    _write_atomically(files.merged, "merge", str(files.world), str(files.region))
    return files
