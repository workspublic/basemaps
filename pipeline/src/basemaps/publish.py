"""Publish verified archives to R2 and choose which one is live.

R2 holds dated archives plus `pointers.json`, which names the latest and
previous build of each tileset. The Worker serves only the builds listed there.
Dated URLs are cached as immutable, so a live build is never overwritten.

All access goes through rclone. Anything unexpected is an error, never an
empty result: treating a failed read as "no pointers yet" would let the next
write throw away the real ones.
"""

import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from basemaps import tiles
from basemaps.builds import SCHEMA_MAJOR
from basemaps.config import R2Settings

POINTERS_KEY = "pointers.json"
PRODUCTION_TILESET = "protomaps"

_DATED = re.compile(r"(\d{8})\.pmtiles")
_DATE = re.compile(r"\d{8}")
_DIRECTORY_NOT_FOUND = 3  # rclone exit code


class PublishError(Exception):
    pass


@dataclass(frozen=True)
class Remote:
    """Where rclone reads and writes."""

    root: str  # "r2:<bucket>", or a plain directory in tests
    env: dict[str, str] = field(default_factory=dict, repr=False)  # credentials

    def path(self, key: str) -> str:
        return f"{self.root}/{key}"


def r2_remote(settings: R2Settings, endpoint: str | None = None) -> Remote:
    """An rclone remote configured through the environment, with no config file.

    Credentials stay out of the command line, where other processes could see them.
    """
    options = {
        "TYPE": "s3",
        "PROVIDER": "Cloudflare",
        "ACCESS_KEY_ID": settings.access_key_id,
        "SECRET_ACCESS_KEY": settings.secret_access_key,
        "ENDPOINT": endpoint
        or f"https://{settings.account_id}.r2.cloudflarestorage.com",
        # A token limited to one bucket isn't allowed to check or create buckets
        "NO_CHECK_BUCKET": "true",
    }
    env = {f"RCLONE_CONFIG_R2_{key}": value for key, value in options.items()}
    env["RCLONE_CONFIG"] = os.devnull  # ignore the user's own rclone config
    return Remote(root=f"r2:{settings.bucket}", env=env)


def tileset(region: Path) -> str:
    """The tileset a region publishes to.

    Only the real region can publish to `protomaps`. A test region gets its own
    tileset, so trying things out can't touch what styles point at.
    """
    if region.resolve() == tiles.DEFAULT_REGION.resolve():
        return PRODUCTION_TILESET
    return f"{PRODUCTION_TILESET}-{region.stem}"


def pointer_name(name: str) -> str:
    return f"{name}/v{SCHEMA_MAJOR}"


def prefix(name: str) -> str:
    return f"tiles/{pointer_name(name)}"


def _rclone(
    remote: Remote,
    *args: str,
    stdin: bytes | None = None,
    show_output: bool = False,
    allow_exit: tuple[int, ...] = (),
) -> bytes | None:
    """Run rclone. Returns None for an exit code listed in `allow_exit`."""
    try:
        result = subprocess.run(
            ["rclone", *args],
            env={**os.environ, **remote.env},
            input=stdin,
            capture_output=not show_output,
        )
    except FileNotFoundError as error:
        raise PublishError("rclone not found on PATH (run `mise install`)") from error
    if result.returncode in allow_exit:
        return None
    if result.returncode != 0:
        detail = (result.stderr or b"").decode(errors="replace").strip()[-800:]
        raise PublishError(f"rclone {args[0]} failed (exit {result.returncode}): {detail}")
    return result.stdout or b""


def list_files(remote: Remote, folder: str, hashes: bool = False) -> dict[str, dict]:
    """Files directly in a folder, by name. A missing folder is empty."""
    options = ["--hash", "--hash-type=md5"] if hashes else []
    output = _rclone(
        remote,
        "lsjson",
        "--files-only",
        *options,
        remote.path(folder),
        allow_exit=(_DIRECTORY_NOT_FOUND,),
    )
    if output is None:
        return {}
    return {entry["Name"]: entry for entry in json.loads(output)}


def read_pointers(remote: Remote) -> dict[str, dict[str, str]]:
    if POINTERS_KEY not in list_files(remote, ""):
        return {}
    raw = _rclone(remote, "cat", remote.path(POINTERS_KEY))
    try:
        pointers = json.loads(raw)
        for entry in pointers.values():
            dates = [entry["latest"], entry.get("previous", entry["latest"])]
            if not all(_DATE.fullmatch(date) for date in dates):
                raise ValueError("not a YYYYMMDD date")
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        raise PublishError(
            f"{POINTERS_KEY} in the bucket is malformed ({error}); fix it by hand"
        ) from error
    return pointers


