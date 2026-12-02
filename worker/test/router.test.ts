import { createExecutionContext, reset, waitOnExecutionContext } from "cloudflare:test";
import { env } from "cloudflare:workers";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { clearPointerCache } from "../src/pointers";
import worker from "../src/router";

const HOST = "https://tiles.example";
const ALLOWED = "https://allowed.example";
const SET = "tiles/protomaps-us/v4";

const fixture = () => Uint8Array.from(atob(env.FIXTURE_BASE64), (c) => c.charCodeAt(0));

async function publish(pointer: { latest: string; previous?: string }) {
  for (const date of [pointer.latest, pointer.previous]) {
    if (date) await env.BUCKET.put(`${SET}/${date}.pmtiles`, fixture());
  }
  await env.BUCKET.put("pointers.json", JSON.stringify({ "protomaps-us/v4": pointer }));
}

async function get(path: string, init: RequestInit = {}) {
  const ctx = createExecutionContext();
  const response = await worker.fetch(new Request(HOST + path, init), env, ctx);
  await waitOnExecutionContext(ctx);
  return response;
}

const from = (origin: string): RequestInit => ({ headers: { Origin: origin } });

beforeEach(async () => {
  clearPointerCache();
  await publish({ latest: "20261201", previous: "20261101" });
});

afterEach(async () => {
  vi.useRealTimers();
  await reset();
});

describe("latest.json", () => {
  it("redirects to the latest build, cached briefly", async () => {
    const response = await get(`/${SET}/latest.json`);
    expect(response.status).toBe(302);
    expect(response.headers.get("Location")).toBe(`/${SET}/20261201.json`);
    expect(response.headers.get("Cache-Control")).toBe("public, max-age=300");
  });

  it("is a short-lived 404 for a tileset with no pointer", async () => {
    const response = await get("/tiles/nothing/v4/latest.json");
    expect(response.status).toBe(404);
    expect(response.headers.get("Cache-Control")).toBe("public, max-age=60");
  });

  it("is a 404 when there is no pointers.json at all", async () => {
    await env.BUCKET.delete("pointers.json");
    clearPointerCache();
    expect((await get(`/${SET}/latest.json`)).status).toBe(404);
  });

  it("is an uncached 503 when pointers.json is malformed", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    await env.BUCKET.put("pointers.json", "not json");
    clearPointerCache();
    const response = await get(`/${SET}/latest.json`, from(ALLOWED));
    expect(response.status).toBe(503);
    expect(response.headers.get("Cache-Control")).toBe("no-store");
    expect(response.headers.get("Access-Control-Allow-Origin")).toBe(ALLOWED);
  });
});

describe("latest tiles", () => {
  it("serves the latest build's tile at a fixed address, cached for a day", async () => {
    const response = await get(`/${SET}/latest/0/0/0.mvt`, from(ALLOWED));
    expect(response.status).toBe(200);
    expect(response.headers.get("Content-Type")).toBe("application/x-protobuf");
    expect(response.headers.get("Cache-Control")).toBe("public, max-age=86400");
    expect(response.headers.get("Access-Control-Allow-Origin")).toBe(ALLOWED);
    expect((await response.arrayBuffer()).byteLength).toBe(7);
  });

  it("switches to a newly promoted build", async () => {
    await env.BUCKET.put(`${SET}/20270101.pmtiles`, fixture());
    await env.BUCKET.put(`${SET}/20261201.pmtiles`, "not an archive any more");
    await env.BUCKET.put(
      "pointers.json",
      JSON.stringify({ "protomaps-us/v4": { latest: "20270101", previous: "20261201" } }),
    );
    clearPointerCache();
    expect((await get(`/${SET}/latest/0/0/0.mvt`)).status).toBe(200);
  });

  it("does not leave the dated tile with a short cache", async () => {
    await get(`/${SET}/latest/0/0/0.mvt`);
    const response = await get(`/${SET}/20261201/0/0/0.mvt`);
    expect(response.headers.get("Cache-Control")).toContain("immutable");
  });

  it("returns 204 where the archive has no tile", async () => {
    expect((await get(`/${SET}/latest/1/1/1.mvt`)).status).toBe(204);
  });

  it("is a short-lived 404 for a tileset with no pointer", async () => {
    const response = await get("/tiles/nothing/v4/latest/0/0/0.mvt");
    expect(response.status).toBe(404);
    expect(response.headers.get("Cache-Control")).toBe("public, max-age=60");
  });
});

