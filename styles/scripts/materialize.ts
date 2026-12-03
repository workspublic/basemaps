// Renders a stock Protomaps flavor to a plain style JSON file, pointed at our
// tiles, fonts and sprites. Used once to start a style; after that the JSON is
// the source and is edited directly.
//
//   node scripts/materialize.ts --flavor black --name dataviz-dark --host <host> --out dataviz-dark/upstream.json
import { writeFileSync } from "node:fs";
import { parseArgs } from "node:util";
import { createRequire } from "node:module";
import { layers, namedFlavor } from "@protomaps/basemaps";
import type { StyleSpecification } from "@maplibre/maplibre-gl-style-spec";
import { formatStyle, styleErrors } from "./style.ts";

const { values: args } = parseArgs({
  options: {
    flavor: { type: "string" },
    name: { type: "string" },
    host: { type: "string", default: process.env.BASEMAPS_HOST },
    out: { type: "string" },
  },
});
const { flavor, name, host, out } = args;
if (!flavor || !name || !host || !out) {
  console.error("usage: materialize --flavor <protomaps flavor> --name <style name> --host <hostname> --out <file>");
  process.exit(2);
}

const version: string = createRequire(import.meta.url)("@protomaps/basemaps/package.json").version;
const base = `https://${host}`;

// Maputnik's local editing mode saves by id, and makes one up if it's missing
const style: StyleSpecification & { id: string } = {
  version: 8,
  id: name,
  name,
  metadata: { "workspublic:upstream": `@protomaps/basemaps ${version}, flavor ${flavor}` },
  sources: {
    protomaps: {
      type: "vector",
      // A {z}/{x}/{y} template rather than TileJSON, so QGIS can load the style too.
      // maxzoom 15 is the archive's; clients overzoom beyond it.
      tiles: [`${base}/tiles/protomaps-us/v4/latest/{z}/{x}/{y}.mvt`],
      maxzoom: 15,
      attribution:
        '<a href="https://github.com/protomaps/basemaps">Protomaps</a> © <a href="https://openstreetmap.org/copyright">OpenStreetMap</a>',
    },
  },
  glyphs: `${base}/fonts/{fontstack}/{range}.pbf`,
  sprite: `${base}/styles/${name}/v1/sprite`,
  layers: layers("protomaps", namedFlavor(flavor), { lang: "en" }),
};

const errors = styleErrors(style);
if (errors.length) {
  console.error(errors.join("\n"));
  process.exit(1);
}
writeFileSync(out, formatStyle(style));
console.log(`${out}: ${style.layers.length} layers`);
