"""A log of publishing runs, kept in the bucket beside the builds.

Each run writes one single-line JSON file under `logs/runs/`, so runs never
contend over a shared file and `rclone cat` of the folder is JSON Lines.
The Worker doesn't serve `logs/`, so the log stays private.
"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

from basemaps import publish, tiles
from basemaps.builds import BuildError, load_build

LOG_PREFIX = "logs/runs"
_DIRECTORY_NOT_FOUND = 3  # rclone exit code


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_record(
    remote: publish.Remote,
    data_dir: Path | None,
    region: Path,
    result: str,
    started_at: str | None,
) -> dict:
    """Describe this run from the environment, the data dir and the bucket."""
    env = os.environ
    name = publish.tileset(region)
    build = None
    archive_bytes = None
    if data_dir is not None:
        try:
            chosen = load_build(data_dir)
        except BuildError:
            chosen = None  # failed before a build was chosen
        if chosen is not None:
            build = {"date": chosen.date, "version": chosen.version, "source_bytes": chosen.size}
            merged = tiles.outputs(data_dir, chosen, region).merged
            if merged.is_file():
                archive_bytes = merged.stat().st_size
    run_id = env.get("GITHUB_RUN_ID")
    return {
        "started_at": started_at,
        "finished_at": _now(),
        "result": result,
        "tileset": publish.pointer_name(name),
        "build": build,
        "archive_bytes": archive_bytes,
        "pointer_after": publish.read_pointers(remote).get(publish.pointer_name(name)),
        "run_id": run_id,
        "run_url": (
            f"{env['GITHUB_SERVER_URL']}/{env['GITHUB_REPOSITORY']}/actions/runs/{run_id}"
            if run_id and "GITHUB_SERVER_URL" in env and "GITHUB_REPOSITORY" in env
            else None
        ),
        "event": env.get("GITHUB_EVENT_NAME", "local"),
        "actor": env.get("GITHUB_TRIGGERING_ACTOR"),
        "commit": env.get("GITHUB_SHA"),
    }


def write(remote: publish.Remote, record: dict) -> str:
    stamp = record["finished_at"].replace("-", "").replace(":", "")
    key = f"{LOG_PREFIX}/{stamp}-{record['run_id'] or 'local'}.json"
    body = (json.dumps(record, separators=(",", ":")) + "\n").encode()
    publish._rclone(remote, "rcat", remote.path(key), stdin=body)
    return key


def read(remote: publish.Remote) -> list[dict]:
    """Every logged run, oldest first."""
    output = publish._rclone(
        remote, "cat", remote.path(LOG_PREFIX), allow_exit=(_DIRECTORY_NOT_FOUND,)
    )
    if not output:
        return []
    records = [json.loads(line) for line in output.decode().splitlines() if line.strip()]
    return sorted(records, key=lambda r: r["finished_at"])


def table(records: list[dict]) -> str:
    rows = [("finished (UTC)", "tileset", "result", "build", "GB", "latest/previous after")]
    for r in records:
        pointer = r.get("pointer_after") or {}
        rows.append((
            r["finished_at"].replace("T", " ").removesuffix("Z")[:16],
            r["tileset"],
            r["result"],
            (r.get("build") or {}).get("date", "-"),
            f"{r['archive_bytes'] / 1e9:.1f}" if r.get("archive_bytes") else "-",
            f"{pointer.get('latest', '-')}/{pointer.get('previous', '-')}",
        ))
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return "\n".join("  ".join(cell.ljust(w) for cell, w in zip(row, widths)).rstrip() for row in rows)
