import { readFileSync } from "node:fs";
import { cloudflareTest } from "@cloudflare/vitest-plugin";
import { defineConfig } from "vitest/config";

const fixture = readFileSync(new URL("./test/fixtures/tiny.pmtiles", import.meta.url));

export default defineConfig({
  plugins: [
    cloudflareTest({
      wrangler: { configPath: "./wrangler.toml" },
      miniflare: {
        bindings: {
          ALLOWED_ORIGINS: "https://allowed.example,http://localhost:5173",
          // Tests run inside the Workers runtime, which can't read files
          FIXTURE_BASE64: fixture.toString("base64"),
        },
      },
    }),
  ],
});
