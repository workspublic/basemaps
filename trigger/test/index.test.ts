import { afterEach, describe, expect, it, vi } from "vitest";
import { dispatch, type Env } from "../src/index";

const ENV: Env = {
  GITHUB_TOKEN: "token-value",
  GITHUB_REPO: "owner/repo",
  WORKFLOW: "build.yml",
  REF: "main",
  REGION: "us",
  DRY_RUN: "false",
};

const noWait = async () => {};

function fakeFetch(...responses: (Response | Error)[]) {
  return vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) => {
    const next = responses.shift();
    if (!next) throw new Error("unexpected request");
    if (next instanceof Error) throw next;
    return next;
  });
}

afterEach(() => vi.restoreAllMocks());

describe("dispatch", () => {
  it("asks GitHub to start the workflow with the configured inputs", async () => {
    vi.spyOn(console, "log").mockImplementation(() => {});
    const fetcher = fakeFetch(new Response(null, { status: 204 }));
    await dispatch(ENV, fetcher, noWait);

    const [url, init] = fetcher.mock.calls[0];
    expect(url).toBe("https://api.github.com/repos/owner/repo/actions/workflows/build.yml/dispatches");
    expect(init?.method).toBe("POST");
    expect((init?.headers as Record<string, string>).Authorization).toBe("Bearer token-value");
    expect(JSON.parse(init?.body as string)).toEqual({
      ref: "main",
      inputs: { region: "us", dry_run: "false" },
    });
  });

  it("fails at once on an expired or revoked token, pointing to the runbook", async () => {
    const fetcher = fakeFetch(new Response('{"message":"Bad credentials"}', { status: 401 }));
    await expect(dispatch(ENV, fetcher, noWait)).rejects.toThrow(/401.*Bad credentials.*runbook/);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("retries GitHub outages and network errors", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    vi.spyOn(console, "log").mockImplementation(() => {});
    const fetcher = fakeFetch(
      new Response("unavailable", { status: 503 }),
      new Error("connection reset"),
      new Response(null, { status: 204 }),
    );
    await dispatch(ENV, fetcher, noWait);
    expect(fetcher).toHaveBeenCalledTimes(3);
  });

  it("gives up after three attempts", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const fetcher = fakeFetch(
      new Response("", { status: 502 }),
      new Response("", { status: 502 }),
      new Response("", { status: 502 }),
    );
    await expect(dispatch(ENV, fetcher, noWait)).rejects.toThrow(/502.*after 3 attempts/);
  });

  it("refuses to run without a token", async () => {
    const fetcher = fakeFetch();
    await expect(dispatch({ ...ENV, GITHUB_TOKEN: "" }, fetcher, noWait)).rejects.toThrow(/GITHUB_TOKEN/);
    expect(fetcher).not.toHaveBeenCalled();
  });
});
