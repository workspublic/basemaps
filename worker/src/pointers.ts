/** Which builds are live: `pointers.json` in the bucket, written by the pipeline. */

export interface Pointer {
  latest: string;
  previous?: string;
}

type Pointers = Record<string, Pointer | undefined>;

/** How long a copy is trusted before it is read again. */
const FRESH_MS = 60_000;
/** How soon an unlisted build may trigger another read. */
const RECHECK_MS = 5_000;

let cache: { readAt: number; pointers: Pointers } | undefined;

export function clearPointerCache(): void {
  cache = undefined;
}

async function read(bucket: R2Bucket, maxAge: number): Promise<Pointers> {
  if (cache && Date.now() - cache.readAt < maxAge) return cache.pointers;
  const object = await bucket.get("pointers.json");
  const pointers = object ? await object.json<Pointers>() : {};
  cache = { readAt: Date.now(), pointers };
  return pointers;
}

export async function latestBuild(bucket: R2Bucket, name: string): Promise<string | undefined> {
  return (await read(bucket, FRESH_MS))[name]?.latest;
}

export async function isLive(bucket: R2Bucket, name: string, date: string): Promise<boolean> {
  const listed = (p?: Pointer) => p?.latest === date || p?.previous === date;
  if (listed((await read(bucket, FRESH_MS))[name])) return true;
  // The cached copy may predate a promote: another instance of this Worker can
  // already have redirected someone to the new build.
  return listed((await read(bucket, RECHECK_MS))[name]);
}
