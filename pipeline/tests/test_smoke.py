import httpx
import pytest

from basemaps import smoke
from basemaps.verify import tile_xy

HOST = "tiles.example"
DATE = "20261201"
BASE = f"https://{HOST}/tiles/protomaps-us/v4"
MEXICO = "10/{}/{}.mvt".format(*tile_xy(-99.13, 19.43, 10))
DC = "12/{}/{}.mvt".format(*tile_xy(-77.036, 38.9, 12))
CHECKS = {
    "tiles": [
        {"name": "DC", "lon": -77.036, "lat": 38.9, "zoom": 12, "present": True},
        {"name": "Mexico City", "lon": -99.13, "lat": 19.43, "zoom": 10, "present": False},
    ]
}


def fake_worker(latest=DATE, **overrides):
    """A stand-in for the deployed Worker. Overrides map a path to a response."""
    seen = set()

    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path in overrides:
            return overrides[path]
        cors = {"access-control-allow-origin": "*"} if "origin" in request.headers else {}
        if path.endswith("/latest.json"):
            return httpx.Response(302, headers={"location": f"/tiles/protomaps-us/v4/{latest}.json"})
        if path == f"/tiles/protomaps-us/v4/{DATE}.json":
            tiles = [f"{BASE}/{DATE}/{{z}}/{{x}}/{{y}}.mvt"]
            return httpx.Response(200, json={"tiles": tiles, "maxzoom": 15}, headers=cors)
        if "/latest/" in path:
            return httpx.Response(200, content=b"tile", headers={"cache-control": "public, max-age=86400"})
        if path.startswith(f"/tiles/protomaps-us/v4/{DATE}/12/"):
            hit = {"cf-cache-status": "HIT"} if path in seen else {}
            seen.add(path)
            return httpx.Response(200, content=b"tile", headers=hit)
        if path.startswith(f"/tiles/protomaps-us/v4/{DATE}/10/"):
            return httpx.Response(204)
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handle))


def run(client):
    return smoke.find_problems(client, HOST, "protomaps-us", DATE, CHECKS, sleep=lambda _: None)


def test_healthy_site_passes():
    assert run(fake_worker()) == []


def test_waits_for_latest_then_reports(monkeypatch):
    monkeypatch.setattr(smoke, "LATEST_WAIT_S", 0)
    problems = run(fake_worker(latest="20261101"))
    assert problems == [
        "latest.json returned 302 to '/tiles/protomaps-us/v4/20261101.json' after 0 s, "
        "expected a 302 to /tiles/protomaps-us/v4/20261201.json"
    ]


def test_latest_catches_up():
    answers = iter(["20261101", "20261101", DATE])

    def handle(request):
        if request.url.path.endswith("/latest.json"):
            return httpx.Response(302, headers={"location": f"/tiles/protomaps-us/v4/{next(answers)}.json"})
        return httpx.Response(500)

    client = httpx.Client(transport=httpx.MockTransport(handle))
    assert smoke.wait_for_latest(client, HOST, "/tiles/protomaps-us/v4", DATE, lambda _: None) is None


@pytest.mark.parametrize(
    ("path", "response", "message"),
    [
        (f"/tiles/protomaps-us/v4/{DATE}/{MEXICO}", httpx.Response(200, content=b"x"), "Mexico City z10 tile returned 200"),
        (f"/tiles/protomaps-us/v4/{DATE}/{DC}", httpx.Response(204), "DC z12 tile returned 204"),
        (f"/tiles/protomaps-us/v4/{DATE}.json", httpx.Response(404), "TileJSON returned 404"),
        (f"/tiles/protomaps-us/v4/latest/{DC}", httpx.Response(200, content=b"x"), f"latest/{DC} returned 200 with Cache-Control None"),
        ("/tiles/protomaps-us/v4/19700101/0/0/0.mvt", httpx.Response(200), "unlisted build returned 200"),
    ],
)
def test_reports_each_problem(path, response, message):
    problems = run(fake_worker(**{path: response}))
    assert any(message in p for p in problems), problems


def test_reports_missing_cors():
    tilejson = {"tiles": [f"{BASE}/{DATE}/{{z}}/{{x}}/{{y}}.mvt"], "maxzoom": 15}
    path = f"/tiles/protomaps-us/v4/{DATE}.json"
    problems = run(fake_worker(**{path: httpx.Response(200, json=tilejson)}))
    assert any("Access-Control-Allow-Origin is None" in p for p in problems)


def test_reports_no_edge_cache():
    path = f"/tiles/protomaps-us/v4/{DATE}/{DC}"
    problems = run(fake_worker(**{path: httpx.Response(200, content=b"tile")}))
    assert problems == [f"{DATE}/{DC} never came from the edge cache"]