describe("tiles", () => {
  it("serves TileJSON whose tile URLs name the build", async () => {
    const response = await get(`/${SET}/20261201.json`);
    expect(response.status).toBe(200);
    expect(response.headers.get("Cache-Control")).toContain("immutable");
    const tilejson = await response.json<{ tiles: string[]; maxzoom: number }>();
    expect(tilejson.tiles).toEqual([`${HOST}/${SET}/20261201/{z}/{x}/{y}.mvt`]);
    expect(tilejson.maxzoom).toBe(1);
  });

  it("serves a tile from the latest and the previous build", async () => {
    for (const date of ["20261201", "20261101"]) {
      const response = await get(`/${SET}/${date}/0/0/0.mvt`);
      expect(response.status).toBe(200);
      expect(response.headers.get("Content-Type")).toBe("application/x-protobuf");
      expect((await response.arrayBuffer()).byteLength).toBe(7);
    }
  });

  it("returns 204 where the archive has no tile", async () => {
    expect((await get(`/${SET}/20261201/1/1/1.mvt`)).status).toBe(204);
  });

  it("gives an unlisted build a short-lived 404, even if the file exists", async () => {
    await env.BUCKET.put(`${SET}/20260101.pmtiles`, fixture());
    const response = await get(`/${SET}/20260101/0/0/0.mvt`);
    expect(response.status).toBe(404);
    expect(response.headers.get("Cache-Control")).toBe("public, max-age=60");
  });

  it("stops serving a dropped build even though it was cached", async () => {
    expect((await get(`/${SET}/20261101/0/0/0.mvt`)).status).toBe(200);
    await publish({ latest: "20270101", previous: "20261201" });
    clearPointerCache();
    expect((await get(`/${SET}/20261101/0/0/0.mvt`)).status).toBe(404);
  });

  it("rereads pointers for a build newer than its cached copy", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    await get(`/${SET}/latest.json`); // fills the cache
    await publish({ latest: "20270101", previous: "20261201" });
    vi.advanceTimersByTime(6_000);
    expect((await get(`/${SET}/20270101/0/0/0.mvt`)).status).toBe(200);
  });
});

describe("styles and fonts", () => {
  beforeEach(async () => {
    const style = JSON.stringify({ glyphs: "{{BASE_URL}}/fonts/{fontstack}/{range}.pbf" });
    await env.BUCKET.put("styles/dark/v1/style.json", style);
    await env.BUCKET.put("styles/dark/1.2.0/style.json", style);
    await env.BUCKET.put("fonts/Noto Sans Regular/0-255.pbf", "glyphs");
  });

  it("fills in the hostname and caches the moving version briefly", async () => {
    const response = await get("/styles/dark/v1/style.json");
    expect(response.headers.get("Content-Type")).toBe("application/json");
    expect(response.headers.get("Cache-Control")).toBe("public, max-age=300");
    expect(await response.json()).toEqual({ glyphs: `${HOST}/fonts/{fontstack}/{range}.pbf` });
  });

  it("caches a pinned style version for a year", async () => {
    const response = await get("/styles/dark/1.2.0/style.json");
    expect(response.headers.get("Cache-Control")).toContain("immutable");
  });

  it("serves a font with a space in its name", async () => {
    const response = await get("/fonts/Noto%20Sans%20Regular/0-255.pbf");
    expect(response.status).toBe(200);
    expect(new TextDecoder().decode(await response.arrayBuffer())).toBe("glyphs");
  });

  it("is a short-lived 404 for a missing file", async () => {
    const response = await get("/styles/light/v1/style.json");
    expect(response.status).toBe(404);
    expect(response.headers.get("Cache-Control")).toBe("public, max-age=60");
  });
});

describe("everything else", () => {
  it.each(["/", "/pointers.json", `/${SET}/20261201.pmtiles`, "/protomaps-us/v4/20261201.json"])(
    "does not expose %s",
    async (path) => {
      expect((await get(path)).status).toBe(404);
    },
  );

  it("rejects writes", async () => {
    expect((await get(`/${SET}/20261201.json`, { method: "PUT" })).status).toBe(405);
  });
});

describe("website allowlist", () => {
  const paths = [
    `/${SET}/latest.json`,
    `/${SET}/latest/0/0/0.mvt`,
    `/${SET}/20261201.json`,
    `/${SET}/20261201/0/0/0.mvt`,
    "/styles/missing.json",
  ];

  it.each(paths)("allows a listed site on %s, including cached copies", async (path) => {
    for (let i = 0; i < 2; i++) {
      const response = await get(path, from(ALLOWED));
      expect(response.headers.get("Access-Control-Allow-Origin")).toBe(ALLOWED);
    }
  });

  it.each(paths)("gives another site no CORS header on %s", async (path) => {
    await get(path, from(ALLOWED)); // a cached copy must not leak the header
    const response = await get(path, from("https://other.example"));
    expect(response.headers.get("Access-Control-Allow-Origin")).toBeNull();
  });

  it("allows every site when set to *, as deployed", async () => {
    const ctx = createExecutionContext();
    const request = new Request(`${HOST}/${SET}/latest.json`, from("https://any.example"));
    const response = await worker.fetch(request, { ...env, ALLOWED_ORIGINS: "*" }, ctx);
    await waitOnExecutionContext(ctx);
    expect(response.headers.get("Access-Control-Allow-Origin")).toBe("*");
  });

  it("serves requests with no Origin, as from QGIS or curl", async () => {
    expect((await get(`/${SET}/20261201/0/0/0.mvt`)).status).toBe(200);
  });
});
