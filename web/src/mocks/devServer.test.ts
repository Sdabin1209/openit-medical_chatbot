/** Vite's `mock` mode: no proxy, the mock-only public folder, and the login page navigation. */
import type { ConfigEnv, Connect, Plugin, ViteDevServer } from "vite";
import { beforeEach, describe, expect, it, vi } from "vitest";
import config, { mockLogin } from "../../vite.config";
import { LOGIN_MARK } from "./loginMark";
import { scenarios } from "./scenarios";
import { loadState, resetState, saveState, takeLogin } from "./store";

const env = (mode: string, command: ConfigEnv["command"] = "serve"): ConfigEnv => ({
  mode,
  command,
  isSsrBuild: false,
  isPreview: false,
});
const APP = "http://127.0.0.1:8000";

describe("the Vite config", () => {
  it("in mode mock: no proxy, the mock public folder, and the login middleware", () => {
    const mock = config(env("mock"));
    expect(mock.server?.proxy).toBeUndefined();
    expect(mock.publicDir).toBe("mock-public");
    expect((mock.plugins as Plugin[]).map((plugin) => plugin.name)).toContain("openit-mock-login");
  });

  it.each(["development", "production", "test"])("in mode %s: the proxy to the app as before, no mock parts", (mode) => {
    const other = config(env(mode));
    expect(other.server?.proxy).toEqual({ "/account": APP, "/auth": APP });
    expect(other.publicDir).toBeUndefined();
    expect((other.plugins as Plugin[]).map((plugin) => plugin.name)).not.toContain("openit-mock-login");
  });

  // `vite build --mode mock` is a production build: no worker copied, no login middleware.
  it("in mode mock for a build: no mock parts", () => {
    const built = config(env("mock", "build"));
    expect(built.publicDir).toBeUndefined();
    expect((built.plugins as Plugin[]).map((plugin) => plugin.name)).not.toContain("openit-mock-login");
  });
});

/** The middleware the plugin adds to the dev server. */
function middleware(): Connect.NextHandleFunction {
  let added: Connect.NextHandleFunction | undefined;
  const server = { middlewares: { use: (handle: Connect.NextHandleFunction) => void (added = handle) } };
  const hook = mockLogin().configureServer;
  if (typeof hook !== "function") throw new Error("no configureServer");
  void hook.call({} as never, server as unknown as ViteDevServer);
  return added!;
}

function ask(method: string, url: string) {
  const headers: Record<string, string> = {};
  const res = {
    statusCode: 200,
    setHeader: (name: string, value: string) => void (headers[name.toLowerCase()] = value),
    end: vi.fn(),
  };
  const next = vi.fn();
  middleware()({ method, url } as Connect.IncomingMessage, res as never, next);
  return { status: res.statusCode, location: headers.location, ended: res.end.mock.calls.length > 0, next };
}

describe("the login page navigation in mode mock", () => {
  beforeEach(() => {
    resetState();
    window.history.replaceState(null, "", "/");
  });

  it("logs in and lands on `next`: GET /auth/login?next=%2Fsessions%2Fs1", () => {
    saveState(scenarios["logged-out"]!.seed());
    const answer = ask("GET", "/auth/login?next=%2Fsessions%2Fs1");
    expect(answer.status).toBe(302);
    expect(answer.ended).toBe(true);
    expect(answer.next).not.toHaveBeenCalled();

    // The browser follows the redirect; the mock layer starts there.
    window.history.replaceState(null, "", answer.location);
    takeLogin();
    expect(loadState().account).toBe("in");
    expect(window.location.pathname + window.location.search + window.location.hash).toBe("/sessions/s1");
  });

  it("keeps the data of the scenario it logs in to", () => {
    const seeded = scenarios["logged-out"]!.seed();
    saveState(seeded);
    window.history.replaceState(null, "", ask("GET", "/auth/login?next=%2F").location);
    takeLogin();
    expect(loadState()).toEqual({ ...seeded, account: "in" });
    expect(window.location.pathname + window.location.hash).toBe("/");
  });

  // "/\t/evil.example": browsers drop the tab and read "//evil.example", another site.
  it.each(["//evil.example/x", "//evil.example", "/\t/evil.example", "/\\evil.example", "//[", "/.//evil.example", "/..//evil.example", "/a/..//evil.example", "https://evil.example/", "sessions", ""])("lands on / for a `next` that is not a path here: %s", (next) => {
    const answer = ask("GET", `/auth/login?next=${encodeURIComponent(next)}`);
    expect(answer.status).toBe(302);
    // The header itself: a browser reading "/\t/…" as a URL would already have left the site.
    expect(answer.location).toBe(`/${LOGIN_MARK}`);
  });

  it("keeps the path and query of a `next` here, without its fragment", () => {
    expect(ask("GET", `/auth/login?next=${encodeURIComponent("/sessions/s1?tab=form#x")}`).location).toBe(
      `/sessions/s1?tab=form${LOGIN_MARK}`,
    );
  });

  it("leaves every other request to the dev server", () => {
    expect(ask("GET", "/auth/logout").next).toHaveBeenCalled();
    expect(ask("POST", "/auth/login?next=%2F").next).toHaveBeenCalled();
    expect(ask("GET", "/sessions/s1").next).toHaveBeenCalled();
  });

  it("does nothing on a page without the login mark", () => {
    saveState(scenarios["logged-out"]!.seed());
    window.history.replaceState(null, "", "/sessions/s1#other");
    takeLogin();
    expect(loadState().account).toBe("out");
    expect(window.location.hash).toBe("#other");
  });
});
