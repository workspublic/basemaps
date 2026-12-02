/**
 * Starts the monthly basemap build: dispatches the GitHub Actions workflow
 * on a Cloudflare cron schedule.
 *
 * GitHub turns off `schedule` triggers in public repos after 60 days without
 * activity; starting the workflow from here avoids that.
 */

export interface Env {
  GITHUB_TOKEN?: string;
  GITHUB_REPO: string;
  WORKFLOW: string;
  REF: string;
  REGION: string;
  DRY_RUN: string;
}

const ATTEMPTS = 3;
const RETRY_DELAY_MS = 30_000;

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export async function dispatch(
  env: Env,
  fetcher: typeof fetch = fetch,
  sleep: (ms: number) => Promise<void> = wait,
): Promise<void> {
  if (!env.GITHUB_TOKEN) {
    throw new Error("GITHUB_TOKEN secret is not set; see docs/runbook.md");
  }
  const url = `https://api.github.com/repos/${env.GITHUB_REPO}/actions/workflows/${env.WORKFLOW}/dispatches`;
  const request = {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "basemaps-trigger",
    },
    body: JSON.stringify({
      ref: env.REF,
      inputs: { region: env.REGION, dry_run: env.DRY_RUN },
    }),
  };

  for (let attempt = 1; ; attempt++) {
    let problem: string;
    try {
      const response = await fetcher(url, request);
      if (response.ok) {
        console.log(`Started ${env.WORKFLOW} on ${env.REF} (region=${env.REGION}, dry_run=${env.DRY_RUN})`);
        return;
      }
      const detail = (await response.text()).slice(0, 300);
      problem = `GitHub refused the dispatch (${response.status}): ${detail}`;
      // Client errors won't fix themselves: 401 is usually an expired token
      if (response.status < 500 && response.status !== 429) {
        throw new Error(`${problem}. See docs/runbook.md.`);
      }
    } catch (error) {
      if (error instanceof Error && error.message.startsWith("GitHub refused")) throw error;
      problem = `Request to GitHub failed: ${error}`;
    }
    if (attempt >= ATTEMPTS) throw new Error(`${problem} (after ${ATTEMPTS} attempts)`);
    console.warn(`${problem}; retrying`);
    await sleep(RETRY_DELAY_MS);
  }
}

export default {
  async scheduled(_controller: ScheduledController, env: Env): Promise<void> {
    await dispatch(env);
  },
};
