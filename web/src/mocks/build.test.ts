// @vitest-environment node
/** Nothing of the mock layer reaches a production build, though `main.tsx` mentions it. */
import { existsSync } from "node:fs";
import { mkdtemp, readdir, readFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import installedWorker from "msw/mockServiceWorker.js?raw";
import { build } from "vite";
import { describe, expect, it, vi } from "vitest";
import committedWorker from "../../mock-public/mockServiceWorker.js?raw";

const WEB = decodeURIComponent(new URL("../..", import.meta.url).pathname);
const MOCK_NAME = /msw|mockServiceWorker/i;
// In file contents a bare "msw" may be a mangled name or a hash, so only the whole word counts.
const MOCK_CONTENT = /\bmsw\b|mockServiceWorker|\[MSW\]/;

describe("the production build", () => {
  // Written to disk: Vite copies the public folder only when it writes the build. Also in mode
  // mock: `vite build --mode mock` is still a build, and the mock mode is the dev server's alone.
  // NODE_ENV as `vite build` has it (Vitest sets "test", which would make it a development build).
  it.each(["production", "mock"])("has no file named or holding msw or mockServiceWorker (mode %s)", async (mode) => {
    vi.stubEnv("NODE_ENV", "production");
    const outDir = await mkdtemp(join(tmpdir(), "openit-web-build-"));
    try {
      await build({
        root: WEB,
        configFile: `${WEB}vite.config.ts`,
        mode,
        logLevel: "silent",
        build: { outDir, emptyOutDir: true },
      });
      const names = (await readdir(outDir, { recursive: true, withFileTypes: true }))
        .filter((entry) => entry.isFile())
        .map((entry) => join(entry.parentPath, entry.name).slice(outDir.length + 1));
      expect(names).toContain("index.html");
      expect(names.filter((name) => MOCK_NAME.test(name))).toEqual([]);
      const holding = [];
      for (const name of names) {
        if (MOCK_CONTENT.test((await readFile(join(outDir, name))).toString("latin1"))) holding.push(name);
      }
      expect(holding).toEqual([]);
    } finally {
      vi.unstubAllEnvs();
      await rm(outDir, { recursive: true, force: true });
    }
  }, 120_000);

  it("has no worker in the public folder every build copies", () => {
    expect(existsSync(`${WEB}public/mockServiceWorker.js`)).toBe(false);
  });
});

describe("the mock mode's service worker", () => {
  // Nothing refreshes the committed copy: after msw is updated, the worker drifts until someone
  // runs `npx msw init mock-public` again, and this test says so.
  it("is the one of the installed msw", () => {
    expect(committedWorker).toBe(installedWorker);
  });
});