def _write_pointers(remote: Remote, pointers: dict) -> None:
    body = (json.dumps(pointers, indent=2, sort_keys=True) + "\n").encode()
    _rclone(remote, "rcat", remote.path(POINTERS_KEY), stdin=body)
    if read_pointers(remote) != pointers:
        raise PublishError(f"{POINTERS_KEY} does not read back as written")


def _fingerprint(path: Path) -> tuple[int, str]:
    with path.open("rb") as file:
        digest = hashlib.file_digest(file, "md5").hexdigest()
    return path.stat().st_size, digest


def _remote_fingerprint(entry: dict) -> tuple[int, str | None]:
    return entry["Size"], (entry.get("Hashes") or {}).get("md5")


def _confirm(remote: Remote, name: str, date: str, source: Path) -> None:
    """Check that the uploaded object is the verified local file."""
    key = f"{prefix(name)}/{date}.pmtiles"
    entry = list_files(remote, prefix(name), hashes=True).get(f"{date}.pmtiles")
    if entry is None:
        raise PublishError(f"{key} is not in the bucket; run `upload` first")
    if _remote_fingerprint(entry) != _fingerprint(source):
        raise PublishError(f"{key} in the bucket differs from {source}")


def _require(source: Path) -> None:
    if not source.is_file():
        raise PublishError(f"No verified archive at {source}; run `verify` first")


def upload(remote: Remote, source: Path, name: str, date: str) -> bool:
    """Upload a verified archive. Returns False if it was already there."""
    _require(source)
    key = f"{prefix(name)}/{date}.pmtiles"
    existing = list_files(remote, prefix(name), hashes=True).get(f"{date}.pmtiles")
    if existing:
        if _remote_fingerprint(existing) == _fingerprint(source):
            return False
        if date in read_pointers(remote).get(pointer_name(name), {}).values():
            raise PublishError(
                f"{key} is live and differs from {source}. Its URLs are cached as "
                "immutable, so it won't be overwritten; build a different date."
            )
    _rclone(
        remote,
        "copyto",
        "--ignore-times",  # already decided above that it needs uploading
        "--s3-chunk-size=64M",
        "--s3-upload-concurrency=8",
        "--stats=30s",
        "--stats-one-line",
        "--stats-log-level=NOTICE",
        str(source),
        remote.path(key),
        show_output=True,
    )
    _confirm(remote, name, date, source)
    return True


def promote(remote: Remote, source: Path, name: str, date: str) -> dict[str, str]:
    """Make an uploaded build the latest; the old latest becomes previous."""
    _require(source)
    _confirm(remote, name, date, source)
    pointers = read_pointers(remote)
    current = pointers.get(pointer_name(name))
    if current and current["latest"] == date:
        return current  # keep `previous` as it is
    if current and date < current["latest"]:
        raise PublishError(
            f"{date} is older than the latest build {current['latest']}; "
            "use `rollback` to return to the previous build"
        )
    entry = {"latest": date}
    if current:
        entry["previous"] = current["latest"]
    _write_pointers(remote, {**pointers, pointer_name(name): entry})
    return entry


def rollback(remote: Remote, name: str) -> dict[str, str]:
    """Swap latest and previous."""
    pointers = read_pointers(remote)
    current = pointers.get(pointer_name(name), {})
    if "previous" not in current:
        raise PublishError(f"{pointer_name(name)} has no previous build to return to")
    if f"{current['previous']}.pmtiles" not in list_files(remote, prefix(name)):
        raise PublishError(f"Previous build {current['previous']} is not in the bucket")
    entry = {"latest": current["previous"], "previous": current["latest"]}
    _write_pointers(remote, {**pointers, pointer_name(name): entry})
    return entry


def prune(remote: Remote, name: str, dry_run: bool = False) -> list[str]:
    """Delete this tileset's builds that are no longer wanted.

    Keeps latest and previous, and anything newer than latest (uploaded but not
    promoted yet). Nothing is ever deleted just because of its age.
    """
    current = read_pointers(remote).get(pointer_name(name))
    if not current:
        raise PublishError(f"Nothing promoted for {pointer_name(name)}; not pruning")
    files = list_files(remote, prefix(name))
    if f"{current['latest']}.pmtiles" not in files:
        raise PublishError(
            f"Latest build {current['latest']} is not in the bucket; not pruning"
        )
    keep = set(current.values())
    doomed = [
        f"{prefix(name)}/{filename}"
        for filename in sorted(files)
        if (match := _DATED.fullmatch(filename))
        and match[1] not in keep
        and match[1] < current["latest"]
    ]
    if not dry_run:
        for key in doomed:
            _rclone(remote, "deletefile", remote.path(key))
    return doomed
