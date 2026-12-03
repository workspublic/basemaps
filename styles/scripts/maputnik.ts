// Opens a style in Maputnik, editing it alongside any editor.
//
//   pnpm maputnik <style>       e.g. pnpm maputnik dataviz-dark
//
// Maputnik's file watcher follows one file and stops when the file is replaced
// rather than written in place, which is how many editors (and Claude) save.
// So Maputnik edits a copy in a temporary folder, and this script syncs the
// copy and <style>/style.json both ways, always writing in place. Changes
// from Maputnik reach style.json in the canonical format.
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, watch, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { formatStyle } from "./style.ts";

// Maputnik publishes only a moving `main` tag, so pin the image by digest.
// Built 2026-12-02, Maputnik 3.1.0. Intel-only; runs under emulation on Apple silicon.
const IMAGE =
  "ghcr.io/maplibre/maputnik@sha256:0642e2f63f77e7d52e08eb8e1b5b8d4f94534665bc9acf1239f1e1938233d6c1";
const PORT = process.env.MAPUTNIK_PORT ?? "8888";

const name = process.argv[2];
if (!name) {
  console.error("usage: pnpm maputnik <style>");
  process.exit(2);
}
const styleDir = join(import.meta.dirname, "..", name);
const source = join(styleDir, "style.json");
if (!existsSync(source)) {
  console.error(`No style at ${source}`);
  process.exit(1);
}

/** The canonical text of a style, or undefined while the file isn't valid JSON (mid-save). */
function canonical(path: string): string | undefined {
  try {
    return formatStyle(JSON.parse(readFileSync(path, "utf8")));
  } catch {
    return undefined;
  }
}

const copyDir = mkdtempSync(join(tmpdir(), "maputnik-"));
const copy = join(copyDir, "style.json");
let synced = canonical(source);
if (synced === undefined) {
  console.error(`${source} isn't valid JSON`);
  process.exit(1);
}
writeFileSync(copy, synced);

/** Copy `from` to `to` if it changed since the last sync. writeFileSync writes in place. */
function sync(from: string, to: string, label: string) {
  const text = canonical(from);
  if (text === undefined || text === synced) return;
  synced = text;
  writeFileSync(to, text);
  console.log(`${new Date().toLocaleTimeString()} ${label}`);
}

// Watch folders, not files, so a file replaced by an editor is still seen.
// Saves arrive as several events; act once things settle.
function onChange(dir: string, from: string, to: string, label: string) {
  let timer: NodeJS.Timeout | undefined;
  return watch(dir, (_event, file) => {
    if (file !== "style.json") return;
    clearTimeout(timer);
    timer = setTimeout(() => sync(from, to, label), 150);
  });
}
const watchers = [
  onChange(styleDir, source, copy, "style.json changed: sent to Maputnik"),
  onChange(copyDir, copy, source, "Maputnik saved: wrote style.json"),
];

console.log(`Editing ${name}/style.json in Maputnik at http://localhost:${PORT} (Ctrl+C to stop)`);
const docker = spawn(
  "docker",
  [
    "run", "--rm", process.stdin.isTTY ? "-it" : "-i",
    "--platform", "linux/amd64",
    "-p", `${PORT}:${PORT}`,
    "-v", `${copyDir}:/style`,
    IMAGE,
    "--file", "/style/style.json", "--watch", "--no-browser", "--port", PORT,
  ],
  { stdio: "inherit" },
);

// Ctrl+C reaches Docker too; wait for it to stop, then clean up.
process.on("SIGINT", () => {});
process.on("SIGTERM", () => docker.kill("SIGTERM"));
docker.on("exit", (code) => {
  for (const w of watchers) w.close();
  sync(copy, source, "Maputnik saved: wrote style.json"); // anything not yet synced
  rmSync(copyDir, { recursive: true, force: true });
  process.exit(code ?? 0);
});
