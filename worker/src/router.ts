/**
 * Routes requests in front of the stock Protomaps Worker.
 *
 *   /tiles/<set>/v<n>/latest.json    redirect to the current build's TileJSON
 *   /tiles/<set>/v<n>/latest/z/x/y   the current build's tile, for clients that
 *                                    need a fixed {z}/{x}/{y} template (QGIS)
 *   /tiles/<set>/v<n>/<date>...      stock Worker, for live builds only
 *   /styles/..., /fonts/...          files from the bucket
 *
 * The path of a build is its R2 key without `.pmtiles`, which is what the stock
 * Worker expects by default, so nothing needs rewriting.
 */
import stock from "../vendor/protomaps/serverless/cloudflare/src/index";
import { isLive, latestBuild } from "./pointers";

export interface Env {
  BUCKET: R2Bucket;
  /** Comma-separated, no spaces, e.g. "https://example.com,http://localhost:5173" */
  ALLOWED_ORIGINS?: string;
  /** Used by the stock Worker for tiles and TileJSON. */
  CACHE_CONTROL?: string;
  /** Overrides the hostname in generated URLs. Normally unset. */
  PUBLIC_HOSTNAME?: string;
}

const LATEST = /^\/tiles\/([\w-]+\/v\d+)\/latest\.json$/;
const LATEST_TILE = /^\/tiles\/([\w-]+\/v\d+)\/latest(\/\d+\/\d+\/\d+\.[a-z]+)$/;
const BUILD = /^\/tiles\/([\w-]+\/v\d+)\/(\d{8})(?:\.json|\/\d+\/\d+\/\d+\.[a-z]+)$/;
const PINNED_STYLE = /^\/styles\/[\w-]+\/\d+\.\d+\.\d+\//;

const YEAR = "public, max-age=31536000, immutable";
const SHORT = "public, max-age=300";
// What's behind a latest/ tile changes monthly
const DAY = "public, max-age=86400";
const FONT = "public, max-age=2592000";
// Misses are cached briefly, so a mistake or an early request doesn't stick
const MISS = "public, max-age=60";

const CONTENT_TYPES: Record<string, string> = {
  json: "application/json",
  png: "image/png",
  pbf: "application/x-protobuf",
};

/** Same rule as the stock Worker, so every route behaves alike. */
function allowedOrigin(request: Request, env: Env): string | undefined {
  const origin = request.headers.get("Origin");
  return env.ALLOWED_ORIGINS?.split(",").find((o) => o === "*" || o === origin);
}

/** A response from this file (the stock Worker adds its own CORS headers). */
function respond(
  request: Request,
  env: Env,
  body: BodyInit | null,
  status: number,
  headers: Record<string, string> = {},
): Response {
  const all = new Headers({ ...headers, Vary: "Origin" });
  const origin = allowedOrigin(request, env);
  if (origin) all.set("Access-Control-Allow-Origin", origin);
  return new Response(body, { status, headers: all });
}

function notFound(request: Request, env: Env): Response {
  return respond(request, env, "Not found", 404, { "Cache-Control": MISS });
}

async function serveFile(request: Request, env: Env, url: URL): Promise<Response> {
  let key: string;
  try {
    key = decodeURIComponent(url.pathname.slice(1)); // font names contain spaces
  } catch {
    return notFound(request, env);
  }
  const object = await env.BUCKET.get(key);
  if (!object) return notFound(request, env);

  const extension = key.slice(key.lastIndexOf(".") + 1);
  const isStyle = key.startsWith("styles/");
  let body: BodyInit = object.body;
  if (isStyle && extension === "json") {
    // Styles are stored without a hostname, which stays out of the repo
    const origin = env.PUBLIC_HOSTNAME ? `https://${env.PUBLIC_HOSTNAME}` : url.origin;
    body = (await object.text()).replaceAll("{{BASE_URL}}", origin);
  }
  return respond(request, env, body, 200, {
    "Content-Type": CONTENT_TYPES[extension] ?? "application/octet-stream",
    "Cache-Control": !isStyle ? FONT : PINNED_STYLE.test(url.pathname) ? YEAR : SHORT,
  });
}

async function route(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
  const url = new URL(request.url);

  const latest = url.pathname.match(LATEST);
  if (latest) {
    const date = await latestBuild(env.BUCKET, latest[1]);
    if (!date) return notFound(request, env);
    return respond(request, env, null, 302, {
      Location: `/tiles/${latest[1]}/${date}.json`,
      "Cache-Control": SHORT,
    });
  }

  const latestTile = url.pathname.match(LATEST_TILE);
  if (latestTile) {
    const date = await latestBuild(env.BUCKET, latestTile[1]);
    if (!date) return notFound(request, env);
    // Serve the dated tile under this URL, without a redirect: one request,
    // and the stock Worker's edge cache is shared with the dated URL
    const dated = new URL(`/tiles/${latestTile[1]}/${date}${latestTile[2]}`, url);
    const response = await stock.fetch(new Request(dated, request), env, ctx);
    const short = new Response(response.body, response);
    short.headers.set("Cache-Control", DAY);
    return short;
  }

  const build = url.pathname.match(BUILD);
  if (build) {
    // The stock Worker caches everything it returns, 404s included, for
    // CACHE_CONTROL. Only live builds may reach it.
    if (!(await isLive(env.BUCKET, build[1], build[2]))) return notFound(request, env);
    return stock.fetch(request, env, ctx);
  }

  if (url.pathname.startsWith("/styles/") || url.pathname.startsWith("/fonts/")) {
    return serveFile(request, env, url);
  }

  return notFound(request, env);
}

export default {
  async fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    if (request.method === "OPTIONS") {
      return respond(request, env, null, 204, { "Access-Control-Allow-Methods": "GET, HEAD" });
    }
    if (request.method !== "GET" && request.method !== "HEAD") {
      return respond(request, env, null, 405, { Allow: "GET, HEAD, OPTIONS" });
    }
    try {
      return await route(request, env, ctx);
    } catch (error) {
      console.error(error);
      return respond(request, env, "Temporarily unavailable", 503, {
        "Cache-Control": "no-store",
      });
    }
  },
};
