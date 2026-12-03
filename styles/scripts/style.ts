// Shared helpers: one canonical formatting for every style file, so diffs
// stay readable whoever saved the file last (a script, Maputnik or an editor).
import { format, validateStyleMin } from "@maplibre/maplibre-gl-style-spec";
import type { StyleSpecification } from "@maplibre/maplibre-gl-style-spec";

export function formatStyle(style: StyleSpecification): string {
  return format(style, 2) + "\n";
}

export function styleErrors(style: StyleSpecification): string[] {
  return validateStyleMin(style).map((e) => e.message);
}
