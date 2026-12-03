// Validates every style file and checks it is canonically formatted.
//
//   node scripts/check.ts          report problems, exit 1 if any
//   node scripts/check.ts --fix    also rewrite files that aren't formatted
import { readdirSync, readFileSync, writeFileSync, existsSync } from "node:fs";
import { join } from "node:path";
import { formatStyle, styleErrors } from "./style.ts";

const fix = process.argv.includes("--fix");
const root = join(import.meta.dirname, "..");

// A style folder is any top-level folder with a style.json.
const files = readdirSync(root, { withFileTypes: true })
  .filter((d) => d.isDirectory() && existsSync(join(root, d.name, "style.json")))
  .flatMap((d) =>
    ["style.json", "upstream.json"].map((f) => join(d.name, f)).filter((f) => existsSync(join(root, f))),
  );

let failed = false;
for (const file of files) {
  const text = readFileSync(join(root, file), "utf8");
  let style;
  try {
    style = JSON.parse(text);
  } catch (e) {
    console.error(`${file}: not valid JSON: ${(e as Error).message}`);
    failed = true;
    continue;
  }
  const errors = styleErrors(style);
  for (const e of errors) console.error(`${file}: ${e}`);
  failed ||= errors.length > 0;

  const formatted = formatStyle(style);
  if (formatted !== text) {
    if (fix) {
      writeFileSync(join(root, file), formatted);
      console.log(`${file}: reformatted`);
    } else {
      console.error(`${file}: not formatted; run \`pnpm fmt\``);
      failed = true;
    }
  }
}
if (!failed) console.log(`${files.length} files OK`);
process.exit(failed ? 1 : 0);
