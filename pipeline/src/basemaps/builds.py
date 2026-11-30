"""Find a Protomaps daily planet build to extract from.

The whole file is never downloaded (extracts use range requests), so its
published checksum can't be verified here. It is recorded for provenance.
"""

import json
import re
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

LISTING_URL = "https://build-metadata.protomaps.dev/builds.json"
BUILD_BASE_URL = "https://build.protomaps.com/"

# Tile schema major version. Styles and public tile paths depend on it, so
# moving to a new one is a deliberate change, never something a build picks up.
SCHEMA_MAJOR = 4

# Upstream publishes daily; anything older means something has changed.
MAX_AGE_DAYS = 7

_KEY = re.compile(r"(\d{8})\.pmtiles")


class BuildError(Exception):
    pass


@dataclass(frozen=True)
class Build:
    date: str  # YYYYMMDD
    url: str
    size: int
    version: str
    b3sum: str | None


def parse_listing(listing: object) -> list[Build]:
    """Turn the listing JSON into builds, oldest first."""
    if not isinstance(listing, list):
        raise BuildError("Build listing format changed: expected a JSON array")
    builds = []
    for entry in listing:
        if not isinstance(entry, dict):
            raise BuildError("Build listing format changed: expected objects")
        match = _KEY.fullmatch(str(entry.get("key", "")))
        if not match:
            continue
        size, version = entry.get("size"), entry.get("version")
        if not isinstance(size, int) or not isinstance(version, str):
            raise BuildError(
                f"Build listing format changed: {entry['key']} lacks size or version"
            )
        builds.append(
            Build(
                date=match[1],
                url=BUILD_BASE_URL + entry["key"],
                size=size,
                version=version,
                b3sum=entry.get("b3sum"),
            )
        )
    if not builds:
        raise BuildError("Build listing format changed: no YYYYMMDD.pmtiles entries")
    return sorted(builds, key=lambda b: b.date)


def select_build(builds: list[Build], today: date, wanted: str | None = None) -> Build:
    """Pick the requested build, or else the newest one.

    The newest build is never skipped in favor of an older one with the right
    schema: that would quietly rebuild stale data forever.
    """
    if wanted:
        build = next((b for b in builds if b.date == wanted), None)
        if build is None:
            raise BuildError(f"No build dated {wanted} in the listing")
    else:
        build = builds[-1]
        age = (today - datetime.strptime(build.date, "%Y%m%d").date()).days
        if age > MAX_AGE_DAYS:
            raise BuildError(
                f"Newest build {build.date} is {age} days old; "
                "has upstream publishing stopped or moved?"
            )
    if build.version.split(".")[0] != str(SCHEMA_MAJOR):
        raise BuildError(
            f"Build {build.date} has schema {build.version}, expected major "
            f"{SCHEMA_MAJOR}. A new schema needs a new tile path and new styles."
        )
    return build


def check_available(client: httpx.Client, build: Build) -> None:
    """Confirm the file is there, complete, and supports range requests."""
    response = client.head(build.url)
    response.raise_for_status()
    length = response.headers.get("content-length")
    if length != str(build.size):
        raise BuildError(
            f"{build.url} is {length} bytes but the listing says {build.size}"
        )
    if response.headers.get("accept-ranges") != "bytes":
        raise BuildError(f"{build.url} does not accept range requests")


def find_build(wanted: str | None = None) -> Build:
    try:
        with httpx.Client(timeout=30, follow_redirects=True) as client:
            response = client.get(LISTING_URL)
            response.raise_for_status()
            builds = parse_listing(response.json())
            build = select_build(builds, datetime.now(UTC).date(), wanted)
            check_available(client, build)
    except httpx.HTTPError as error:
        raise BuildError(f"Request failed: {error}") from error
    except json.JSONDecodeError as error:
        raise BuildError("Build listing format changed: not valid JSON") from error
    return build


def record_path(data_dir: Path) -> Path:
    """Where the chosen build is recorded for the later steps."""
    return data_dir / "00_meta" / "build.json"


def save_build(build: Build, data_dir: Path) -> Path:
    path = record_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".json.part")
    partial.write_text(json.dumps(asdict(build), indent=2) + "\n")
    partial.replace(path)
    return path


def load_build(data_dir: Path) -> Build:
    """Read the build recorded by `latest-build`."""
    path = record_path(data_dir)
    try:
        return Build(**json.loads(path.read_text()))
    except FileNotFoundError as error:
        raise BuildError(f"{path} not found; run `latest-build` first") from error
    except (json.JSONDecodeError, TypeError) as error:
        raise BuildError(f"{path} is unreadable; run `latest-build` again") from error
