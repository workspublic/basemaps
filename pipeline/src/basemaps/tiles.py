"""Extract from the remote planet build and merge, using the pmtiles CLI.

`pmtiles extract` takes one region and one zoom range at a time, so the
basemap is two disjoint extracts merged together: the whole planet at low
zooms, and the region at high zooms.
"""

import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from basemaps.builds import Build

# Highest zoom that covers the whole planet; the region takes over above it.
WORLD_MAX_ZOOM = 7
SOURCE_MAX_ZOOM = 15

# A coverage area (U.S. plus a 50 km buffer), not the boundary: see regions/README.md
DEFAULT_REGION = Path(__file__).resolve().parents[3] / "regions" / "us.geojson"
DEFAULT_DOWNLOAD_THREADS = 8

# Without a terminal (as in CI), every progress bar redraw becomes a log line
PROGRESS_EVERY_S = 60
_PROGRESS = re.compile(r"\d+% \|")
_BAR = re.compile(r"\|[^|]*\|")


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


def run_filtered(command: list[str]) -> int:
    """Run a command, passing its output through with progress bars thinned out.

    Log lines pass unchanged. A progress bar is shown at most once a minute,
    plus its last state. (`pmtiles --quiet` would hide error messages too.)
    """
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    shown_at = float("-inf")
    pending = None

    def handle(raw: bytes) -> None:
        nonlocal shown_at, pending
        line = raw.decode(errors="replace").strip()
        if not line:
            return
        if not _PROGRESS.search(line):
            if pending:  # the bar's last state before the log moves on
                print(pending, flush=True)
                pending = None
            print(line, flush=True)
            return
        pending = _BAR.sub("|", line)
        if time.monotonic() - shown_at >= PROGRESS_EVERY_S:
            print(pending, flush=True)
            shown_at, pending = time.monotonic(), None

    buffer = b""
    assert process.stdout is not None
    for chunk in iter(lambda: process.stdout.read1(65536), b""):
        *lines, buffer = re.split(rb"[\r\n]", buffer + chunk)
        for raw in lines:
            handle(raw)
    handle(buffer)
    if pending:
        print(pending, flush=True)
    return process.wait()


def run_pmtiles(*args: str) -> None:
    """Run the pmtiles CLI, showing its output."""
    command = ["pmtiles", *args]
    try:
        if sys.stdout.isatty():
            code = subprocess.run(command).returncode
        else:
            code = run_filtered(command)
    except FileNotFoundError as error:
        raise TileError("pmtiles not found on PATH (run `mise install`)") from error
    if code != 0:
        raise TileError(f"pmtiles {args[0]} failed (exit {code})")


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
