"""Check the live deployment after a promote.

Requests real URLs on the public host, as a client would, and reports every
problem found. Uses the region's checks file for which tiles should exist.
"""

import time
from collections.abc import Callable

import httpx

from basemaps import tiles, verify
from basemaps.publish import pointer_name

# The Worker caches pointers.json for up to a minute per instance
LATEST_WAIT_S = 150
LATEST_POLL_S = 10
UNLISTED_DATE = "19700101"
SMOKE_ORIGIN = "https://smoke-test.invalid"


def _tile_paths(checks: dict) -> list[tuple[dict, str]]:
    paths = []
    for check in checks["tiles"]:
        x, y = verify.tile_xy(check["lon"], check["lat"], check["zoom"])
        paths.append((check, f"{check['zoom']}/{x}/{y}.mvt"))
    return paths


def wait_for_latest(
    client: httpx.Client,
    host: str,
    prefix: str,
    date: str,
    sleep: Callable[[float], None] = time.sleep,
) -> str | None:
    """Poll latest.json until it points at `date`. Returns a problem, or None."""
    expected = f"{prefix}/{date}.json"
    deadline = time.monotonic() + LATEST_WAIT_S
    while True:
        response = client.get(f"https://{host}{prefix}/latest.json")
        location = response.headers.get("location")
        if response.status_code == 302 and location == expected:
            return None
        if time.monotonic() >= deadline:
            return (
                f"latest.json returned {response.status_code} to {location!r} "
                f"after {LATEST_WAIT_S} s, expected a 302 to {expected}"
            )
        sleep(LATEST_POLL_S)


def find_problems(
    client: httpx.Client,
    host: str,
    name: str,
    date: str,
    checks: dict,
    sleep: Callable[[float], None] = time.sleep,
) -> list[str]:
    prefix = f"/tiles/{pointer_name(name)}"
    base = f"https://{host}{prefix}"
    problems = []

    if problem := wait_for_latest(client, host, prefix, date, sleep):
        problems.append(problem)

    response = client.get(f"{base}/{date}.json")
    if response.status_code != 200:
        problems.append(f"TileJSON returned {response.status_code}")
    else:
        tilejson = response.json()
        expected = [f"{base}/{date}/{{z}}/{{x}}/{{y}}.mvt"]
        if tilejson.get("tiles") != expected:
            problems.append(f"TileJSON tiles are {tilejson.get('tiles')}, expected {expected}")
        if tilejson.get("maxzoom") != tiles.SOURCE_MAX_ZOOM:
            problems.append(f"TileJSON maxzoom is {tilejson.get('maxzoom')}")

    for check, path in _tile_paths(checks):
        response = client.get(f"{base}/{date}/{path}")
        want = 200 if check["present"] else 204
        if response.status_code != want or (want == 200 and not response.content):
            problems.append(
                f"{check['name']} z{check['zoom']} tile returned "
                f"{response.status_code} ({len(response.content)} bytes), expected {want}"
            )

    present = next(path for check, path in _tile_paths(checks) if check["present"])

    response = client.get(f"{base}/latest/{present}")
    if response.status_code != 200 or response.headers.get("cache-control") != (
        "public, max-age=86400"
    ):
        problems.append(
            f"latest/{present} returned {response.status_code} with "
            f"Cache-Control {response.headers.get('cache-control')!r}"
        )

    # The edge cache is filled in the background, so allow a few tries
    for _ in range(5):
        response = client.get(f"{base}/{date}/{present}")
        if response.headers.get("cf-cache-status") == "HIT":
            break
        sleep(2)
    else:
        problems.append(f"{date}/{present} never came from the edge cache")

    response = client.get(f"{base}/{date}.json", headers={"Origin": SMOKE_ORIGIN})
    if response.headers.get("access-control-allow-origin") != "*":
        problems.append(
            "Access-Control-Allow-Origin is "
            f"{response.headers.get('access-control-allow-origin')!r}, expected '*' "
            "(update this check if ALLOWED_ORIGINS was narrowed on purpose)"
        )

    response = client.get(f"{base}/{UNLISTED_DATE}/0/0/0.mvt")
    if response.status_code != 404:
        problems.append(f"an unlisted build returned {response.status_code}, expected 404")

    return problems


def smoke(host: str, name: str, date: str, checks: dict) -> list[str]:
    headers = {"User-Agent": "basemaps-smoke"}
    with httpx.Client(timeout=30, headers=headers) as client:
        return find_problems(client, host, name, date, checks)
