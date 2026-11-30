import type { Env } from "../src/router";

declare global {
  namespace Cloudflare {
    interface Env extends RouterEnv {
      FIXTURE_BASE64: string;
    }
  }
  type RouterEnv = Env;
}
