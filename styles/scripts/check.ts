// Validates style files and checks they are canonically formatted.
//
//   node scripts/check.ts                 every style folder's style.json and upstream.json
//   node scripts/check.ts --fix           also rewrite files that aren't formatted
//   node scripts/check.ts --stdin <name>  one style read from stdin (the pre-commit hook)
import { readdirSync, readFileSync, writeFileSync, existsSync } from "node:fs";
import { join } from "node:path";
import { formatStyle, styleErrors } from "./style.ts";

const root = join(import.meta.dirname, "..");

/** Problems with one file's text, and its formatted version if it parses. */
function problems(name: string, text: string): { errors: string[]; formatted?: string } {
  let style;
  try {
    style = JSON.parse(text);
  } catch (e) {
    return { errors: [`${name}: not valid JSON: ${(e as Error).message}`] };
  }
  const errors = styleErrors(style).map((e) => `${name}: ${e}`);
  return { errors, formatted: formatStyle(style) };
}

function styleFiles(): string[] {
  // A style folder is any top-level folder with a style.json.
  return readdirSync(root, { withFileTypes: true })
    .filter((d) => d.isDirectory() && existsSync(join(root, d.name, "style.json")))
    .flatMap((d) =>
      ["style.json", "upstream.json"].map((f) => join(d.name, f)).filter((f) => existsSync(join(root, f))),
    );
}

const args = process.argv.slice(2);
let failed = false;

if (args[0] === "--stdin") {
  const name = args[1] ?? "stdin";
  const text = readFileSync(0, "utf8");
  const { errors, formatted } = problems(name, text);
  for (const e of errors) console.error(e);
  if (formatted !== undefined && formatted !== text) {
    console.error(`${name}: not formatted`);
    errors.push("unformatted");
  }
  process.exit(errors.length ? 1 : 0);
}

const fix = args.includes("--fix");
const files = styleFiles();
for (const file of files) {
  const text = readFileSync(join(root, file), "utf8");
  const { errors, formatted } = problems(file, text);
  for (const e of errors) console.error(e);
  failed ||= errors.length > 0;
  if (formatted === undefined || formatted === text) continue;
  if (fix) {
    writeFileSync(join(root, file), formatted);
    console.log(`${file}: reformatted`);
  } else {
    console.error(`${file}: not formatted; run \`pnpm fmt\``);
    failed = true;
  }
}
if (!failed) console.log(`${files.length} files OK`);
process.exit(failed ? 1 : 0);
